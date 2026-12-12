from dataclasses import dataclass
from datetime import date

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
