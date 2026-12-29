import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Optional

from domain.global_position import EquityType
from domain.instrument_code import is_isin

_SECTION = "Financial Instrument Information"
_FUND_TYPES = {"ETF", "ETC", "ETN", "ETP"}


def equity_type_of(ibkr_type: Optional[str]) -> EquityType:
    return (
        EquityType.ETF
        if (ibkr_type or "").strip().upper() in _FUND_TYPES
        else EquityType.STOCK
    )


@dataclass(frozen=True)
class IBKRInstrument:
    # rights and the like only have an identifier of IBKR
    isin: Optional[str]
    type: EquityType


class IBKRInstruments:
    """The stocks and ETFs the activity statements tell about, which are the
    ones held or traded in their dates."""

    def __init__(self):
        self._by_symbol: dict[str, IBKRInstrument] = {}
        self._by_conid: dict[str, IBKRInstrument] = {}

    def read(self, statement: str):
        for fields in _rows(statement):
            security_id = fields.get("Security ID", "").upper()
            instrument = IBKRInstrument(
                isin=security_id if is_isin(security_id) else None,
                type=equity_type_of(fields.get("Type")),
            )
            conid = fields.get("Conid", "")
            if conid:
                self._by_conid.setdefault(conid, instrument)
            # the current symbol and the ones it had before
            for symbol in fields.get("Symbol", "").split(","):
                if symbol.strip():
                    self._by_symbol.setdefault(symbol.strip(), instrument)

    def by_conid(self, conid: Optional[int]) -> Optional[IBKRInstrument]:
        return self._by_conid.get(str(conid))

    def by_symbol(self, symbol: str) -> Optional[IBKRInstrument]:
        return self._by_symbol.get(symbol)


def _rows(statement: str) -> Iterator[dict[str, str]]:
    header: Optional[list[str]] = None
    for row in csv.reader(io.StringIO(statement)):
        if len(row) < 3 or row[0].strip() != _SECTION:
            header = None
            continue
        values = [value.strip() for value in row[2:]]
        if row[1].strip() == "Header":
            header = values
        elif row[1].strip() == "Data" and header:
            fields = dict(zip(header, values))
            if fields.get("Asset Category", "Stocks") == "Stocks":
                yield fields
