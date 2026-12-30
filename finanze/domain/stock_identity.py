"""What an entity did not know of a stock when it was saved, told by what it
says of the same one later."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Iterable, Optional

from domain.global_position import EquityType
from domain.instrument_code import is_isin

_LIKE_AN_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


@dataclass(frozen=True)
class StockIdentity:
    """How a stock was saved in the positions or transactions of an entity."""

    ticker: str
    isin: str
    type: Optional[EquityType]


@dataclass(frozen=True)
class StockCorrection:
    saved: StockIdentity
    right: StockIdentity


def stock_corrections(saved: Iterable[StockIdentity]) -> list[StockCorrection]:
    """The ones saved without their ISIN get the one their ticker has in the
    rest, if it is only one, and the ones saved as shares are an ETF when any of
    the rest says so, as shares are what they are taken for by default."""
    saved = sorted(set(saved), key=str)
    isins_by_ticker: dict[str, set[str]] = defaultdict(set)
    for stock in saved:
        if is_isin(stock.isin):
            isins_by_ticker[stock.ticker].add(stock.isin)

    right = []
    for stock in saved:
        isins = isins_by_ticker[stock.ticker]
        if stock.ticker and len(isins) == 1 and not _LIKE_AN_ISIN.fullmatch(stock.isin):
            stock = replace(stock, isin=next(iter(isins)))
        right.append(stock)

    etfs = {stock.isin for stock in right if stock.type == EquityType.ETF}
    right = [
        replace(stock, type=EquityType.ETF)
        if stock.isin in etfs and is_isin(stock.isin)
        else stock
        for stock in right
    ]
    return [
        StockCorrection(before, after)
        for before, after in zip(saved, right)
        if before != after
    ]
