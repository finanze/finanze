from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from domain.dezimal import Dezimal
from domain.global_position import EquityType, ProductType

# A close older than this says nothing about the day asked for.
PRICE_MAX_STALENESS_DAYS = 5


@dataclass(frozen=True)
class InstrumentPriceRequest:
    """The price a stock, ETF, fund or coin closed at on a day, in ``currency``."""

    product_type: ProductType
    day: date
    currency: str
    isin: Optional[str] = None
    ticker: Optional[str] = None
    name: Optional[str] = None
    equity_type: Optional[EquityType] = None
    # what each provider knows a coin by
    external_ids: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class InstrumentPriceSuggestion:
    # the day asked for
    day: date
    # the close used: the day's own, or the last one before it
    quote_date: date
    # per share as held on ``day``, in the currency asked for
    price: Dezimal
    currency: str
    # the provider's close, before splits and conversion
    quote_price: Dezimal
    quote_currency: str
    source: str
    # a price of the day rather than its close
    approximate: bool = False
