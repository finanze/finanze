from collections.abc import Iterator
from datetime import date, timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta
from domain.earnings_expenses import FlowFrequency

PAYMENT_PERIODS = {
    FlowFrequency.DAILY: relativedelta(days=1),
    FlowFrequency.WEEKLY: relativedelta(weeks=1),
    FlowFrequency.BIWEEKLY: relativedelta(weeks=2),
    FlowFrequency.SEMIMONTHLY: relativedelta(days=15),
    FlowFrequency.MONTHLY: relativedelta(months=1),
    FlowFrequency.EVERY_TWO_MONTHS: relativedelta(months=2),
    FlowFrequency.QUARTERLY: relativedelta(months=3),
    FlowFrequency.EVERY_FOUR_MONTHS: relativedelta(months=4),
    FlowFrequency.SEMIANNUALLY: relativedelta(months=6),
    FlowFrequency.YEARLY: relativedelta(years=1),
}


def payment_dates(
    since: date,
    frequency: FlowFrequency,
    until: Optional[date],
    after: date,
    target: date,
) -> Iterator[date]:
    """Payments later than `after` and up to the target, both ends of the flow
    included."""
    period = PAYMENT_PERIODS[frequency]
    last = min(target, until) if until else target
    day = _first_after(since, period, after)
    while day <= last:
        yield day
        day = day + period


def _first_after(since: date, period: relativedelta, after: date) -> date:
    if since > after:
        return since
    if period.days:
        periods = (after - since).days // period.days + 1
        return since + timedelta(days=periods * period.days)
    day = since
    while day <= after:
        day = day + period
    return day
