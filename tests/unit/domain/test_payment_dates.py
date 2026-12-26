from datetime import date

import pytest

from domain.earnings_expenses import FlowFrequency
from domain.payment_dates import payment_dates

TODAY = date(2026, 1, 10)
IN_A_YEAR = date(2027, 1, 10)


def _dates(since, frequency=FlowFrequency.MONTHLY, until=None, target=IN_A_YEAR):
    return list(payment_dates(since, frequency, until, TODAY, target))


@pytest.mark.parametrize(
    "frequency, count",
    [
        (FlowFrequency.DAILY, 365),
        (FlowFrequency.WEEKLY, 52),
        (FlowFrequency.BIWEEKLY, 26),
        (FlowFrequency.SEMIMONTHLY, 24),
        (FlowFrequency.MONTHLY, 12),
        (FlowFrequency.EVERY_TWO_MONTHS, 6),
        (FlowFrequency.QUARTERLY, 4),
        (FlowFrequency.EVERY_FOUR_MONTHS, 3),
        (FlowFrequency.SEMIANNUALLY, 2),
        (FlowFrequency.YEARLY, 1),
    ],
)
def test_payments_of_a_year(frequency, count):
    assert len(_dates(TODAY, frequency)) == count


def test_today_is_already_paid_and_the_target_is_not():
    dates = _dates(date(2020, 3, 10))

    assert dates[0] == date(2026, 2, 10)
    assert dates[-1] == IN_A_YEAR


def test_keeps_the_day_it_started_on():
    assert _dates(date(2025, 12, 25), target=date(2026, 3, 1)) == [
        date(2026, 1, 25),
        date(2026, 2, 25),
    ]
    assert _dates(
        date(2025, 12, 30), FlowFrequency.WEEKLY, target=date(2026, 1, 25)
    ) == [date(2026, 1, 13), date(2026, 1, 20)]


def test_starts_in_the_future():
    assert _dates(date(2026, 11, 30)) == [date(2026, 11, 30), date(2026, 12, 30)]
    assert _dates(date(2027, 2, 1)) == []


def test_ends_before_the_target():
    assert _dates(TODAY, until=date(2026, 3, 10)) == [
        date(2026, 2, 10),
        date(2026, 3, 10),
    ]
    assert _dates(date(2020, 1, 1), until=date(2026, 1, 9)) == []
