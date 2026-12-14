from dataclasses import dataclass
from datetime import date
from typing import Optional

from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal


@dataclass(frozen=True)
class CommodityPriceRequest:
    """The price of a metal on a day, in ``currency``."""

    commodity: CommodityType
    day: date
    currency: str


@dataclass(frozen=True)
class CommodityPriceSuggestion:
    # the day asked for
    day: date
    # the trading day whose price is used: the day's own or the last before it
    quote_date: date
    # spot proxy per ``unit``, in the currency asked for
    price: Dezimal
    currency: str
    unit: WeightUnit


@dataclass(frozen=True)
class CommodityPriceAnswer:
    """The price of a day, when known. ``available`` is false when the price
    history itself could not be loaded, which may change soon, as opposed to
    a day it simply has no price for; ``history_from`` is the first day it
    has one."""

    suggestion: Optional[CommodityPriceSuggestion] = None
    available: bool = True
    history_from: Optional[date] = None
