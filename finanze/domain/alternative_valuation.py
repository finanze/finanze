from datetime import date
from typing import Iterable, Optional

from domain.dezimal import Dezimal
from domain.global_position import (
    AlternativeDetail,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
)


def valuation_at(
    valuations: Iterable[AlternativeValuation], day: Optional[date] = None
) -> Optional[AlternativeValuation]:
    known = [v for v in valuations if day is None or v.date <= day]
    return max(known, key=lambda v: v.date, default=None)


def value_from(
    valuation: Optional[AlternativeValuation], pending_amount: Dezimal
) -> Dezimal:
    """What a stake is worth: its last valuation plus the capital put in and
    minus the capital recovered since. Cost when nobody valued it."""
    if valuation is None:
        return pending_amount
    return max(valuation.value + pending_amount - valuation.pending_amount, Dezimal(0))


def apply_valuations(
    detail: AlternativeDetail,
    valuations: Iterable[AlternativeValuation],
    day: Optional[date] = None,
) -> None:
    detail.valuations = sorted(valuations, key=lambda v: v.date)
    if detail.structure != AlternativeStructure.EQUITY:
        detail.valuations = []
    valuation = valuation_at(detail.valuations, day)
    detail.market_value = value_from(valuation, detail.pending_amount)
    detail.value_source = (
        AlternativeValueSource.VALUATION if valuation else AlternativeValueSource.COST
    )
    detail.value_date = valuation.date if valuation else None
