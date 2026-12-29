from datetime import date
from typing import Optional
from uuid import UUID

from domain.constants import CAPITAL_GAINS_BASE_TAX
from domain.dezimal import Dezimal
from domain.global_position import EntitiesPosition
from pydantic.dataclasses import dataclass


@dataclass
class ForecastRequest:
    target_date: date
    avg_annual_market_increase: Optional[Dezimal] = None
    avg_annual_crypto_increase: Optional[Dezimal] = None
    avg_annual_commodity_increase: Optional[Dezimal] = None
    include_real_estate_taxes: bool = True
    # as a fraction, taken from the interests of what matures until then
    interest_withholding_rate: Dezimal = CAPITAL_GAINS_BASE_TAX


@dataclass
class CashDelta:
    currency: str
    amount: Dezimal


@dataclass
class RealEstateEquityForecast:
    id: UUID
    equity_now: Optional[Dezimal]
    equity_at_target: Optional[Dezimal]
    principal_outstanding_now: Optional[Dezimal]
    principal_outstanding_at_target: Optional[Dezimal]
    currency: str


@dataclass
class ForecastResult:
    target_date: date
    positions: EntitiesPosition
    cash_delta: list[CashDelta]
    real_estate: list[RealEstateEquityForecast]
    crypto_appreciation: Dezimal
    commodity_appreciation: Dezimal
