import asyncio
import logging
import re
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Optional
from uuid import UUID, uuid4

from dateutil.relativedelta import relativedelta
from dateutil.tz import tzlocal

from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from domain.auto_contributions import (
    AutoContributions,
    ContributionFrequency,
    ContributionTargetSubtype,
    ContributionTargetType,
    PeriodicContribution,
)
from domain.constants import CAPITAL_GAINS_BASE_TAX
from domain.currency_symbols import SYMBOL_CURRENCY_MAP
from domain.dezimal import Dezimal
from domain.entity_login import (
    EntityLoginParams,
    EntityLoginResult,
    LoginConfirmationType,
    LoginResultCode,
    TwoFactor,
)
from domain.exception.exceptions import EntityAccessBlocked
from domain.fetch_record import DataSource
from domain.fetch_pointer import FetchPointer, FetchPointerContext
from domain.fetch_result import FetchOptions, FetchStage
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    AssetType,
    Card,
    Cards,
    CardType,
    CreditDetail,
    Credits,
    Deposit,
    Deposits,
    EquityType,
    FundDetail,
    FundInvestments,
    FundPortfolio,
    FundPortfolios,
    FundType,
    GlobalPosition,
    ProductPositions,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.instrument_issuer import resolve_issuer
from domain.native_entities import MY_INVESTOR
from domain.settlement import SETTLEMENT_MAX_DAYS
from domain.transactions import (
    ACCOUNT_MOVEMENTS_MAX_LOOKBACK_DAYS,
    AccountTx,
    DepositTx,
    FundPortfolioTx,
    FundTx,
    StockTx,
    Transactions,
    TxType,
    normalize_iban,
)
from infrastructure.client.entity.financial.myinvestor.v2.myinvestor_client import (
    MyInvestorAPIV2Client,
)

DATE_FORMAT = "%Y-%m-%d"
ISO_DATE_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _parse_datetime(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return datetime.strptime(value, ISO_DATE_TIME_FORMAT)


FUND_INVESTMENT_TXS = [
    "INVESTMENT_FUNDS_SUBSCRIPTION",
    "INVESTMENT_FUNDS_SUBSCRIPTION_SF",
]
FUND_TRANSFER_IN_TXS = [
    "INTERNAL_TRANSFER_SUBSCRIPTION",
    "EXTERNAL_TRANSFER_SUBSCRIPTION",
]
FUND_REIMBURSEMENT_TXS = [
    "INVESTMENT_FUND_REIMBURSEMENT",
    "INVESTMENT_FUND_REIMBURSEMENT_SF",
]
FUND_TRANSFER_OUT_TXS = [
    "INTERNAL_TRANSFER_REIMBURSEMENT",
    "EXTERNAL_TRANSFER_REIMBURSEMENT",
]

CONTRIBUTION_FREQUENCY = {
    "ONE_WEEK": ContributionFrequency.WEEKLY,
    "TWO_WEEKS": ContributionFrequency.BIWEEKLY,
    "ONE_MONTH": ContributionFrequency.MONTHLY,
    "TWO_MONTHS": ContributionFrequency.BIMONTHLY,
    "THREE_MONTHS": ContributionFrequency.QUARTERLY,
    "SIX_MONTHS": ContributionFrequency.SEMIANNUAL,
    "ONE_YEAR": ContributionFrequency.YEARLY,
}

ACCOUNT_TYPE_MAP = {
    "CASH_ACCOUNT": AccountType.CHECKING,
    "CASH_PORTFOLIO": AccountType.FUND_PORTFOLIO,
}

FUND_CATEGORIES = ["INDEXED_FUND", "FUND"]

BEGINNING = date.fromisocalendar(2018, 1, 1)

ACCOUNT_TX_FETCH_STEP = relativedelta(months=2)
ACCOUNT_TX_UNSIGNED_LOOKBACK = timedelta(days=90)
STOCKS_TX_FETCH_STEP = relativedelta(months=4)
ACCOUNT_MOVEMENTS_MAX_LOOKBACK = timedelta(days=ACCOUNT_MOVEMENTS_MAX_LOOKBACK_DAYS)

ACTIVE_CONTRIBUTION_STATUSES = ["ACTIVE", "PAUSED"]

OPEN_ORDER_STATUSES = {"PENDING", "IN_PROGRESS"}
EXECUTABLE_ORDER_STATUS = "COMPLETE"
STOCK_ORDERS_POINTER = "stock_orders"
FUND_ORDERS_POINTER = "fund_orders"
PENSION_ORDERS_POINTER = "pension_orders"
DEPOSIT_TXS_POINTER = "deposit_txs"
ACCOUNT_TXS_POINTER = "account_txs"
OLD_ACCOUNT_TXS_POINTER = "old_account_txs"
DIVIDENDS_POINTER = "dividends"

DEPOSIT_MOVEMENT_CLASS = "MOVIMIENTOS DEPOSITOS"
INTEREST_MOVEMENT_CLASS = "LIQUIDACION INTERESES CUENTA"
DIVIDEND_MOVEMENT_CLASS = "RENDIMIENTOS DE VALORES"
DIVIDEND_MOVEMENT_TYPE = "ABONO DE DIVIDENDO"

OLD_TXS_SIGNATURE_TTL_SECONDS = 600
SIGNATURE_APPROVAL_TIMEOUT_SECONDS = 120
SIGNATURE_POLL_INTERVAL_SECONDS = 3
INAPP_SIGNATURE_METHOD = "INAPP"
PENDING_SIGNATURE_STATUS = "PENDING"
COMPLETE_SIGNATURE_STATUS = "COMPLETE"


@dataclass(frozen=True)
class _OldTxsCursor:
    account: dict
    related_security_account_id: Optional[str]
    from_date: date
    to_date: date
    entity_account_id: Optional[UUID] = None
    next_balance: Optional[Dezimal] = None
    resumed: bool = False


@dataclass(frozen=True)
class _PendingSignature:
    signature_request_id: str
    requested_at: float


def _signature_methods(data: dict) -> list[str]:
    return [
        method
        for group in data.get("pendingSignatureMethods") or []
        for method in (group if isinstance(group, list) else [group])
    ]


def _is_generic_movement(tx_class: str, raw_tx_type: str) -> bool:
    if tx_class in (DEPOSIT_MOVEMENT_CLASS, INTEREST_MOVEMENT_CLASS):
        return False
    if tx_class == "ME" and raw_tx_type == "RETE.LIQUIDA":
        return False
    if tx_class == "0" and raw_tx_type == "INTERESES S/F":
        return False
    return True


def _map_account_movement(
    ref, name, raw_amount, currency, tx_date, iban=None
) -> AccountTx:
    amount = round(abs(raw_amount), 2)
    return AccountTx(
        id=uuid4(),
        ref=ref,
        name=name,
        amount=amount,
        currency=currency,
        type=TxType.INFLOW if raw_amount > 0 else TxType.OUTFLOW,
        product_type=ProductType.ACCOUNT,
        date=tx_date,
        entity=MY_INVESTOR,
        fees=Dezimal(0),
        retentions=Dezimal(0),
        net_amount=amount,
        source=DataSource.REAL,
        iban=iban,
    )


def _map_deposit_tx(
    ref, tx_type, name, amount, net, retentions, tx_date, currency
) -> Optional[DepositTx]:
    return DepositTx(
        id=uuid4(),
        ref=ref,
        name=name,
        amount=round(amount, 2),
        currency=currency,
        type=tx_type,
        date=tx_date,
        entity=MY_INVESTOR,
        product_type=ProductType.DEPOSIT,
        fees=Dezimal(0),
        retentions=round(retentions, 2),
        net_amount=round(net, 2),
        source=DataSource.REAL,
    )


def _map_account_tx(ref, name, amount, currency, tx_date, retentions, iban=None):
    amount = round(amount, 2)
    retentions = round(retentions, 2)
    net_amount = amount - retentions
    return AccountTx(
        id=uuid4(),
        ref=ref,
        name=name,
        amount=amount,
        currency=currency,
        type=TxType.INTEREST,
        product_type=ProductType.ACCOUNT,
        date=tx_date,
        entity=MY_INVESTOR,
        fees=Dezimal(0),
        retentions=retentions,
        retentions_estimated=True,
        net_amount=net_amount,
        interest_rate=None,
        avg_balance=None,
        source=DataSource.REAL,
        iban=iban,
    )


def _parse_asset_type(raw_asset_type) -> AssetType:
    if raw_asset_type == "VARIABLE_INCOME":
        asset_type = AssetType.EQUITY
    elif raw_asset_type == "FIXED_INCOME":
        asset_type = AssetType.FIXED_INCOME
    elif raw_asset_type == "MONEY_MARKET":
        asset_type = AssetType.MONEY_MARKET
    elif raw_asset_type == "MIXED":
        asset_type = AssetType.MIXED
    else:
        asset_type = AssetType.OTHER
    return asset_type


class MyInvestorFetcherV2(FinancialEntityFetcher):
    def __init__(self):
        self._client = MyInvestorAPIV2Client()
        self._old_txs_cursors: list[_OldTxsCursor] = []
        self._pending_signature: Optional[_PendingSignature] = None
        self._signed_request_id: Optional[str] = None
        self._cancel_event = asyncio.Event()
        self._has_unread_txs = False
        self._log = logging.getLogger(__name__)

    def cancel_login(self) -> None:
        self._cancel_event.set()

    def _reset_old_txs_state(self):
        self._old_txs_cursors = []
        self._pending_signature = None
        self._signed_request_id = None

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        if await self._client.is_under_maintenance():
            return EntityLoginResult(LoginResultCode.CURRENTLY_UNAVAILABLE)

        credentials = login_params.credentials
        two_factor = login_params.two_factor

        username, password = credentials["user"], credentials["password"]
        process_id, code, token = None, None, None
        if two_factor:
            process_id, code = two_factor.process_id, two_factor.code
            token = two_factor.token

        return await self._client.login(
            username,
            password,
            login_options=login_params.options,
            session=login_params.session,
            process_id=process_id,
            code=code,
            captcha_token=token,
            keychain=login_params.keychain,
        )

    async def global_position(self) -> GlobalPosition:
        account_entries = await self.fetch_accounts()
        accounts = [account for _, account, _ in account_entries]

        cards_data = await self.fetch_cards(account_entries)

        product_positions = await self.fetch_investments(account_entries)

        product_positions[ProductType.ACCOUNT] = Accounts(accounts)
        product_positions[ProductType.CARD] = Cards(cards_data)

        return GlobalPosition(
            id=uuid4(),
            entity=MY_INVESTOR,
            products=product_positions,
        )

    async def auto_contributions(self) -> AutoContributions:
        return await self.fetch_auto_contributions()

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        if options.stage == FetchStage.TWO_FACTOR_OLD_TXS:
            return await self._fetch_old_account_txs(registered_txs, options)

        self._reset_old_txs_state()
        accounts = await self._get_active_owned_accounts()

        target_accounts = [
            account
            for account in accounts
            if account["accountType"] in ["CASH_ACCOUNT", "CASH_PORTFOLIO"]
        ]

        investment_txs = []
        account_txs = []
        self._has_unread_txs = False

        min_creation_date = date.today()
        for account in target_accounts:
            account_id = account["accountId"]
            if not account_id or account_id == "null":
                continue
            creation_date = datetime.fromisoformat(account["creationDate"]).date()
            if creation_date < min_creation_date:
                min_creation_date = creation_date
            security_account = await self._get_related_security_account(account_id)
            related_security_account_id = (
                security_account["accountId"] if security_account else None
            )
            if related_security_account_id:
                investment_txs += await self._get_investment_txs(
                    registered_txs,
                    related_security_account_id,
                    creation_date,
                    options,
                )

            account_related_txs = await self._classify_account_txs(
                account,
                registered_txs,
                related_security_account_id,
                creation_date,
                options,
            )
            investment_txs += account_related_txs["deposit"]
            investment_txs += account_related_txs["portfolio"]
            investment_txs += account_related_txs["dividends"]
            account_txs += account_related_txs["interests"]
            account_txs += account_related_txs["movements"]

        pension_fund_txs = []
        pension_fund_accounts = await self._client.get_pension_accounts()
        for pension_account in pension_fund_accounts:
            pension_account_id = pension_account["accountId"]
            holders = pension_account.get("holders", [])
            user_is_owner = any([holder.get("me") for holder in holders])
            if not user_is_owner:
                continue

            try:
                pension_fund_txs += await self._fetch_pension_fund_txs(
                    pension_account_id, registered_txs, min_creation_date, options
                )
            except EntityAccessBlocked:
                raise
            except Exception as e:
                self._log.exception(f"Error getting pension fund txs: {e}")
                self._has_unread_txs = True

        investment_txs += pension_fund_txs

        return Transactions(
            investment=investment_txs,
            account=account_txs,
            incomplete=self._has_unread_txs,
        )

    async def _fetch_old_account_txs(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        signature_request_id = self._signed_request_id
        self._signed_request_id = None
        if not signature_request_id or not self._old_txs_cursors:
            return Transactions(investment=[], account=[])

        cursor = self._old_txs_cursors.pop(0)
        data = await self._get_account_flows(
            cursor.account, cursor.from_date, cursor.to_date, signature_request_id
        )
        if data.get("signatureRequestId"):
            raise ValueError("MyInvestor did not accept older movements signature")

        result = await self._classify_account_txs(
            cursor.account,
            registered_txs,
            cursor.related_security_account_id,
            cursor.from_date,
            options,
            data["flowList"],
        )
        self._advance_old_txs(cursor, data, options)
        return Transactions(
            investment=result["deposit"] + result["portfolio"] + result["dividends"],
            account=result["interests"] + result["movements"],
        )

    def _advance_old_txs(
        self, cursor: _OldTxsCursor, data: dict, options: FetchOptions
    ):
        # Each signature serves a single request, whose answer is silently cut to its
        # oldest movements. It is complete if its final balance is the one the next
        # movements, already read, start from.
        fetched_until = self._latest_account_tx_date(data["flowList"])
        is_cut = (
            fetched_until is not None
            and self._flows_balance(data, "endBalance") != cursor.next_balance
        )
        if is_cut and fetched_until > cursor.from_date:
            self._old_txs_cursors.insert(
                0, replace(cursor, from_date=fetched_until, resumed=True)
            )
        else:
            if is_cut and cursor.next_balance is not None:
                self._log.warning(
                    f"MyInvestor movements after {fetched_until} may be missing"
                )
            fetched_until = date.today()

        if cursor.entity_account_id:
            options.pointer_context = FetchPointerContext(
                entity_id=MY_INVESTOR.id, entity_account_id=cursor.entity_account_id
            )
            self._update_pointer(
                options,
                self._pointer_key(OLD_ACCOUNT_TXS_POINTER, cursor.account["accountId"]),
                fetched_until,
            )

    @staticmethod
    def _flows_balance(data: dict, key: str) -> Optional[Dezimal]:
        balance = data.get(key)
        return Dezimal(balance) if balance is not None else None

    async def request_old_txs_code(self) -> Optional[EntityLoginResult]:
        self._pending_signature = None
        if not self._old_txs_cursors:
            return None

        cursor = self._old_txs_cursors[0]
        data = await self._get_account_flows(
            cursor.account, cursor.from_date, cursor.to_date
        )
        signature_request_id = data.get("signatureRequestId")
        methods = _signature_methods(data)
        if not signature_request_id or INAPP_SIGNATURE_METHOD not in methods:
            self._log.warning(
                f"Unsupported MyInvestor older movements signature: {methods}"
            )
            self._old_txs_cursors = []
            return None

        await self._client.start_inapp_signature(signature_request_id)
        self._pending_signature = _PendingSignature(
            signature_request_id=signature_request_id, requested_at=time.monotonic()
        )
        self._cancel_event.clear()
        return EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            confirmation_type=LoginConfirmationType.IN_APP,
            process_id=signature_request_id,
            details={"oldTxsFetchedUntil": cursor.from_date.isoformat()}
            if cursor.resumed
            else None,
        )

    async def confirm_old_txs_code(self, two_factor: TwoFactor) -> EntityLoginResult:
        pending = self._pending_signature
        self._pending_signature = None
        if (
            not pending
            or time.monotonic() - pending.requested_at > OLD_TXS_SIGNATURE_TTL_SECONDS
            or (
                two_factor.process_id
                and two_factor.process_id != pending.signature_request_id
            )
        ):
            return EntityLoginResult(
                LoginResultCode.NOT_LOGGED,
                message="MyInvestor older movements signature expired or not requested",
            )

        status = await self._wait_for_signature(pending.signature_request_id)
        if status is None:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="Approval cancelled by user.",
            )
        if status != COMPLETE_SIGNATURE_STATUS:
            return EntityLoginResult(
                LoginResultCode.NOT_LOGGED,
                message=f"MyInvestor older movements signature not completed: {status}",
            )

        self._signed_request_id = pending.signature_request_id
        return EntityLoginResult(LoginResultCode.CREATED)

    async def _wait_for_signature(self, signature_request_id: str) -> Optional[str]:
        status = PENDING_SIGNATURE_STATUS
        deadline = time.monotonic() + SIGNATURE_APPROVAL_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            signature = await self._client.get_signature(signature_request_id)
            if self._cancel_event.is_set():
                return None
            status = signature.get("status")
            if (
                status != PENDING_SIGNATURE_STATUS
                or INAPP_SIGNATURE_METHOD not in _signature_methods(signature)
            ):
                return status
            try:
                await asyncio.wait_for(
                    self._cancel_event.wait(), timeout=SIGNATURE_POLL_INTERVAL_SECONDS
                )
                return None
            except TimeoutError:
                pass
        return status

    async def _get_investment_txs(
        self,
        registered_txs,
        related_security_account_id,
        min_date: date,
        options: Optional[FetchOptions] = None,
    ):
        fund_txs, stock_txs = [], []

        try:
            fund_txs = await self.fetch_fund_txs(
                related_security_account_id, registered_txs, min_date, options
            )
        except EntityAccessBlocked:
            raise
        except Exception as e:
            self._log.exception(f"Error getting fund txs: {e}")
            self._has_unread_txs = True

        try:
            stock_txs = await self.fetch_stock_txs(
                related_security_account_id, registered_txs, min_date, options
            )
        except EntityAccessBlocked:
            raise
        except Exception as e:
            self._log.exception(f"Error getting stock txs: {e}")
            self._has_unread_txs = True

        investment_txs = fund_txs + stock_txs

        return investment_txs

    def _pointer_key(self, prefix: str, remote_account_id: str) -> str:
        return f"{prefix}:{remote_account_id}"

    def _pointer_date(
        self, options: Optional[FetchOptions], key: str, fallback: date
    ) -> date:
        if not options or not options.pointer_context:
            return fallback

        pointer = options.pointer_context.pointers.get(key)
        return pointer.threshold if pointer else fallback

    def _update_pointer(
        self,
        options: Optional[FetchOptions],
        key: str,
        threshold: Optional[date],
    ):
        if not options or not options.pointer_context:
            return

        options.pointer_context.pointers[key] = FetchPointer(
            entity_id=options.pointer_context.entity_id,
            entity_account_id=options.pointer_context.entity_account_id,
            key=key,
            threshold=threshold or date.today(),
        )

    @staticmethod
    def _order_status(order: dict) -> str:
        return str(order.get("status") or order.get("orderStatus") or "").upper()

    @staticmethod
    def _order_date(order: dict) -> Optional[date]:
        raw_order_date = order.get("orderDate")
        if not raw_order_date:
            return None
        if isinstance(raw_order_date, datetime):
            return raw_order_date.date()
        if isinstance(raw_order_date, date):
            return raw_order_date
        try:
            return _parse_datetime(raw_order_date).date()
        except (TypeError, ValueError):
            return None

    @classmethod
    def _oldest_open_order_date(cls, orders: list[dict]) -> Optional[date]:
        open_order_dates = [
            order_date
            for order in orders
            if cls._order_status(order) in OPEN_ORDER_STATUSES
            and (order_date := cls._order_date(order)) is not None
        ]
        return min(open_order_dates) if open_order_dates else None

    @staticmethod
    def _account_tx_date(tx: dict) -> datetime:
        raw_op_date = tx["operationDate"]
        if isinstance(raw_op_date, str):
            return _parse_datetime(raw_op_date).astimezone(tzlocal())
        return datetime.fromtimestamp(raw_op_date / 1000).replace(tzinfo=tzlocal())

    @classmethod
    def _latest_account_tx_date(cls, txs: list[dict]) -> Optional[date]:
        tx_dates = [cls._account_tx_date(tx).date() for tx in txs]
        return max(tx_dates) if tx_dates else None

    async def _get_related_security_account(self, account_id: str) -> Optional[dict]:
        security_accounts = await self._client.get_security_accounts()

        for security_account in security_accounts:
            if security_account["cashAccountId"] == account_id:
                return security_account

        return None

    async def _get_active_owned_accounts(self) -> list[dict]:
        found = []
        accounts = await self._client.get_cash_accounts()

        for account in accounts:
            active = account.get("status") == "ACTIVE" or account.get("active")
            if not active:
                continue

            if account["accountType"] not in ACCOUNT_TYPE_MAP:
                continue

            holders = account["holders"]
            user_is_owner = any([holder.get("me") for holder in holders])
            if not user_is_owner:
                continue

            found.append(account)

        return found

    async def _classify_account_txs(
        self,
        account: dict,
        registered_txs,
        related_security_account_id,
        min_date: date,
        options: Optional[FetchOptions] = None,
        old_flows: Optional[list[dict]] = None,
    ):
        account_id = account["accountId"]
        account_type = account.get("accountType")
        cash_iban = normalize_iban(account.get("iban"))
        pointer_key = self._pointer_key(DEPOSIT_TXS_POINTER, account_id)
        movements_pointer_key = self._pointer_key(ACCOUNT_TXS_POINTER, account_id)
        has_pointer_context = (
            options is not None and options.pointer_context is not None
        )
        ignore_pointers = old_flows is not None or bool(
            options and options.two_factor_old_txs
        )
        today = date.today()
        include_movements = account_type == "CASH_ACCOUNT"
        include_dividends = include_movements and bool(related_security_account_id)
        dividends_pointer_key = self._pointer_key(
            DIVIDENDS_POINTER, related_security_account_id
        )
        dividends_min_date = min_date
        if include_dividends and not ignore_pointers:
            fallback = min_date
            if registered_txs and not (options and options.deep):
                fallback = self._pointer_date(options, movements_pointer_key, today)
            dividends_threshold = self._pointer_date(
                options, dividends_pointer_key, fallback
            )
            dividends_min_date = max(
                min_date,
                min(dividends_threshold, today) - timedelta(days=SETTLEMENT_MAX_DAYS),
            )
        movements_min_date = max(min_date, today - ACCOUNT_MOVEMENTS_MAX_LOOKBACK)
        if has_pointer_context and not ignore_pointers:
            min_date = min(self._pointer_date(options, pointer_key, min_date), today)
            movements_min_date = min(
                self._pointer_date(options, movements_pointer_key, movements_min_date),
                today,
            )
        if include_movements:
            min_date = min(min_date, movements_min_date)
        if include_dividends:
            min_date = min(min_date, dividends_min_date)
        portfolio_account_details = {}

        if account_type == "CASH_PORTFOLIO":
            portfolio_account_details = await self._client.get_security_account_details(
                related_security_account_id
            )

        deposit_txs = []
        interest_txs = []
        portfolio_txs = []
        movement_txs = []
        dividend_candidates = {}
        result = {
            "deposit": deposit_txs,
            "interests": interest_txs,
            "portfolio": portfolio_txs,
            "movements": movement_txs,
            "dividends": [],
        }

        flows = (
            self._fetched_account_flows(old_flows)
            if old_flows is not None
            else self._account_flows(
                account,
                related_security_account_id,
                min_date,
                has_pointer_context,
                options,
            )
        )
        latest_fetched_tx_date = None
        async for raw_txs in flows:
            current_latest_tx_date = self._latest_account_tx_date(raw_txs)
            if current_latest_tx_date and (
                latest_fetched_tx_date is None
                or current_latest_tx_date > latest_fetched_tx_date
            ):
                latest_fetched_tx_date = current_latest_tx_date

            for tx in raw_txs:
                ref = tx["reference"]
                if (
                    include_dividends
                    and tx.get("operationClass") == DIVIDEND_MOVEMENT_CLASS
                    and tx.get("operationType") == DIVIDEND_MOVEMENT_TYPE
                    and self._account_tx_date(tx).date() >= dividends_min_date
                    and Dezimal(tx["amount"]) > 0
                    and self._dividend_ref(related_security_account_id, ref)
                    not in registered_txs
                ):
                    dividend_candidates[ref] = tx
                if ref in registered_txs:
                    continue

                tx_class = tx.get("operationClass")
                raw_tx_type = tx["operationType"]
                tx_date = self._account_tx_date(tx)
                currency = tx["currency"]
                name = tx["concept"].strip()
                raw_amount = Dezimal(tx["amount"])
                amount = abs(raw_amount)

                if tx_class == DEPOSIT_MOVEMENT_CLASS:
                    if raw_tx_type == "ABONO LIQUIDAC DEPO":
                        related_deposit_data = tx.get("depositSettlementDetails")
                        if not related_deposit_data:
                            self._log.warning(
                                f"No associated deposit data found for deposit maturity of tx {ref}, simulating full repayment"
                            )
                            deposit_txs.append(
                                _map_deposit_tx(
                                    ref,
                                    TxType.REPAYMENT,
                                    name,
                                    amount,
                                    amount,
                                    Dezimal(0),
                                    tx_date,
                                    currency,
                                )
                            )
                            continue

                        deposit_amount = Dezimal(related_deposit_data["amount"])
                        net_interest = Dezimal(
                            related_deposit_data["netInterestAmount"]
                        )
                        interest = Dezimal(related_deposit_data["grossInterestAmount"])
                        retentions = interest - net_interest

                        deposit_txs.append(
                            _map_deposit_tx(
                                ref,
                                TxType.REPAYMENT,
                                name,
                                deposit_amount,
                                deposit_amount,
                                Dezimal(0),
                                tx_date,
                                currency,
                            )
                        )

                        deposit_txs.append(
                            _map_deposit_tx(
                                ref + "_INT",
                                TxType.INTEREST,
                                name,
                                interest,
                                net_interest,
                                retentions,
                                tx_date,
                                currency,
                            )
                        )

                    elif raw_tx_type == "CARGO P/DEPOSITO":
                        deposit_txs.append(
                            _map_deposit_tx(
                                ref,
                                TxType.INVESTMENT,
                                name,
                                amount,
                                amount,
                                Dezimal(0),
                                tx_date,
                                currency,
                            )
                        )

                elif tx_class == INTEREST_MOVEMENT_CLASS:
                    if (
                        raw_tx_type == "LIQUIDAC. INTERESES"
                    ):  # Old one, retention is already deducted
                        net_amount = amount
                        amount = net_amount / (1 - CAPITAL_GAINS_BASE_TAX)
                        retentions = amount - net_amount
                        interest_txs.append(
                            _map_account_tx(
                                ref,
                                name,
                                amount,
                                currency,
                                tx_date,
                                retentions,
                                cash_iban,
                            )
                        )

                elif tx_class == "ME":
                    if raw_tx_type == "RETE.LIQUIDA":
                        pass

                elif tx_class == "0":
                    if raw_tx_type == "INTERESES S/F":
                        amount = raw_amount
                        retentions = amount * CAPITAL_GAINS_BASE_TAX
                        interest_txs.append(
                            _map_account_tx(
                                ref,
                                name,
                                amount,
                                currency,
                                tx_date,
                                retentions,
                                cash_iban,
                            )
                        )

                # Portfolio management / custody fees (only for portfolio accounts)
                elif (
                    account_type == "CASH_PORTFOLIO"
                    and "COMISION" in raw_tx_type.upper()
                ):
                    account_iban = account.get("iban")
                    fee_amount = abs(Dezimal(tx["amount"]))
                    portfolio_name = portfolio_account_details.get("portfolioName")
                    if fee_amount > 0:
                        portfolio_txs.append(
                            FundPortfolioTx(
                                id=uuid4(),
                                ref=ref,
                                name=name,
                                amount=fee_amount,
                                currency=currency,
                                type=TxType.FEE,
                                date=tx_date,
                                entity=MY_INVESTOR,
                                source=DataSource.REAL,
                                product_type=ProductType.FUND_PORTFOLIO,
                                fees=fee_amount,
                                portfolio_name=portfolio_name,
                                iban=account_iban,
                            )
                        )

                if (
                    include_movements
                    and raw_amount != 0
                    and tx_date.date() >= movements_min_date
                    and _is_generic_movement(tx_class, raw_tx_type)
                ):
                    movement_txs.append(
                        _map_account_movement(
                            ref, name, raw_amount, currency, tx_date, cash_iban
                        )
                    )

        self._update_pointer(options, pointer_key, latest_fetched_tx_date)
        if include_movements:
            self._update_pointer(options, movements_pointer_key, latest_fetched_tx_date)
        if include_dividends:
            dividends = await self._fetch_dividends(
                related_security_account_id, list(dividend_candidates.values())
            )
            result["dividends"] = dividends
            linked_refs = {tx.linked_tx: tx.ref for tx in dividends}
            for movement in movement_txs:
                movement.linked_tx = linked_refs.get(movement.ref)
            unresolved_dates = [
                self._account_tx_date(tx).date()
                for ref, tx in dividend_candidates.items()
                if ref not in linked_refs
            ]
            self._update_pointer(
                options,
                dividends_pointer_key,
                min(unresolved_dates) if unresolved_dates else today,
            )
        return result

    async def _get_account_flows(
        self,
        account: dict,
        from_date: date,
        to_date: date,
        signature_id: Optional[str] = None,
    ) -> dict:
        signature = {"signature_id": signature_id} if signature_id else {}
        account_uuid = account.get("accountUuid")
        if account_uuid and account_uuid != "null":
            return await self._client.get_account_movements(
                account_uuid, from_date, to_date, version=3, **signature
            )
        return await self._client.get_account_movements(
            account["accountId"], from_date, to_date, **signature
        )

    async def _account_flows(
        self,
        account: dict,
        related_security_account_id: Optional[str],
        min_date: date,
        clamp: bool,
        options: Optional[FetchOptions],
    ):
        to_date = date.today()
        from_date = to_date + timedelta(days=1)
        unsigned_from_date = to_date - ACCOUNT_TX_UNSIGNED_LOOKBACK
        next_balance = None
        while from_date > min_date:
            from_date -= ACCOUNT_TX_FETCH_STEP
            if clamp:
                from_date = max(from_date, min_date)
            data = await self._get_account_flows(account, from_date, to_date)
            is_locked = bool(data.get("signatureRequestId"))
            if is_locked and from_date < unsigned_from_date <= to_date:
                from_date = unsigned_from_date
                data = await self._get_account_flows(account, from_date, to_date)
            if not data.get("signatureRequestId"):
                yield data["flowList"]
                if data["flowList"]:
                    next_balance = self._flows_balance(data, "startBalance")
                to_date = from_date - timedelta(days=1)
            if is_locked:
                if min_date <= to_date:
                    self._queue_old_txs(
                        _OldTxsCursor(
                            account=account,
                            related_security_account_id=related_security_account_id,
                            from_date=min_date,
                            to_date=to_date,
                            next_balance=next_balance,
                        ),
                        options,
                    )
                return

    def _queue_old_txs(self, cursor: _OldTxsCursor, options: Optional[FetchOptions]):
        self._has_unread_txs = True
        if not options or not options.two_factor_old_txs:
            self._log.info(
                f"MyInvestor requires signature for movements until {cursor.to_date}, skipping"
            )
            return

        if options.pointer_context:
            cursor = replace(
                cursor, entity_account_id=options.pointer_context.entity_account_id
            )
        fetched_until = self._pointer_date(
            options,
            self._pointer_key(OLD_ACCOUNT_TXS_POINTER, cursor.account["accountId"]),
            cursor.from_date,
        )
        if fetched_until > cursor.from_date:
            cursor = replace(cursor, from_date=fetched_until, resumed=True)
        if cursor.from_date <= cursor.to_date:
            self._old_txs_cursors.append(cursor)

    @staticmethod
    async def _fetched_account_flows(flows: list[dict]):
        yield flows

    @staticmethod
    def _dividend_ref(securities_account_id: str, cash_ref: str) -> str:
        return f"dividend:{securities_account_id}:{cash_ref}"

    @staticmethod
    def _dividend_name(value: str) -> str:
        if not isinstance(value, str):
            return ""
        return " ".join(value.strip().removesuffix("@").split()).upper()

    @staticmethod
    def _dividend_dates(data: dict) -> list[date]:
        dates = []
        for key in ("operationDate", "execDate", "valueDate"):
            value = data.get(key)
            if not value:
                continue
            try:
                dates.append(_parse_datetime(value).date())
            except (TypeError, ValueError):
                continue
        return dates

    @classmethod
    def _dividend_event_matches(cls, flow: dict, event: dict) -> bool:
        if (
            event.get("eventType") != "DE"
            or not all(
                isinstance(event.get(key), str) and event[key]
                for key in ("eventId", "isin", "toolDescription")
            )
            or cls._dividend_name(flow["concept"])
            != cls._dividend_name(event["toolDescription"])
        ):
            return False
        return any(
            abs((flow_date - event_date).days) <= SETTLEMENT_MAX_DAYS
            for flow_date in cls._dividend_dates(flow)
            for event_date in cls._dividend_dates(event)
            if event_date <= date.today()
        )

    def _map_dividend(
        self, securities_account_id: str, flow: dict, event: dict, details: dict
    ) -> Optional[StockTx]:
        if (
            details.get("eventType") != "DE"
            or details.get("originEmissionIsin") != event["isin"]
            or details.get("eventCurrency") != flow["currency"]
            or details.get("originEmissionCurrency") != flow["currency"]
            or flow["currency"] != "EUR"
            or self._dividend_name(details.get("toolDescription") or "")
            != self._dividend_name(event["toolDescription"])
            or (details.get("ticker") and details["ticker"] != event.get("ticker"))
            or not self._dividend_dates(details)
        ):
            return None
        if not any(
            abs((flow_date - event_date).days) <= SETTLEMENT_MAX_DAYS
            for flow_date in self._dividend_dates(flow)
            for event_date in self._dividend_dates(details)
        ):
            return None
        operation_ref = flow.get("operationRef") or ""
        if not isinstance(operation_ref, str):
            return None
        quantity_match = re.search(
            r"@\s+([0-9]+(?:\.[0-9]+)?)\s+[0-9]+\s*$", operation_ref
        )
        if operation_ref.count("@") != 1 or not quantity_match:
            return None
        try:
            shares = Dezimal(quantity_match.group(1))
            gross_per_share = Dezimal(details["taxSharesMarketExpenses"])
            origin_tax = Dezimal(details["taxSharesOriginWithholding"])
            destination_tax = Dezimal(details["taxSharesDestinationWithholding"])
            expense_rate = Dezimal(details["marketExpensesPercent"])
            net_amount = Dezimal(flow["amount"])
            values = (
                shares,
                gross_per_share,
                origin_tax,
                destination_tax,
                expense_rate,
                net_amount,
            )
            if not all(value.val.is_finite() for value in values):
                return None
            if (
                shares <= 0
                or gross_per_share <= 0
                or origin_tax < 0
                or destination_tax < 0
                or expense_rate != 0
                or net_amount <= 0
            ):
                return None
            gross = gross_per_share * shares
            withholding = (origin_tax + destination_tax) * shares
            amount = round(gross, 2)
            retentions = round(withholding, 2)
            if (
                round(gross - withholding, 2) != net_amount
                or amount != net_amount + retentions
            ):
                return None
        except (KeyError, TypeError, ValueError, ArithmeticError):
            return None
        return StockTx(
            id=uuid4(),
            ref=self._dividend_ref(securities_account_id, flow["reference"]),
            name=event["toolDescription"].strip(),
            amount=amount,
            net_amount=net_amount,
            currency=flow["currency"],
            type=TxType.DIVIDEND,
            date=self._account_tx_date(flow),
            entity=MY_INVESTOR,
            isin=event["isin"],
            ticker=event.get("ticker"),
            market=event.get("marketId"),
            shares=shares,
            price=Dezimal(0),
            fees=Dezimal(0),
            retentions=retentions,
            product_type=ProductType.STOCK_ETF,
            source=DataSource.REAL,
            linked_tx=flow["reference"],
        )

    async def _fetch_dividends(
        self, securities_account_id: str, flows: list[dict]
    ) -> list[StockTx]:
        if not flows:
            return []
        try:
            events = await self._client.get_financial_events(securities_account_id)
        except EntityAccessBlocked:
            raise
        except Exception:
            self._log.exception("Could not fetch MyInvestor dividend events")
            self._has_unread_txs = True
            return []
        if not isinstance(events, list) or any(
            not isinstance(event, dict) for event in events
        ):
            self._log.warning("Invalid MyInvestor dividend events response")
            self._has_unread_txs = True
            return []
        details_by_id = {}
        matches = {}
        event_uses = {}
        for flow in flows:
            candidates = []
            for event in events:
                if not self._dividend_event_matches(flow, event):
                    continue
                event_id = event["eventId"]
                if event_id not in details_by_id:
                    try:
                        details_by_id[
                            event_id
                        ] = await self._client.get_financial_event_details(
                            securities_account_id, event_id
                        )
                    except EntityAccessBlocked:
                        raise
                    except Exception:
                        self._log.exception(
                            "Could not fetch MyInvestor dividend details"
                        )
                        self._has_unread_txs = True
                        details_by_id[event_id] = None
                details = details_by_id[event_id]
                if not isinstance(details, dict):
                    candidates.append((event_id, None))
                    continue
                dividend = self._map_dividend(
                    securities_account_id, flow, event, details
                )
                if dividend:
                    candidates.append((event_id, dividend))
                    event_uses[event_id] = event_uses.get(event_id, 0) + 1
            matches[flow["reference"]] = candidates
        dividends = []
        for cash_ref, candidates in matches.items():
            if len(candidates) == 1:
                event_id, dividend = candidates[0]
                if dividend and event_uses[event_id] == 1:
                    dividends.append(dividend)
                    continue
            self._log.warning(
                "MyInvestor dividend flow %s could not be uniquely reconciled", cash_ref
            )
        return dividends

    async def fetch_accounts(self) -> list[tuple[dict, Account, dict | None]]:
        accounts = await self._get_active_owned_accounts()
        self._log.debug(f"Found {len(accounts)} active owned accounts")

        accounts_with_security = []

        for account in accounts:
            account_id = account.get("accountId")

            account_type = ACCOUNT_TYPE_MAP[account["accountType"]]
            account_uuid = account.get("accountUuid")
            no_id = not account_id or account_id == "null"
            account_id = account_uuid if no_id else account_id
            if not account_uuid and no_id:
                continue

            alias = account.get("alias")
            self._log.debug(f"Processing account {alias} ({account_id})")

            accounts_version = 3 if no_id else 2
            current_interest_rate = await self._get_account_remuneration(
                account_id, version=accounts_version
            )
            security_account = None
            if not no_id:
                security_account = await self._get_related_security_account(account_id)

            if security_account:
                self._log.debug(
                    f"Found related security account {security_account.get('accountId')}"
                )

            iban = account.get("iban")
            total = Dezimal(account.get("enabledBalance") or 0)
            retained = Dezimal(account.get("withheldBalance") or 0)
            currency = account.get("currency") or "EUR"

            entry = (
                account,
                Account(
                    id=uuid4(),
                    total=total,
                    currency=currency,
                    name=alias,
                    iban=iban,
                    type=account_type,
                    retained=retained,
                    interest=current_interest_rate,
                ),
                security_account,
            )

            accounts_with_security.append(entry)

        return accounts_with_security

    async def _get_account_remuneration(self, account_id, version: int = 2) -> Dezimal:
        current_interest_rate = Dezimal(0)
        try:
            remuneration_details = await self._client.get_account_remuneration(
                account_id, version=version
            )

            raw_tae_promotion = remuneration_details.get("taePromotion") or None
            if raw_tae_promotion:
                current_interest_rate = round(raw_tae_promotion / 100, 4)

            if not current_interest_rate or current_interest_rate == 0:
                raw_remuneration_percentage = (
                    remuneration_details.get("remunerationPercentage") or None
                )
                if raw_remuneration_percentage:
                    current_interest_rate = round(
                        Dezimal(raw_remuneration_percentage) / 100, 4
                    )
            else:
                raw_calculate_tae_average = (
                    remuneration_details.get("calculateTaeAverage") or None
                )
                if raw_calculate_tae_average:
                    current_interest_rate = round(
                        Dezimal(raw_calculate_tae_average) / 100, 4
                    )
        except EntityAccessBlocked:
            raise
        except Exception as e:
            self._log.exception(f"Error getting account remuneration: {e}")

        return current_interest_rate

    async def fetch_cards(self, accounts: list[tuple]) -> list[Card]:
        valid_accounts = [
            (raw_account["accountId"], account)
            for raw_account, account, _ in accounts
            if raw_account.get("accountId") and raw_account.get("accountId") != "null"
        ]
        if not valid_accounts:
            return []

        cards = []
        raw_cards = await self._client.get_cards()

        for account_id, account in valid_accounts:
            account_cards = [
                card for card in raw_cards if card.get("accountId") == account_id
            ]
            credit_card = next(
                (card for card in account_cards if card["cardType"] == "CREDIT"), None
            )
            debit_card = next(
                (card for card in account_cards if card["cardType"] == "DEBIT"), None
            )

            if credit_card:
                credit_card_tx = await self._client.get_card_totals(
                    credit_card["cardId"]
                )
                credit_pan = credit_card["pan"].split(" ")[-1]
                credit_active = credit_card["status"] == "ACTIVATE"
                credit_limit = credit_card_tx.get("limit")
                used = credit_card_tx.get("consumedMonth") or 0

                cards.append(
                    Card(
                        id=uuid4(),
                        ending=credit_pan,
                        currency="EUR",
                        type=CardType.CREDIT,
                        limit=Dezimal(credit_limit) if credit_limit else None,
                        used=abs(Dezimal(used)),
                        active=credit_active,
                        related_account=account.id,
                    )
                )

            if debit_card:
                debit_pan = debit_card["pan"].split(" ")[-1]
                debit_card_totals = await self._client.get_card_totals(
                    debit_card["cardId"]
                )
                debit_active = debit_card["status"] == "ACTIVATE"
                disposable = debit_card_totals.get("disposable")
                used = debit_card_totals.get("consumedMonth") or 0

                cards.append(
                    Card(
                        id=uuid4(),
                        ending=debit_pan,
                        currency="EUR",
                        type=CardType.DEBIT,
                        limit=Dezimal(disposable) if disposable else None,
                        used=abs(Dezimal(used)),
                        active=debit_active,
                        related_account=account.id,
                    )
                )

        return cards

    async def fetch_deposits(self) -> Deposits:
        deposits_raw = await self._client.get_deposits()
        if not deposits_raw:
            return Deposits([])

        deposit_list = [
            Deposit(
                id=uuid4(),
                name=deposit["depositName"],
                amount=round(Dezimal(deposit["amount"]), 2),
                currency="EUR",
                expected_interests=round(Dezimal(deposit["grossInterest"]), 2),
                interest_rate=round(Dezimal(deposit["tae"]) / 100, 4),
                maturity=_parse_datetime(deposit["expirationDate"]).date(),
                creation=_parse_datetime(deposit["creationDate"]),
            )
            for deposit in deposits_raw
        ]

        return Deposits(deposit_list)

    async def fetch_credits(self) -> Credits:
        try:
            credit_accounts_raw = await self._client.get_credit_accounts()
        except EntityAccessBlocked:
            raise
        except Exception as e:
            self._log.exception(f"Error fetching credit accounts: {e}")
            return Credits([])

        credit_list = []
        for credit in credit_accounts_raw:
            if not credit.get("enabled"):
                continue

            lending_request = credit.get("lendingRequest", {})
            interest_rate = Dezimal(lending_request.get("tin", 0)) / 100

            guarantees = lending_request.get("guarantees", [])
            pledged_amount = None
            if guarantees:
                pledged_amount = sum(
                    (Dezimal(g.get("currentAmount", 0)) for g in guarantees),
                    Dezimal(0),
                )

            creation = None
            raw_create_date = lending_request.get("createDate")
            if raw_create_date:
                creation = datetime.fromisoformat(raw_create_date).date()

            credit_list.append(
                CreditDetail(
                    id=uuid4(),
                    currency="EUR",
                    credit_limit=Dezimal(credit.get("creditLimit", 0)),
                    drawn_amount=Dezimal(credit.get("currentAmount", 0)),
                    interest_rate=round(interest_rate, 6),
                    name=credit.get("alias"),
                    pledged_amount=pledged_amount,
                    creation=creation,
                )
            )

        return Credits(credit_list)

    async def fetch_investments(self, account_entries: list[tuple]) -> ProductPositions:
        deposits = await self.fetch_deposits()

        funds = []
        stocks = []
        for raw_account, _, security_account in account_entries:
            if not security_account or raw_account["accountType"] != "CASH_ACCOUNT":
                continue

            security_account_id = security_account.get("accountId")
            self._log.debug(f"Fetching securities account {security_account_id}")

            security_account_details = await self._client.get_security_account_details(
                security_account_id
            )
            investments = security_account_details.get(
                "securitiesAccountInvestments", {}
            )

            broker_investments = investments.get("BROKER")
            found_stocks = await self._get_stock_investments(broker_investments)
            self._log.debug(f"Found {len(found_stocks)} stocks")
            stocks += found_stocks

            found_funds = await self._get_fund_investments(
                investments, security_account_id
            )
            self._log.debug(f"Found {len(found_funds)} funds")
            funds += found_funds

        portfolio_cash_accounts = []
        for raw_account, acc, security_account in account_entries:
            if raw_account["accountType"] != "CASH_PORTFOLIO":
                continue

            portfolio_security_account_id = security_account.get("accountId")
            self._log.debug(
                f"Fetching portfolio securities account {portfolio_security_account_id}"
            )

            portfolio_account_details = await self._client.get_security_account_details(
                portfolio_security_account_id
            )
            portfolio_account_investments = portfolio_account_details.get(
                "securitiesAccountInvestments", {}
            )

            portfolio_id = uuid4()

            portfolio_funds = await self._get_fund_investments(
                portfolio_account_investments,
                portfolio_security_account_id,
                portfolio_id,
            )
            self._log.debug(f"Found {len(portfolio_funds)} portfolio funds")

            market_value = Dezimal(portfolio_account_details.get("marketValue") or 0)
            total_invested = Dezimal(
                portfolio_account_details.get("totalInvested") or 0
            )

            portfolio_cash_accounts.append(
                FundPortfolio(
                    id=portfolio_id,
                    name=portfolio_account_details.get("portfolioName"),
                    currency="EUR",
                    initial_investment=total_invested,
                    market_value=market_value,
                    account_id=acc.id,
                )
            )

            funds += portfolio_funds

        pension_fund_accounts = await self._client.get_pension_accounts()
        for pension_account in pension_fund_accounts:
            pension_account_id = pension_account["accountId"]
            holders = pension_account.get("holders", [])
            user_is_owner = any([holder.get("me") for holder in holders])
            if not user_is_owner:
                continue

            raw_pension_investments = await self._client.get_pension_account_details(
                pension_account_id
            )

            pension_fund_data = await self._get_pension_fund_investment(
                raw_pension_investments, pension_account_id
            )

            self._log.debug(f"Found {len(pension_fund_data)} pension funds")
            funds += pension_fund_data

        return {
            ProductType.STOCK_ETF: StockInvestments(stocks),
            ProductType.FUND: FundInvestments(funds),
            ProductType.FUND_PORTFOLIO: FundPortfolios(portfolio_cash_accounts),
            ProductType.DEPOSIT: deposits,
            ProductType.CREDIT: await self.fetch_credits(),
        }

    async def _get_pension_fund_investment(
        self, investments, pension_account_id
    ) -> list[FundDetail]:
        fund_list = []

        for fund in investments:
            dgs_code = fund.get("dgsCode")
            fund_details = await self._client.get_fund_details(dgs_code)

            name = fund_details.get("name") or fund.get("name")

            raw_asset_type = fund_details.get("assetType")
            asset_type = _parse_asset_type(raw_asset_type)

            raw_issuer = fund_details.get("agent")
            issuer = resolve_issuer(raw_issuer, name)

            key_info_sheet = fund_details.get("urlKiid")

            fund_list.append(
                FundDetail(
                    id=uuid4(),
                    name=name,
                    isin=dgs_code,
                    market=None,
                    shares=Dezimal(fund.get("shares", 0)),
                    initial_investment=round(Dezimal(fund.get("totalInvested", 0)), 4),
                    average_buy_price=round(Dezimal(fund.get("averageCost", 0)), 8),
                    market_value=round(Dezimal(fund.get("marketValue", 0)), 4),
                    currency=fund.get("currency", "EUR"),
                    type=FundType.PENSION_FUND,
                    asset_type=asset_type,
                    info_sheet_url=key_info_sheet,
                    issuer=issuer,
                    source=DataSource.REAL,
                )
            )

        return fund_list

    async def _fetch_pension_fund_txs(
        self,
        pension_account_id: str,
        registered_txs: set[str],
        min_date: date,
        options: Optional[FetchOptions] = None,
    ) -> list[FundTx]:
        fund_txs = []
        pointer_key = self._pointer_key(PENSION_ORDERS_POINTER, pension_account_id)
        min_date = self._pointer_date(options, pointer_key, min_date)
        raw_fund_orders = await self._client.get_pension_plan_orders(
            pension_account_id=pension_account_id,
            from_date=min_date,
            status=None,
        )
        oldest_open_order_date = self._oldest_open_order_date(raw_fund_orders)
        unread_order_dates = [oldest_open_order_date] if oldest_open_order_date else []

        for order in raw_fund_orders:
            ref = order["reference"]
            if ref in registered_txs:
                continue

            if self._order_status(order) != EXECUTABLE_ORDER_STATUS:
                continue

            raw_operation_type = order["operationType"]
            if raw_operation_type == "PLAN_CONTRIBUTION":
                operation_type = TxType.BUY

            else:
                self._log.warning(
                    f"Unknown operation type {raw_operation_type} for tx {ref}"
                )
                continue

            raw_order_details = await self._client.get_pension_plan_order_details(
                pension_account_id, ref
            )
            try:
                fund_tx = self._map_pension_order(
                    order, raw_order_details, operation_type
                )
            except Exception as e:
                self._log.exception(f"Error reading pension order {ref}: {e}")
                self._has_unread_txs = True
                unread_order_dates.append(self._order_date(order) or min_date)
                continue
            if fund_tx:
                fund_txs.append(fund_tx)

        self._update_pointer(
            options, pointer_key, min(unread_order_dates, default=None)
        )
        return fund_txs

    def _map_pension_order(
        self, order: dict, raw_order_details: dict, operation_type: TxType
    ) -> Optional[FundTx]:
        ref = order["reference"]
        order_date = datetime.strptime(order["orderDate"], DATE_FORMAT)
        shares = Dezimal(raw_order_details.get("executedShares") or 0)
        linked_ops = raw_order_details.get("relatedOperations")
        if not linked_ops and shares == 0:
            self._log.info(f"Skipping cancelled pension order {ref}")
            return None

        execution_op = linked_ops[0]
        return FundTx(
            id=uuid4(),
            ref=ref,
            name=order["fundName"].strip(),
            amount=round(
                Dezimal(execution_op.get("grossAmountOperationFundCurrency") or 0), 2
            ),
            net_amount=round(
                Dezimal(execution_op.get("netAmountFundCurrency") or 0), 2
            ),
            currency=order["currency"],
            type=operation_type,
            order_date=order_date,
            entity=MY_INVESTOR,
            isin=order["dgsCode"],
            shares=round(shares, 4),
            price=round(Dezimal(execution_op.get("liquidationValue") or 0), 4),
            market=order["market"],
            fees=round(Dezimal(execution_op.get("commissions") or 0), 2),
            retentions=Dezimal(0),
            date=order_date,
            product_type=ProductType.FUND,
            fund_type=FundType.PENSION_FUND,
            source=DataSource.REAL,
        )

    def _map_periodic_contribution(self, auto_contribution):
        raw_frequency = auto_contribution.get("contributionTimeFrame", {}).get(
            "recurrence"
        )
        frequency = CONTRIBUTION_FREQUENCY.get(raw_frequency)
        if not frequency:
            self._log.warning(f"Unknown contribution frequency: {raw_frequency}")
            return None

        def get_date(date_str):
            if not date_str:
                return None
            return datetime.strptime(date_str, DATE_FORMAT).date()

        target_account_alias = auto_contribution.get("toAccountAlias")
        fund_name = auto_contribution.get("fundName")
        isin = auto_contribution.get("isin")
        target_cash_account = auto_contribution.get("toAccountIban")
        alias = auto_contribution.get("alias")

        target_name = fund_name or target_account_alias
        alias = alias or target_name
        target = isin or target_cash_account
        target_type = (
            ContributionTargetType.FUND
            if fund_name
            else ContributionTargetType.FUND_PORTFOLIO
        )
        target_account_type = auto_contribution.get("toAccountType")
        target_subtype = None
        if target_type == ContributionTargetType.FUND:
            if target_account_type == "SECURITIES_ACCOUNT":
                target_subtype = ContributionTargetSubtype.MUTUAL_FUND
            elif target_account_type == "PENSION_PLAN":
                target_subtype = ContributionTargetSubtype.PENSION_FUND

        return PeriodicContribution(
            id=uuid4(),
            alias=alias,
            target=target,
            target_name=target_name,
            target_type=target_type,
            target_subtype=target_subtype,
            amount=round(Dezimal(auto_contribution["amount"]), 2),
            currency=SYMBOL_CURRENCY_MAP.get(auto_contribution["currency"], "EUR"),
            since=get_date(auto_contribution["contributionTimeFrame"]["startDate"]),
            until=get_date(auto_contribution["contributionTimeFrame"]["endDate"]),
            frequency=frequency,
            active=auto_contribution["status"] == "ACTIVE",
            source=DataSource.REAL,
        )

    async def fetch_auto_contributions(self) -> AutoContributions:
        auto_contributions = await self._client.get_auto_contributions()

        periodic_contributions = [
            self._map_periodic_contribution(auto_contribution)
            for auto_contribution in auto_contributions
            if auto_contribution.get("contributionType") == "ONE_DATE"
            and auto_contribution.get("status") in ACTIVE_CONTRIBUTION_STATUSES
        ]

        return AutoContributions(periodic=periodic_contributions)

    async def fetch_fund_txs(
        self,
        securities_account_id: str,
        registered_txs: set[str],
        min_date: date,
        options: Optional[FetchOptions] = None,
    ) -> list[FundTx]:
        pointer_key = self._pointer_key(FUND_ORDERS_POINTER, securities_account_id)
        min_date = self._pointer_date(options, pointer_key, min_date)
        raw_fund_orders = await self._client.get_fund_orders(
            securities_account_id=securities_account_id,
            from_date=min_date,
            status=None,
        )
        oldest_open_order_date = self._oldest_open_order_date(raw_fund_orders)
        unread_order_dates = [oldest_open_order_date] if oldest_open_order_date else []

        fund_txs = []
        for order in raw_fund_orders:
            ref = order["reference"]

            if ref in registered_txs:
                continue

            if self._order_status(order) != EXECUTABLE_ORDER_STATUS:
                continue

            raw_operation_type = order.get("operationType")
            if raw_operation_type in FUND_INVESTMENT_TXS:
                operation_type = TxType.BUY
            elif raw_operation_type in FUND_REIMBURSEMENT_TXS:
                operation_type = TxType.SELL
            elif raw_operation_type in FUND_TRANSFER_IN_TXS:
                operation_type = TxType.TRANSFER_IN
            elif raw_operation_type in FUND_TRANSFER_OUT_TXS:
                operation_type = TxType.TRANSFER_OUT
            elif raw_operation_type in {"IIC_SWITCH_REGISTRATION"}:
                operation_type = TxType.SWITCH_TO
            elif raw_operation_type in {"IIC_SWITCH_DEREGISTRATION"}:
                operation_type = TxType.SWITCH_FROM
            else:
                self._log.warning(
                    f"Unknown operation type {raw_operation_type} for tx {ref}"
                )
                continue

            raw_order_details = await self._client.get_fund_order_details(
                securities_account_id, ref
            )
            try:
                fund_tx = self._map_fund_order(order, raw_order_details, operation_type)
            except Exception as e:
                self._log.exception(f"Error reading fund order {ref}: {e}")
                self._has_unread_txs = True
                unread_order_dates.append(self._order_date(order) or min_date)
                continue
            if fund_tx:
                fund_txs.append(fund_tx)

        self._update_pointer(
            options, pointer_key, min(unread_order_dates, default=None)
        )
        return fund_txs

    def _map_fund_order(
        self, order: dict, raw_order_details: dict, operation_type: TxType
    ) -> Optional[FundTx]:
        ref = order["reference"]
        order_date = _parse_datetime(raw_order_details["orderDate"])
        execution_op, execution_date = None, None

        shares = Dezimal(raw_order_details.get("executedShares") or 0)
        price = Dezimal(raw_order_details.get("liquidationValue") or 0)
        amount = Dezimal(raw_order_details.get("grossAmountOperationFundCurrency") or 0)
        net_amount = Dezimal(raw_order_details.get("netAmountFundCurrency") or 0)
        fees = Dezimal(raw_order_details.get("commissions") or 0)

        if raw_order_details.get("executionDate"):
            execution_date = _parse_datetime(raw_order_details["executionDate"])

        linked_ops = raw_order_details.get("relatedOperations", [])
        if linked_ops:
            ops_amount, ops_net_amount, ops_fees, counted_shares = (Dezimal(0),) * 4
            execution_op = linked_ops[0]
            if execution_op and execution_op.get("executionDate"):
                execution_date = _parse_datetime(execution_op["executionDate"])

            if execution_op:
                price = Dezimal(execution_op.get("liquidationValue") or 0)

            for op in linked_ops:
                if not op:
                    continue

                current_shares = Dezimal(counted_shares)

                exec_shares = Dezimal(op.get("executedShares") or 0)
                liquidation_value = Dezimal(op.get("liquidationValue") or 0)
                if current_shares + exec_shares > 0:
                    price = (
                        (price * current_shares) + (liquidation_value * exec_shares)
                    ) / (current_shares + exec_shares)

                counted_shares += exec_shares

                if op.get("grossAmountOperationFundCurrency"):
                    ops_amount += Dezimal(op["grossAmountOperationFundCurrency"] or 0)
                if op.get("netAmountFundCurrency"):
                    ops_net_amount += Dezimal(op["netAmountFundCurrency"] or 0)
                if op.get("commissions"):
                    ops_fees += Dezimal(op["commissions"] or 0)

            if ops_amount > 0:
                amount = ops_amount
            if ops_net_amount > 0:
                net_amount = ops_net_amount
            if ops_fees > 0:
                fees = ops_fees
            if counted_shares > 0:
                shares = counted_shares

        if execution_date is None and shares == 0:
            self._log.info(f"Skipping cancelled fund order {ref}")
            return None

        return FundTx(
            id=uuid4(),
            ref=ref,
            name=order["fundName"].strip(),
            amount=round(amount, 2),
            net_amount=round(net_amount, 2),
            currency=order["currency"],
            type=operation_type,
            order_date=order_date,
            entity=MY_INVESTOR,
            isin=order["isin"],
            shares=round(shares, 4),
            price=round(price, 4),
            market=order["market"],
            fees=round(fees, 2),
            retentions=Dezimal(0),
            date=execution_date,
            product_type=ProductType.FUND,
            fund_type=FundType.MUTUAL_FUND,
            source=DataSource.REAL,
        )

    async def fetch_stock_txs(
        self,
        securities_account_id: str,
        registered_txs: set[str],
        min_date: date,
        options: Optional[FetchOptions] = None,
    ) -> list[StockTx]:
        stock_txs = []
        pointer_key = self._pointer_key(STOCK_ORDERS_POINTER, securities_account_id)
        min_date = self._pointer_date(options, pointer_key, min_date)
        today = date.today()
        min_date = min(min_date, today)

        to_date = today
        oldest_open_order_date = None
        while True:
            from_date = max(
                to_date - STOCKS_TX_FETCH_STEP + timedelta(days=1), min_date
            )
            raw_txs = await self._client.get_stock_orders(
                securities_account_id=securities_account_id,
                from_date=from_date,
                to_date=to_date,
                status=None,
            )
            current_oldest_open_order_date = self._oldest_open_order_date(raw_txs)
            if current_oldest_open_order_date and (
                oldest_open_order_date is None
                or current_oldest_open_order_date < oldest_open_order_date
            ):
                oldest_open_order_date = current_oldest_open_order_date

            for order in raw_txs:
                ref = order["id"]

                if ref in registered_txs:
                    continue

                if self._order_status(order) != EXECUTABLE_ORDER_STATUS:
                    continue

                raw_operation_type = order["operation"]
                if (
                    "COMPRA" in raw_operation_type
                    or raw_operation_type == "PURCHASE_VARIABLE_INCOME_CASH"
                ):
                    operation_type = TxType.BUY
                elif (
                    "VENTA" in raw_operation_type
                    or raw_operation_type == "SALE_VARIABLE_INCOME_CASH"
                ):
                    operation_type = TxType.SELL
                else:
                    self._log.warning(
                        f"Unknown operation type {raw_operation_type} for tx {ref}"
                    )
                    continue

                raw_order_details = await self._client.get_stock_order_details(ref)
                order_date = _parse_datetime(raw_order_details["orderDate"])

                if not raw_order_details.get("executedShares"):
                    continue

                amount = round(
                    Dezimal(raw_order_details.get("grossAmountOperationCurrency") or 0),
                    2,
                )
                net_amount = round(
                    Dezimal(raw_order_details.get("netAmountCurrency") or 0), 2
                )

                fees = Dezimal(0)
                if operation_type == TxType.BUY:
                    # Financial Tx Tax not included in "comisionCorretaje", "comisionMiembroMercado" and "costeCanon"
                    fees = net_amount - amount
                elif operation_type == TxType.SELL:
                    fees = Dezimal(
                        raw_order_details.get("tradeCommissions") or 0
                    ) + Dezimal(raw_order_details.get("otherCommissions") or 0)

                execution_date = _parse_datetime(raw_order_details["executionDate"])

                shares = Dezimal(raw_order_details.get("executedShares") or 0)
                price = Dezimal(raw_order_details.get("priceCurrency") or 0)

                stock_txs.append(
                    StockTx(
                        id=uuid4(),
                        ref=ref,
                        name=order["toolName"].strip(),
                        ticker=order["ticker"],
                        amount=amount,
                        net_amount=net_amount,
                        currency=order["currency"],
                        type=operation_type,
                        order_date=order_date,
                        entity=MY_INVESTOR,
                        isin=raw_order_details["instrumentIsin"],
                        shares=round(shares, 4),
                        price=round(price, 4),
                        market=order["marketId"],
                        fees=round(fees, 2),
                        retentions=Dezimal(0),
                        date=execution_date,
                        product_type=ProductType.STOCK_ETF,
                        source=DataSource.REAL,
                        linked_tx=None,
                    )
                )

            if from_date == min_date:
                break
            to_date = from_date - timedelta(days=1)

        self._update_pointer(options, pointer_key, oldest_open_order_date)
        return stock_txs

    async def _get_fund_investments(
        self, investments, security_account_id, portfolio_id=None
    ) -> list[FundDetail]:
        fund_list = []

        for fund_category in FUND_CATEGORIES:
            category_investment_data = investments.get(fund_category)
            if not category_investment_data:
                continue

            for fund in category_investment_data.get("investmentList", []):
                isin = fund.get("isin")
                fund_details = await self._client.get_fund_details(isin)
                name = fund.get("investmentName") or fund_details.get(
                    "name", "Unknown Fund"
                )
                raw_asset_type = fund_details.get("assetType")
                asset_type = _parse_asset_type(raw_asset_type)

                raw_issuer = fund_details.get("agent")
                issuer = resolve_issuer(raw_issuer, name)

                key_info_sheet = fund_details.get("urlKiid")
                added_values = await self._client.get_fund_added_values(
                    security_account_id, isin
                )
                standard_initial_investment = Dezimal(fund["initialInvestmentCurrency"])
                raw_av_initial_investment = added_values.get("investmentAddedValue")
                av_initial_investment = (
                    Dezimal(raw_av_initial_investment)
                    if raw_av_initial_investment
                    else None
                )
                if av_initial_investment:
                    standard_eur_initial_investment = Dezimal(fund["initialInvestment"])
                    exchange_rate = (
                        standard_initial_investment / standard_eur_initial_investment
                    )
                    av_initial_investment = av_initial_investment * exchange_rate

                initial_investment = round(
                    av_initial_investment or standard_initial_investment, 4
                )

                origin_currency_liquidation_value = Dezimal(
                    fund.get("originCurrencyLiquidationValue")
                )
                shares = Dezimal(fund.get("shares"))
                market_value = Dezimal(origin_currency_liquidation_value * shares)

                fund_list.append(
                    FundDetail(
                        id=uuid4(),
                        name=name,
                        isin=isin,
                        market=fund.get("marketCode"),
                        shares=shares,
                        initial_investment=initial_investment,
                        average_buy_price=round(
                            standard_initial_investment / shares,
                            8,
                        ),  # averageCost
                        market_value=round(market_value, 4),
                        type=FundType.MUTUAL_FUND,
                        asset_type=asset_type,
                        currency=fund.get("liquidationValueCurrency", "EUR"),
                        info_sheet_url=key_info_sheet,
                        issuer=issuer,
                        portfolio=FundPortfolio(id=portfolio_id)
                        if portfolio_id
                        else None,
                    )
                )

        return fund_list

    async def _get_stock_investments(self, broker_investments) -> list[StockDetail]:
        stock_list = []
        if broker_investments:
            for stock in broker_investments["investmentList"]:
                product_type = (
                    EquityType.STOCK
                    if stock.get("brokerProductType") == "RV"
                    else EquityType.ETF
                )
                origin_currency_liquidation_value = Dezimal(
                    stock.get("originCurrencyLiquidationValue")
                )
                shares = Dezimal(stock.get("shares"))
                market_value = Dezimal(origin_currency_liquidation_value * shares)
                isin = stock.get("isin")
                market_id = stock.get("marketCode")
                name = stock.get("investmentName")
                stock_id = stock.get("stockId")

                issuer, info_sheet_url = None, None
                if stock_id is not None and product_type == EquityType.ETF:
                    try:
                        etf_details = await self._client.get_stock_details(stock_id)
                        long_name = etf_details.get("name")
                        info_sheet_url = etf_details.get("urlKiid")
                        issuer = resolve_issuer(None, long_name, name)
                        name = long_name or name
                    except EntityAccessBlocked:
                        raise
                    except Exception as e:
                        self._log.exception(
                            f"Error getting ETF details for {isin} in market {market_id}: {e}"
                        )

                stock_list.append(
                    StockDetail(
                        id=uuid4(),
                        name=name,
                        ticker=stock.get("ticker", ""),
                        isin=isin,
                        market=market_id,
                        shares=shares,
                        initial_investment=round(
                            Dezimal(stock["initialInvestmentCurrency"]), 4
                        ),
                        average_buy_price=round(
                            Dezimal(stock["initialInvestmentCurrency"])
                            / Dezimal(stock["shares"]),
                            8,
                        ),
                        market_value=round(market_value, 4),
                        currency=stock["liquidationValueCurrency"],
                        type=product_type,
                        subtype=stock.get("activeTypeCode"),
                        issuer=issuer,
                        info_sheet_url=info_sheet_url,
                    )
                )

        return stock_list
