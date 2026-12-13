from datetime import date

from domain.benchmark import BenchmarkSeries
from domain.dezimal import Dezimal

SERIES = BenchmarkSeries(
    days=(date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)),
    values=(Dezimal("100"), Dezimal("101"), Dezimal("102"), Dezimal("103")),
)


def _days(points):
    return [point.date for point in points]


def test_window_without_bounds_returns_everything():
    assert _days(SERIES.window(None, None)) == list(SERIES.days)


def test_window_keeps_last_close_before_weekend_start():
    points = SERIES.window(date(2026, 1, 3), date(2026, 1, 6))
    assert _days(points) == [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6)]


def test_window_on_trading_day_includes_previous_close():
    points = SERIES.window(date(2026, 1, 5), None)
    assert _days(points) == [
        date(2026, 1, 2),
        date(2026, 1, 5),
        date(2026, 1, 6),
        date(2026, 1, 7),
    ]


def test_window_before_series_start_starts_at_first_point():
    points = SERIES.window(date(2025, 1, 1), date(2026, 1, 2))
    assert _days(points) == [date(2026, 1, 2)]


def test_window_after_series_end_keeps_only_last_close():
    points = SERIES.window(date(2026, 2, 1), date(2026, 2, 10))
    assert _days(points) == [date(2026, 1, 7)]
    assert points[0].value == Dezimal("103")


def test_empty_series_window_is_empty():
    assert BenchmarkSeries(days=(), values=()).window(date(2026, 1, 1), None) == []
