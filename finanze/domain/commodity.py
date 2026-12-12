from datetime import date, timedelta
from enum import Enum
from typing import Optional
from uuid import UUID

from domain.dezimal import Dezimal
from pydantic.dataclasses import dataclass


COMMODITY_HISTORIC_CUTOFF = date(2026, 6, 12)


def latest_purchase_date(today: date) -> date:
    """The latest purchase date accepted: the day after the server's, since a
    user ahead of the server's timezone may already be on it."""
    return today + timedelta(days=1)


class CommodityType(str, Enum):
    GOLD = "GOLD"
    SILVER = "SILVER"
    PLATINUM = "PLATINUM"
    PALLADIUM = "PALLADIUM"


COMMODITY_SYMBOLS = {
    CommodityType.GOLD: "XAU",
    CommodityType.SILVER: "XAG",
    CommodityType.PLATINUM: "XPT",
    CommodityType.PALLADIUM: "XPD",
}


class WeightUnit(str, Enum):
    GRAM = "GRAM"
    TROY_OUNCE = "TROY_OUNCE"


WEIGHT_CONVERSIONS = {
    WeightUnit.GRAM: {WeightUnit.TROY_OUNCE: Dezimal("0.032150746568628")},
    WeightUnit.TROY_OUNCE: {WeightUnit.GRAM: Dezimal("31.1034768")},
}


def to_troy_ounces(amount: Dezimal, unit: WeightUnit) -> Dezimal:
    if unit == WeightUnit.TROY_OUNCE:
        return amount
    return amount / WEIGHT_CONVERSIONS[WeightUnit.TROY_OUNCE][unit]


@dataclass
class CommodityRegister:
    name: str
    type: CommodityType
    amount: Dezimal
    unit: WeightUnit
    market_value: Optional[Dezimal] = None
    initial_investment: Optional[Dezimal] = None
    average_buy_price: Optional[Dezimal] = None
    currency: Optional[str] = None
    purchase_date: Optional[date] = None
    # which stored piece this entry continues: its stored key, or the id of
    # the row it was edited from; none for a new piece
    piece_key: Optional[UUID] = None


@dataclass
class UpdateCommodityPosition:
    registers: list[CommodityRegister]
