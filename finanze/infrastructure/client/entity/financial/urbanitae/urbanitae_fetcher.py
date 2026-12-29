import html
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import uuid4

from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from dateutil.relativedelta import relativedelta
from domain.constants import CAPITAL_GAINS_BASE_TAX
from domain.dezimal import Dezimal
from domain.entity_login import EntityLoginParams, EntityLoginResult
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    GlobalPosition,
    HistoricalPosition,
    ProductType,
    RealEstateCFDetail,
    RealEstateCFInvestments,
)
from domain.native_entities import URBANITAE
from domain.transactions import (
    BaseInvestmentTx,
    RealEstateCFTx,
    Transactions,
    TxType,
)
from infrastructure.client.entity.financial.urbanitae.urbanitae_client import (
    UrbanitaeAPIClient,
)

FUNDED_PHASES = ["FUNDED", "POST_PREFUNDING", "FORMALIZED"]
RENT_SOLD_PHASES = ["ACQUIRED", "REFORM", "FOR_RENT", "RENTED", "FOR_SALE", "SOLD"]

INITIAL_PHASES = ["IN_STUDY", "POST_STUDY"]
ACTIVE_PHASES = (
    ["PREFUNDING", "POST_PREFUNDING", "FUNDING"] + FUNDED_PHASES + RENT_SOLD_PHASES
)
CANCELLED_PHASES = ["CLOSED", "CANCELED", "CANCELED_WITH_COMPENSATION"]

INVESTMENT_TXS = ["INVESTMENT", "PREFUNDING_INVESTMENT"]
REFUND_TXS = ["INVESTMENT_REFUND", "PREFUNDING_INVESTMENT_REFUND", "INVESTMENT_ERROR"]

# Rent projects carry the payment frequency in investmentPeriod ("Quarterly"),
# their term only appears in the opening line text ("Term: 60 months")
TERM_PATTERN = re.compile(
    r"(?:term|plazo)\W*(\d+)(?:\s*-\s*(\d+))?\s*(months?|meses|mes|years?|años|año)",
    re.IGNORECASE,
)


# Withholdings above this share of the interest mean the figures do not add up
MAX_WITHHOLDING_RATE = Dezimal("0.35")
AMOUNT_TOLERANCE = Dezimal("0.05")
SPAIN = "ESP"


@dataclass
class PayoutSplit:
    repaid: Dezimal
    gross_interest: Dezimal
    net_interest: Dezimal


def _repayment_ref(ref: str) -> str:
    return f"{ref}-REPAYMENT"


def _interest_ref(ref: str) -> str:
    return f"{ref}-INTEREST"


class UrbanitaeFetcher(FinancialEntityFetcher):
    uses_stored_investment_txs = True

    DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f%z"

    def __init__(self):
        self._client = UrbanitaeAPIClient()
        self._log = logging.getLogger(__name__)

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        credentials = login_params.credentials
        username, password = credentials["user"], credentials["password"]
        return await self._client.login(
            username, password, keychain=login_params.keychain
        )

    async def global_position(self) -> GlobalPosition:
        wallet = await self._client.get_wallet()
        balance = Dezimal(wallet["balance"])

        account = Account(
            id=uuid4(),
            total=round(balance, 2),
            currency="EUR",
            type=AccountType.VIRTUAL_WALLET,
        )

        investments_data = await self._client.get_investments()

        real_estate_cf_inv_details = []
        for inv in investments_data:
            if inv["projectPhase"] in ACTIVE_PHASES:
                mapped_inv = await self._map_investment(inv)
                if mapped_inv:
                    real_estate_cf_inv_details.append(mapped_inv)

        products = {
            ProductType.ACCOUNT: Accounts([account]),
            ProductType.REAL_ESTATE_CF: RealEstateCFInvestments(
                real_estate_cf_inv_details
            ),
        }

        return GlobalPosition(id=uuid4(), entity=URBANITAE, products=products)

    @staticmethod
    def _investment_months(investment_period, opening_line) -> Optional[int]:
        # investmentPeriod may be a single value or a range like "48-54"
        try:
            return max(int(p) for p in str(investment_period).split("-"))
        except ValueError:
            pass

        match = TERM_PATTERN.search(html.unescape(opening_line or ""))
        if not match:
            return None
        amount = int(match.group(2) or match.group(1))
        unit = match.group(3).lower()
        return amount * 12 if unit.startswith(("year", "añ")) else amount

    async def _map_investment(self, inv) -> RealEstateCFDetail | None:
        project_id = inv.get("projectId")
        project_details = await self._client.get_project_detail(project_id)
        details = project_details.get("details")
        fund_details = project_details.get("fund")
        if not details or not fund_details:
            self._log.warning("No details found for project %s", project_id)
            return None

        months = self._investment_months(
            details["investmentPeriod"], project_details.get("openingLine")
        )
        if months is None:
            self._log.warning(
                "No investment term found for project %s (investmentPeriod %r), skipping",
                project_id,
                details["investmentPeriod"],
            )
            return None

        interest_rate = Dezimal(
            fund_details.get("apreciationProfitability")
            or fund_details.get("totalNetProfitability")
        )

        fields = fund_details.get("fields", [])
        for field in fields:
            field_name = field.get("name", "").lower()
            field_unit = field.get("unit", "").upper()
            if "PERCENTAGE" in field_unit and (
                "anual" in field_name or "tipo de interés" in field_name
            ):
                field_percentage = Dezimal(field.get("amount") or 0)
                if field_percentage > 0:
                    interest_rate = (
                        field_percentage
                        if field_percentage < interest_rate
                        else interest_rate
                    )

        last_invest_date = datetime.strptime(
            inv["lastInvestDate"], self.DATETIME_FORMAT
        )

        project_type = inv["projectType"]  # SOLD, LENDING, RENT, RENT_AND_SOLD
        business_model = inv[
            "projectBusinessModel"
        ]  # HOUSING, COMMERCIAL_OFFICE, INDUSTRIAL_UNIT
        state = inv["projectPhase"]
        if state == "FORMALIZED":
            state = "IN_PROGRESS"

        elif state == "CLOSED":
            state = "COMPLETED"

        amount = round(Dezimal(inv["investedQuantity"]), 2)
        pending_amount = round(Dezimal(inv["investedQuantityActive"]), 2)

        return RealEstateCFDetail(
            id=uuid4(),
            name=inv["projectName"],
            amount=amount,
            pending_amount=pending_amount,
            currency="EUR",
            interest_rate=round(interest_rate / 100, 4),
            last_invest_date=last_invest_date,
            start=last_invest_date,
            maturity=(last_invest_date + relativedelta(months=months)).date(),
            extended_maturity=None,
            type=project_type,
            business_type=business_model,
            state=state,
        )

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        raw_txs = []
        page = 0
        while True:
            fetched_txs = await self._client.get_transactions(page=page, limit=1000)
            raw_txs += fetched_txs

            if len(fetched_txs) < 1000:
                break
            page += 1

        projects = self._projects_by_name(await self._client.get_investments(), raw_txs)
        stored = {tx.ref: tx for tx in options.stored_investment_txs}
        payout_splits = self._split_payouts(raw_txs, projects, stored)

        txs = []
        names = {}
        for tx in raw_txs:
            ref = tx["id"]

            tx_status = tx.get("status")
            if tx_status != "COMPLETED":
                self._log.debug(f"Skipping tx {ref} with status {tx_status}")
                continue

            tx_type_raw = tx.get("type")
            if tx_type_raw in INVESTMENT_TXS:
                tx_type = TxType.INVESTMENT
            elif tx_type_raw in REFUND_TXS:
                tx_type = (
                    TxType.REPAYMENT
                )  # Unclear if it contains the interest or just repayment
            elif tx_type_raw == "RENTS":
                tx_type = TxType.INTEREST
            elif tx_type_raw == "APPRECIATION":
                tx_type = TxType.INTEREST  # ??
            else:
                self._log.debug(f"Skipping tx {ref} with type {tx_type_raw}")
                continue

            currency = tx["externalProviderData"]["currency"]
            name = self._project_name(tx, projects)
            fee = round(Dezimal(tx["fee"]), 2)
            tx_date = datetime.strptime(tx["timestamp"], self.DATETIME_FORMAT)
            net_amount = round(Dezimal(tx["amount"]), 2)

            for stored_ref in (ref, _repayment_ref(ref), _interest_ref(ref)):
                names[stored_ref] = name

            if tx_type_raw == "RENTS":
                repayment_ref = _repayment_ref(ref)
                interest_ref = _interest_ref(ref)
                if repayment_ref in registered_txs or interest_ref in registered_txs:
                    continue

                split = payout_splits.get(ref)
                if split is None:
                    self._log.warning(
                        f"Could not split RENTS tx {ref} of investment '{name}', "
                        f"skipping it"
                    )
                    continue

                if split.repaid > 0:
                    txs.append(
                        RealEstateCFTx(
                            id=uuid4(),
                            ref=repayment_ref,
                            name=name,
                            amount=split.repaid,
                            currency=currency,
                            type=TxType.REPAYMENT,
                            date=tx_date,
                            entity=URBANITAE,
                            product_type=ProductType.REAL_ESTATE_CF,
                            fees=Dezimal(0),
                            retentions=Dezimal(0),
                            net_amount=split.repaid,
                            source=DataSource.REAL,
                        )
                    )

                if split.gross_interest > 0:
                    txs.append(
                        RealEstateCFTx(
                            id=uuid4(),
                            ref=interest_ref,
                            name=name,
                            amount=split.gross_interest,
                            currency=currency,
                            type=TxType.INTEREST,
                            date=tx_date,
                            entity=URBANITAE,
                            product_type=ProductType.REAL_ESTATE_CF,
                            fees=fee,
                            retentions=split.gross_interest - split.net_interest,
                            net_amount=split.net_interest,
                            source=DataSource.REAL,
                        )
                    )

                continue

            if ref in registered_txs:
                continue

            amount = net_amount
            is_estimated = tx_type == TxType.INTEREST and await self._is_spanish(
                self._find_project(tx, projects)
            )
            if is_estimated:
                amount = round(net_amount / (1 - CAPITAL_GAINS_BASE_TAX), 2)

            txs.append(
                RealEstateCFTx(
                    id=uuid4(),
                    ref=ref,
                    name=name,
                    amount=amount,
                    currency=currency,
                    type=tx_type,
                    date=tx_date,
                    entity=URBANITAE,
                    product_type=ProductType.REAL_ESTATE_CF,
                    fees=fee,
                    retentions=amount - net_amount,
                    retentions_estimated=is_estimated,
                    net_amount=net_amount,
                    source=DataSource.REAL,
                )
            )

        renamed = {
            tx.ref: names[tx.ref]
            for tx in stored.values()
            if tx.ref in names and tx.name != names[tx.ref]
        }
        return Transactions(investment=txs, renamed_investments=renamed)

    async def _is_spanish(self, project: Optional[dict]) -> bool:
        if not project:
            return True
        details = await self._client.get_project_detail(project["projectId"])
        return (details.get("fiscalCountry") or SPAIN) == SPAIN

    @staticmethod
    def _projects_by_name(investments: list[dict], raw_txs: list[dict]) -> dict:
        """Investments by every name their movements may carry. Only the investment
        movement has the project id, payouts just repeat the project name, which
        Urbanitae may change later."""
        by_id = {inv["projectId"]: inv for inv in investments}
        by_name = {inv["projectName"]: inv for inv in investments}
        for tx in raw_txs:
            inv = by_id.get(tx.get("projectId"))
            if not inv:
                continue
            data = tx["externalProviderData"]
            for alias in (data.get("argumentValue"), data.get("extraData")):
                if alias:
                    by_name.setdefault(alias, inv)
        return by_name

    @staticmethod
    def _find_project(tx: dict, projects: dict) -> Optional[dict]:
        data = tx["externalProviderData"]
        return projects.get(data.get("argumentValue")) or projects.get(
            data.get("extraData")
        )

    def _project_name(self, tx: dict, projects: dict) -> str:
        project = self._find_project(tx, projects)
        if project:
            return project["projectName"]
        return tx["externalProviderData"]["argumentValue"]

    def _split_payouts(
        self,
        raw_txs: list[dict],
        projects: dict,
        stored: dict[str, BaseInvestmentTx],
    ) -> dict[str, PayoutSplit]:
        """Splits the payouts into capital and interest. Urbanitae only gives the
        totals of each project, so what is already stored is discounted from them
        and the rest is shared out among the new payouts."""
        payouts_by_project: dict[str, list[dict]] = {}
        for tx in raw_txs:
            if tx.get("type") != "RENTS" or tx.get("status") != "COMPLETED":
                continue
            project = self._find_project(tx, projects)
            if project:
                payouts_by_project.setdefault(project["projectId"], []).append(tx)

        projects_by_id = {inv["projectId"]: inv for inv in projects.values()}
        splits = {}
        for project_id, payouts in payouts_by_project.items():
            payouts.sort(key=lambda tx: tx["timestamp"])
            splits |= self._split_project_payouts(
                projects_by_id[project_id], payouts, stored
            )
        return splits

    @staticmethod
    def _split_project_payouts(
        inv: dict, payouts: list[dict], stored: dict[str, BaseInvestmentTx]
    ) -> dict[str, PayoutSplit]:
        figures = [
            inv.get(field)
            for field in (
                "investedQuantity",
                "investedQuantityActive",
                "returnQuantity",
            )
        ]
        if any(figure is None for figure in figures):
            return {}
        invested, active, returned = (round(Dezimal(figure), 2) for figure in figures)

        # returnQuantity is gross, payouts arrive with the withholding deducted
        repaid = min(max(invested - active, Dezimal(0)), returned)
        interest = returned - repaid
        paid = sum((round(Dezimal(tx["amount"]), 2) for tx in payouts), Dezimal(0))
        withheld = returned - paid
        if (
            withheld < -AMOUNT_TOLERANCE
            or withheld > interest * MAX_WITHHOLDING_RATE + AMOUNT_TOLERANCE
        ):
            return {}

        pending = {}
        for tx in payouts:
            repayment = stored.get(_repayment_ref(tx["id"]))
            interest_tx = stored.get(_interest_ref(tx["id"]))
            if repayment:
                repaid -= repayment.amount
            if interest_tx:
                withheld -= interest_tx.retentions
            if not repayment and not interest_tx:
                pending[tx["id"]] = round(Dezimal(tx["amount"]), 2)

        amount_left = sum(pending.values(), Dezimal(0))
        repaid_left = min(max(repaid, Dezimal(0)), amount_left)
        withheld_left = max(withheld, Dezimal(0))

        splits = {}
        for ref, amount in pending.items():
            share = amount / amount_left if amount_left > 0 else Dezimal(0)
            tx_repaid = min(round(repaid_left * share, 2), amount)
            tx_withheld = round(withheld_left * share, 2)
            net_interest = amount - tx_repaid
            splits[ref] = PayoutSplit(
                repaid=tx_repaid,
                gross_interest=net_interest + tx_withheld,
                net_interest=net_interest,
            )
            amount_left -= amount
            repaid_left -= tx_repaid
            withheld_left -= tx_withheld
        return splits

    async def historical_position(self) -> HistoricalPosition:
        investments_data = await self._client.get_investments()

        real_estate_cf_inv_details = []
        for investment in investments_data:
            mapped_inv = await self._map_investment(investment)
            if mapped_inv:
                real_estate_cf_inv_details.append(mapped_inv)

        return HistoricalPosition(
            {
                ProductType.REAL_ESTATE_CF: RealEstateCFInvestments(
                    real_estate_cf_inv_details
                )
            }
        )
