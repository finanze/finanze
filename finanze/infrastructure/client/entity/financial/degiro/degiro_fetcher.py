import logging
from datetime import date, datetime
from hashlib import sha1
from uuid import uuid4

from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.entity_login import EntityLoginParams, EntityLoginResult
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    EquityType,
    FundDetail,
    FundInvestments,
    FundType,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.money import round_money
from domain.native_entities import DEGIRO
from domain.transactions import (
    AccountTx,
    FundTx,
    StockTx,
    Transactions,
    TxType,
)

PRODUCT_TYPE_STOCK = "STOCK"
PRODUCT_TYPE_ETF = "ETF"
PRODUCT_TYPE_FUND = "FUND"

# Older than any trade Finanze had stored when a migration deleted them to be read again
FIRST_DAY = date(2021, 1, 1)


def _absolute(raw_tx: dict, *names: str) -> Dezimal:
    value = next((raw_tx[name] for name in names if raw_tx.get(name) is not None), 0)
    return abs(Dezimal(str(value)))


def _get_ref(tx_id: str | int) -> str:
    return sha1(f"degiro-{tx_id}".encode("UTF-8")).hexdigest()


class DegiroFetcher(FinancialEntityFetcher):
    def __init__(self) -> None:
        self._client = None
        self._log = logging.getLogger(__name__)

    def cancel_login(self) -> None:
        if self._client:
            self._client.cancel_login()

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        if self._client is None:
            # Its library takes long to load on mobile, so only those who use it wait
            from infrastructure.client.entity.financial.degiro.degiro_client import (
                DegiroClient,
            )

            self._client = DegiroClient()
        return await self._client.login(
            username=login_params.credentials["user"],
            password=login_params.credentials["password"],
            login_options=login_params.options,
            two_factor=login_params.two_factor,
            session=login_params.session,
        )

    async def global_position(self) -> GlobalPosition:
        # The cash is listed among the positions, without a numeric id
        positions = [
            position
            for position in await self._client.get_portfolio()
            if position.get("id", "").isdigit()
        ]
        cash_funds = await self._client.get_cash_funds()
        products = await self._client.get_products_info(
            [int(position["id"]) for position in positions]
        )

        accounts = self._map_cash_funds(cash_funds)

        stocks: list[StockDetail] = []
        funds: list[FundDetail] = []

        for position in positions:
            if position.get("size", 0) == 0:
                continue

            product_info = products.get(int(position["id"]), {})
            investment = self._map_investment(position, product_info)
            if isinstance(investment, StockDetail):
                stocks.append(investment)
            elif isinstance(investment, FundDetail):
                funds.append(investment)

        holdings: dict = {ProductType.ACCOUNT: Accounts(accounts)}
        if stocks:
            holdings[ProductType.STOCK_ETF] = StockInvestments(stocks)
        if funds:
            holdings[ProductType.FUND] = FundInvestments(funds)

        return GlobalPosition(id=uuid4(), entity=DEGIRO, products=holdings)

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        to_date = date.today()

        raw_txs = await self._client.get_transactions_history(FIRST_DAY, to_date)
        raw_cash_movements = await self._client.get_account_overview(FIRST_DAY, to_date)

        tx_product_ids = {tx["productId"] for tx in raw_txs if tx.get("productId")}
        products = await self._client.get_products_info(list(tx_product_ids))

        investment_txs: list[StockTx | FundTx] = []
        account_txs: list[AccountTx] = []

        for raw_tx in raw_txs:
            tx_id = raw_tx.get("id")
            if tx_id is None:
                continue

            ref = _get_ref(tx_id)
            if ref in registered_txs:
                continue

            product_info = products.get(raw_tx.get("productId"), {})

            mapped_tx = self._map_trade_tx(raw_tx, ref, product_info)
            if mapped_tx:
                investment_txs.append(mapped_tx)

        for movement in raw_cash_movements:
            movement_id = movement.get("id")
            if movement_id is None:
                continue

            ref = _get_ref(f"cash-{movement_id}")
            if ref in registered_txs:
                continue

            mapped_tx = self._map_cash_movement(movement, ref)
            if mapped_tx:
                account_txs.append(mapped_tx)

        return Transactions(investment=investment_txs, account=account_txs)

    @staticmethod
    def _map_cash_funds(cash_funds: list[dict]) -> list[Account]:
        accounts = []
        for fund in cash_funds:
            currency = fund.get("currencyCode")
            value = fund.get("value")
            if currency and value is not None:
                amount = Dezimal(str(value))
                if amount == Dezimal(0):
                    continue
                accounts.append(
                    Account(
                        id=uuid4(),
                        total=round(amount, 2),
                        currency=currency,
                        type=AccountType.BROKERAGE,
                    )
                )

        return accounts

    def _map_investment(
        self, position: dict, product_info: dict
    ) -> StockDetail | FundDetail | None:
        product_type = product_info.get("productType", "").upper()
        isin = product_info.get("isin", "")
        name = product_info.get("name", "Unknown")
        symbol = product_info.get("symbol", "")
        currency = product_info.get("currency", "EUR")

        size = Dezimal(str(position.get("size", 0)))
        price = Dezimal(str(position.get("price", 0)))
        value = Dezimal(str(position.get("value", 0)))
        break_even_price = position.get("breakEvenPrice")

        average_buy_price = (
            Dezimal(str(break_even_price)) if break_even_price is not None else None
        )
        initial_investment = (
            round(average_buy_price * size, 2)
            if average_buy_price is not None and size != 0
            else None
        )

        market_value = round(value, 2) if value else round(price * size, 2)

        if product_type in (PRODUCT_TYPE_STOCK, PRODUCT_TYPE_ETF):
            equity_type = (
                EquityType.ETF if product_type == PRODUCT_TYPE_ETF else EquityType.STOCK
            )
            return StockDetail(
                id=uuid4(),
                name=name,
                ticker=symbol,
                isin=isin,
                shares=size,
                market_value=market_value,
                currency=currency,
                type=equity_type,
                initial_investment=initial_investment,
                average_buy_price=average_buy_price,
                source=DataSource.REAL,
            )
        elif product_type == PRODUCT_TYPE_FUND:
            return FundDetail(
                id=uuid4(),
                name=name,
                isin=isin,
                market=None,
                shares=size,
                market_value=market_value,
                currency=currency,
                type=FundType.MUTUAL_FUND,
                initial_investment=initial_investment,
                average_buy_price=average_buy_price,
                source=DataSource.REAL,
            )
        else:
            # Treat unknown product types as stocks
            if isin:
                return StockDetail(
                    id=uuid4(),
                    name=name,
                    ticker=symbol,
                    isin=isin,
                    shares=size,
                    market_value=market_value,
                    currency=currency,
                    type=EquityType.STOCK,
                    initial_investment=initial_investment,
                    average_buy_price=average_buy_price,
                    source=DataSource.REAL,
                )
            self._log.warning(
                "Skipping unknown Degiro product type '%s' for product '%s'",
                product_type,
                name,
            )
            return None

    def _map_trade_tx(
        self, raw_tx: dict, ref: str, product_info: dict
    ) -> StockTx | FundTx | None:
        buysell = raw_tx.get("buysell", "")
        if buysell == "B":
            tx_type = TxType.BUY
        elif buysell == "S":
            tx_type = TxType.SELL
        else:
            return None

        tx_date_str = raw_tx.get("date")
        if not tx_date_str:
            return None

        if isinstance(tx_date_str, str):
            try:
                tx_date = datetime.fromisoformat(tx_date_str).replace(tzinfo=tzlocal())
            except ValueError:
                self._log.warning("Could not parse transaction date: %s", tx_date_str)
                return None
        elif isinstance(tx_date_str, datetime):
            tx_date = (
                tx_date_str.replace(tzinfo=tzlocal())
                if tx_date_str.tzinfo is None
                else tx_date_str
            )
        else:
            return None

        quantity = _absolute(raw_tx, "quantity")
        price = Dezimal(str(raw_tx.get("price", 0)))
        amount = _absolute(raw_tx, "total")

        isin = product_info.get("isin", "")
        name = product_info.get("name", "Unknown")
        symbol = product_info.get("symbol", "")
        currency = product_info.get("currency", "EUR")
        product_type = product_info.get("productType", "").upper()

        # Fees come in the currency of the account, the rest in that of the product
        base_amount = _absolute(raw_tx, "totalInBaseCurrency")
        rate = amount / base_amount if base_amount != 0 else Dezimal(1)
        base_fees = _absolute(raw_tx, "totalFeesInBaseCurrency", "feeInBaseCurrency")
        fees = round_money(base_fees * rate, currency)
        net_amount = amount + fees if tx_type == TxType.BUY else amount - fees

        if product_type == PRODUCT_TYPE_FUND:
            return FundTx(
                id=uuid4(),
                ref=ref,
                name=name,
                amount=amount,
                currency=currency,
                type=tx_type,
                date=tx_date,
                entity=DEGIRO,
                shares=quantity,
                price=price,
                fees=fees,
                net_amount=net_amount,
                isin=isin,
                retentions=Dezimal(0),
                fund_type=FundType.MUTUAL_FUND,
                product_type=ProductType.FUND,
                source=DataSource.REAL,
            )

        equity_type = (
            EquityType.ETF if product_type == PRODUCT_TYPE_ETF else EquityType.STOCK
        )
        return StockTx(
            id=uuid4(),
            ref=ref,
            name=name,
            amount=amount,
            currency=currency,
            type=tx_type,
            date=tx_date,
            entity=DEGIRO,
            shares=quantity,
            price=price,
            fees=fees,
            net_amount=net_amount,
            isin=isin,
            ticker=symbol,
            retentions=Dezimal(0),
            equity_type=equity_type,
            product_type=ProductType.STOCK_ETF,
            source=DataSource.REAL,
        )

    @staticmethod
    def _map_cash_movement(movement: dict, ref: str) -> AccountTx | None:
        movement_type = (movement.get("type") or "").upper()
        description = movement.get("description", "")

        if movement_type in ("CASH_TRANSACTION", "CASH_FUND_TRANSACTION"):
            return None

        if "INTEREST" in movement_type or "interest" in description.lower():
            tx_type = TxType.INTEREST
        elif "DIVIDEND" in movement_type or "dividend" in description.lower():
            tx_type = TxType.DIVIDEND
        elif "FEE" in movement_type or "fee" in description.lower():
            tx_type = TxType.FEE
        else:
            return None

        change = movement.get("change")
        if change is None:
            return None

        amount = round(Dezimal(str(change)), 2)
        currency = movement.get("currency", "EUR")

        tx_date_raw = movement.get("date")
        if not tx_date_raw:
            return None

        if isinstance(tx_date_raw, str):
            try:
                tx_date = datetime.fromisoformat(tx_date_raw).replace(tzinfo=tzlocal())
            except ValueError:
                return None
        elif isinstance(tx_date_raw, datetime):
            tx_date = (
                tx_date_raw.replace(tzinfo=tzlocal())
                if tx_date_raw.tzinfo is None
                else tx_date_raw
            )
        else:
            return None

        return AccountTx(
            id=uuid4(),
            ref=ref,
            name=description or movement_type,
            amount=abs(amount),
            currency=currency,
            type=tx_type,
            date=tx_date,
            entity=DEGIRO,
            fees=Dezimal(0),
            retentions=Dezimal(0),
            product_type=ProductType.ACCOUNT,
            source=DataSource.REAL,
        )
