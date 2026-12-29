import csv
import hashlib
import io
import logging
from datetime import datetime, date, timedelta
from typing import Optional
from uuid import uuid4

from dateutil.tz import tzlocal

from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from domain.dezimal import Dezimal
from domain.entity_login import EntityLoginParams, EntityLoginResult
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    EquityType,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.native_entities import IBKR
from domain.transactions import AccountTx, StockTx, Transactions, TxType
from infrastructure.client.entity.financial.ibkr.ibkr_client import IBKRClient
from infrastructure.client.entity.financial.ibkr.ibkr_dividends import parse_dividends
from infrastructure.client.entity.financial.ibkr.ibkr_instruments import (
    IBKRInstruments,
    equity_type_of,
)

INITIAL_FETCH_YEARS = 5
_STATEMENT_LENGTH = timedelta(days=364)


def _last_closed_day() -> date:
    """Statements do not cover the current day."""
    return date.today() - timedelta(days=1)


def _tx_ref(date_str: str, symbol: str, qty: str, price: str, currency: str) -> str:
    raw = f"ibkr-{date_str}-{symbol}-{qty}-{price}-{currency}"
    return hashlib.sha1(raw.encode()).hexdigest()


class IBKRFetcher(FinancialEntityFetcher):
    def __init__(self):
        self._client = IBKRClient()
        self._statements: dict[tuple[date, date], str] = {}
        self._log = logging.getLogger(__name__)

    async def login(self, login_params: EntityLoginParams) -> EntityLoginResult:
        self._statements.clear()
        return await self._client.complete_login(
            login_params.credentials, login_params.options, login_params.session
        )

    async def close(self) -> None:
        self._statements.clear()
        await self._client.close()

    async def _statement(self, from_date: date, to_date: date) -> str:
        """Kept until the end of the fetch: each one takes long to be ready, and
        the position and the transactions read the same one."""
        period = (from_date, to_date)
        if period not in self._statements:
            self._statements[period] = await self._client.download_activity_statement(
                from_date, to_date
            )
        return self._statements[period]

    async def _held_instruments(self) -> IBKRInstruments:
        """The positions do not tell their ISIN, only the statements do."""
        instruments = IBKRInstruments()
        to_date = _last_closed_day()
        try:
            instruments.read(
                await self._statement(to_date - _STATEMENT_LENGTH, to_date)
            )
        except Exception as e:
            self._log.warning(
                "Fetching IBKR positions without their ISINs: %s", type(e).__name__
            )
        return instruments

    async def global_position(self) -> GlobalPosition:
        account_id = self._client.account_id
        if not account_id:
            return GlobalPosition(id=uuid4(), entity=IBKR, products={})

        ledger = await self._client.get_ledger(account_id)
        positions = await self._client.get_positions(account_id)

        accounts = self._build_accounts(ledger)
        stocks = await self._build_stocks(positions)

        product_positions = {}
        if accounts:
            product_positions[ProductType.ACCOUNT] = Accounts(accounts)
        if stocks:
            product_positions[ProductType.STOCK_ETF] = StockInvestments(stocks)

        return GlobalPosition(id=uuid4(), entity=IBKR, products=product_positions)

    def _build_accounts(self, ledger: list[dict]) -> list[Account]:
        accounts = []
        for entry in ledger:
            key = entry.get("key", "")
            if not key.startswith("LedgerList") or key == "LedgerListBASE":
                continue

            currency = entry.get("secondKey")
            if not currency:
                continue

            cash_balance = Dezimal(entry.get("cashbalance", 0))
            accounts.append(
                Account(
                    id=uuid4(),
                    total=round(cash_balance, 2),
                    currency=currency,
                    name=f"IBKR {currency}",
                    type=AccountType.BROKERAGE,
                )
            )
        return accounts

    async def _build_stocks(self, positions: list[dict]) -> list[StockDetail]:
        if not any(p.get("secType") == "STK" for p in positions):
            return []

        conids = [p.get("conid") for p in positions if p.get("conid")]
        secdef_map: dict[int, dict] = {}
        if conids:
            secdefs = await self._client.get_secdef(conids)
            for sd in secdefs:
                secdef_map[sd.get("conid")] = sd
        instruments = await self._held_instruments()

        stocks = []
        for pos in positions:
            sec_type = pos.get("secType", "")
            if sec_type != "STK":
                continue

            conid = pos.get("conid")
            shares = Dezimal(pos.get("position", 0))
            if shares == 0:
                continue

            avg_price = Dezimal(pos.get("avgPrice", 0))
            market_value = Dezimal(pos.get("marketValue", 0))
            currency = pos.get("currency", "")
            description = pos.get("description", "")

            sd = secdef_map.get(conid, {})
            ticker = sd.get("ticker") or description
            name = sd.get("name") or sd.get("fullName") or description
            exchange = sd.get("listingExchange", "")

            instrument = instruments.by_conid(conid)
            equity_type = (
                instrument.type if instrument else equity_type_of(sd.get("type"))
            )

            initial_investment = shares * avg_price

            stocks.append(
                StockDetail(
                    id=uuid4(),
                    name=name,
                    ticker=ticker,
                    isin=(instrument and instrument.isin) or "",
                    shares=round(shares, 4),
                    initial_investment=round(initial_investment, 4),
                    average_buy_price=round(avg_price, 4),
                    market_value=round(abs(market_value), 4),
                    currency=currency,
                    type=equity_type,
                    market=exchange,
                )
            )
        return stocks

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        to_date = _last_closed_day()
        all_instruments = IBKRInstruments()
        all_investment_txs: list[StockTx] = []
        all_account_txs: list[AccountTx] = []
        dividends: list[StockTx] = []
        statements: list[str] = []

        # Statements API supports max 365 days per request; loop in yearly chunks
        for year_offset in range(INITIAL_FETCH_YEARS):
            chunk_to = to_date - timedelta(days=year_offset * 365)
            chunk_from = chunk_to - _STATEMENT_LENGTH

            csv_text = await self._statement(chunk_from, chunk_to)
            if not csv_text:
                break

            # a symbol can have been of another company in other years
            instruments = IBKRInstruments()
            instruments.read(csv_text)
            all_instruments.read(csv_text)
            chunk_trades = _parse_trades(csv_text, instruments, registered_txs)
            chunk_account = _parse_deposits_and_interest(csv_text, registered_txs)
            statements.append(csv_text)
            known_dividends = {tx.ref for tx in dividends}
            dividends = self._dividends(
                statements, chunk_from, all_instruments, registered_txs
            )
            has_new_dividends = any(tx.ref not in known_dividends for tx in dividends)
            if (
                not chunk_trades
                and not chunk_account
                and not has_new_dividends
                and year_offset > 0
            ):
                break
            all_investment_txs.extend(chunk_trades)
            all_account_txs.extend(chunk_account)

        return Transactions(
            investment=all_investment_txs + dividends, account=all_account_txs
        )

    def _dividends(
        self,
        statements: list[str],
        since: date,
        instruments: IBKRInstruments,
        registered_txs: set[str],
    ) -> list[StockTx]:
        try:
            return parse_dividends(statements, since, instruments, registered_txs)
        except Exception as e:
            self._log.warning(
                "Skipping IBKR dividends, could not read them: %s", type(e).__name__
            )
            return []


def _parse_trades(
    csv_text: str,
    instruments: IBKRInstruments,
    registered_txs: set[str],
) -> list[StockTx]:
    txs: list[StockTx] = []
    reader = csv.reader(io.StringIO(csv_text))
    header: Optional[list[str]] = None

    for row in reader:
        if len(row) < 3:
            continue
        section = row[0].strip()
        if section != "Trades":
            header = None
            continue

        row_type = row[1].strip()
        if row_type == "Header":
            header = [h.strip() for h in row[2:]]
            continue
        if row_type != "Data" or not header:
            continue

        fields = dict(zip(header, row[2:]))
        discriminator = fields.get("DataDiscriminator", "").strip()
        if discriminator != "Order":
            continue

        asset_category = fields.get("Asset Category", "").strip()
        if asset_category != "Stocks":
            continue

        tx = _map_trade(fields, instruments, registered_txs)
        if tx:
            txs.append(tx)

    return txs


def _map_trade(
    fields: dict,
    instruments: IBKRInstruments,
    registered_txs: set[str],
) -> Optional[StockTx]:
    symbol = fields.get("Symbol", "").strip()
    if not symbol:
        return None

    qty_str = fields.get("Quantity", "").strip().replace(",", "")
    try:
        qty = Dezimal(qty_str)
    except Exception:
        return None

    if qty > 0:
        tx_type = TxType.BUY
    elif qty < 0:
        tx_type = TxType.SELL
    else:
        return None

    currency = fields.get("Currency", "").strip()
    date_str = fields.get("Date/Time", "").strip()
    price_str = fields.get("T. Price", "").strip().replace(",", "")
    proceeds_str = fields.get("Proceeds", "").strip().replace(",", "")
    commission_str = fields.get("Comm/Fee", "").strip().replace(",", "")

    ref = _tx_ref(date_str, symbol, qty_str, price_str, currency)
    if ref in registered_txs:
        return None

    try:
        tx_date = datetime.strptime(date_str, "%Y-%m-%d, %H:%M:%S").replace(
            tzinfo=tzlocal()
        )
    except (ValueError, TypeError):
        return None

    shares = abs(qty)
    try:
        price = abs(Dezimal(price_str))
    except Exception:
        price = Dezimal(0)

    amount = price * shares

    try:
        fees = abs(Dezimal(commission_str))
    except Exception:
        fees = Dezimal(0)

    try:
        proceeds = abs(Dezimal(proceeds_str))
    except Exception:
        proceeds = amount

    net_amount = proceeds + fees if tx_type == TxType.BUY else proceeds

    instrument = instruments.by_symbol(symbol)

    return StockTx(
        id=uuid4(),
        ref=ref,
        name=symbol,
        ticker=symbol,
        amount=round(amount, 2),
        net_amount=round(net_amount, 2),
        currency=currency,
        type=tx_type,
        order_date=tx_date,
        entity=IBKR,
        isin=instrument.isin if instrument else None,
        shares=round(shares, 4),
        price=round(price, 4),
        market=None,
        fees=round(fees, 2),
        retentions=Dezimal(0),
        date=tx_date,
        product_type=ProductType.STOCK_ETF,
        source=DataSource.REAL,
        linked_tx=None,
        equity_type=instrument.type if instrument else EquityType.STOCK,
    )


_ACCOUNT_TX_SECTIONS = {
    "Deposits & Withdrawals": {
        "date_field": "Settle Date",
        "type_fn": lambda desc, amt: (
            TxType.TRANSFER_IN if amt > 0 else TxType.TRANSFER_OUT
        ),
    },
    "Interest": {
        "date_field": "Date",
        "type_fn": lambda desc, amt: TxType.INTEREST,
    },
}


def _parse_deposits_and_interest(
    csv_text: str, registered_txs: set[str]
) -> list[AccountTx]:
    txs: list[AccountTx] = []
    reader = csv.reader(io.StringIO(csv_text))
    header: Optional[list[str]] = None
    current_section: Optional[str] = None

    for row in reader:
        if len(row) < 3:
            continue

        section = row[0].strip()
        row_type = row[1].strip()

        if section in _ACCOUNT_TX_SECTIONS:
            if section != current_section:
                current_section = section
                header = None
            if row_type == "Header":
                header = [h.strip() for h in row[2:]]
                continue
            if row_type not in ("Data", "Total") or not header:
                continue
            if row_type == "Total":
                continue
        else:
            if current_section:
                current_section = None
                header = None
            continue

        fields = dict(zip(header, row[2:]))
        tx = _map_account_tx(fields, current_section, registered_txs)
        if tx:
            txs.append(tx)

    return txs


def _map_account_tx(
    fields: dict,
    section: str,
    registered_txs: set[str],
) -> Optional[AccountTx]:
    section_config = _ACCOUNT_TX_SECTIONS[section]

    currency = fields.get("Currency", "").strip()
    if not currency:
        return None

    date_str = fields.get(section_config["date_field"], "").strip()
    description = fields.get("Description", "").strip()
    amount_str = fields.get("Amount", "").strip().replace(",", "")

    try:
        amount = Dezimal(amount_str)
    except Exception:
        return None

    ref = _tx_ref(date_str, section, description, amount_str, currency)
    if ref in registered_txs:
        return None

    try:
        tx_date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=tzlocal())
    except (ValueError, TypeError):
        return None

    tx_type = section_config["type_fn"](description, amount)

    return AccountTx(
        id=uuid4(),
        ref=ref,
        name=description,
        amount=round(abs(amount), 2),
        currency=currency,
        type=tx_type,
        date=tx_date,
        entity=IBKR,
        fees=Dezimal(0),
        retentions=Dezimal(0),
        product_type=ProductType.ACCOUNT,
        source=DataSource.REAL,
    )
