import csv
import hashlib
import io
import re
from collections.abc import Container, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
from uuid import uuid4

from dateutil.tz import tzlocal

from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.global_position import EquityType, ProductType
from domain.instrument_code import is_isin
from domain.native_entities import IBKR
from domain.transactions import StockTx, TxType
from infrastructure.client.entity.financial.ibkr.ibkr_instruments import IBKRInstruments

_DIVIDENDS = "Dividends"
_WITHHOLDING_TAX = "Withholding Tax"
_COLUMNS = {"Currency", "Date", "Description", "Amount"}

# "MO(US02209S1033) Cash Dividend USD 0.94 per Share - US Tax"
_SECURITY = re.compile(r"^(?P<symbol>.+?)\s*\((?P<id>\w+)\)")


@dataclass
class _Payment:
    symbol: str
    gross: Dezimal = Dezimal(0)
    withheld: Dezimal = Dezimal(0)
    readable: bool = True


def parse_dividends(
    statements: list[str],
    since: date,
    instruments: IBKRInstruments,
    registered_txs: Container[str],
) -> list[StockTx]:
    """Dividends of the activity statements since a day, with what was withheld.

    Reversals and tax refunds keep the date of the dividend they correct, even in
    the statement of a later year. So all the statements have to be read together,
    and the ones of a dividend paid before them say nothing without it. Dividends
    already registered are not corrected.
    """
    payments: dict[tuple[str, str, str], _Payment] = {}
    for statement in statements:
        for section, fields in _rows(statement):
            security = _SECURITY.match(fields["Description"])
            if not security or not fields["Date"]:
                # totals, and the tax on interest
                continue

            key = (fields["Date"], security["id"], fields["Currency"])
            payment = payments.setdefault(key, _Payment(security["symbol"]))
            try:
                amount = Dezimal(fields["Amount"].replace(",", ""))
            except ValueError:
                payment.readable = False
                continue
            if section == _DIVIDENDS:
                payment.gross += amount
            else:
                payment.withheld -= amount

    txs = []
    for (date_str, security_id, currency), payment in payments.items():
        ref = _dividend_ref(date_str, security_id, currency)
        tx_date = _parse_date(date_str)
        if (
            ref in registered_txs
            or not tx_date
            or tx_date.date() < since
            or not payment.readable
            or payment.gross <= 0
            or not 0 <= payment.withheld <= payment.gross
        ):
            continue

        instrument = instruments.by_symbol(payment.symbol)
        isin = security_id if is_isin(security_id) else instrument and instrument.isin
        txs.append(
            StockTx(
                id=uuid4(),
                ref=ref,
                name=payment.symbol,
                ticker=payment.symbol,
                amount=round(payment.gross, 2),
                net_amount=round(payment.gross - payment.withheld, 2),
                currency=currency,
                type=TxType.DIVIDEND,
                entity=IBKR,
                isin=isin,
                shares=None,
                price=Dezimal(0),
                market=None,
                fees=Dezimal(0),
                retentions=round(payment.withheld, 2),
                date=tx_date,
                product_type=ProductType.STOCK_ETF,
                source=DataSource.REAL,
                linked_tx=None,
                equity_type=instrument.type if instrument else EquityType.STOCK,
            )
        )
    return txs


def _rows(statement: str) -> Iterator[tuple[str, dict[str, str]]]:
    header: Optional[list[str]] = None
    current_section: Optional[str] = None

    for row in csv.reader(io.StringIO(statement)):
        if len(row) < 3:
            continue
        section = row[0].strip()
        if section != current_section:
            current_section = section
            header = None
        if section not in (_DIVIDENDS, _WITHHOLDING_TAX):
            continue

        row_type = row[1].strip()
        values = [value.strip() for value in row[2:]]
        if row_type == "Header":
            header = values
            if not _COLUMNS.issubset(header):
                raise ValueError(f"Unknown columns in {section}")
        elif row_type == "Data" and header:
            fields = dict.fromkeys(_COLUMNS, "")
            fields.update(zip(header, values))
            yield section, fields


def _dividend_ref(date_str: str, security_id: str, currency: str) -> str:
    raw = f"ibkr-dividend-{date_str}-{security_id}-{currency}"
    return hashlib.sha1(raw.encode()).hexdigest()


def _parse_date(date_str: str) -> Optional[datetime]:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=tzlocal())
    except ValueError:
        return None
