"""The cases of ``buildBenchmarkComparison`` in the frontend
(``test/utils/benchmarkComparison.test.ts``): both have to give the same."""

from datetime import date

import pytest

from domain.benchmark import BenchmarkPoint
from domain.benchmark_comparison import ComparisonEndReason, compare_with_benchmark
from domain.dezimal import Dezimal
from domain.gains_timeline import GainsMetrics, GainsTimelinePoint


def _point(day, index, value, net_contributions, return_flows=None):
    return GainsTimelinePoint(
        date=date.fromisoformat(day),
        metrics=GainsMetrics(
            value=Dezimal(value),
            net_contributions=Dezimal(net_contributions),
            index=Dezimal(index) if index is not None else None,
            net_return_flows=(
                Dezimal(return_flows) if return_flows is not None else None
            ),
        ),
    )


def _closes(**closes):
    return [
        BenchmarkPoint(
            date=date.fromisoformat(day[1:].replace("_", "-")), value=Dezimal(value)
        )
        for day, value in closes.items()
    ]


def _column(comparison, name):
    return [round(float(getattr(row, name)), 10) for row in comparison.rows]


def _days(comparison):
    return [row.date.isoformat() for row in comparison.rows]


def test_keeps_the_last_close_over_weekends_and_holidays():
    comparison = compare_with_benchmark(
        [
            _point("2026-01-02", 100, 1000, 1000),
            _point("2026-01-03", 101, 1010, 1000),
            _point("2026-01-04", 102, 1020, 1000),
            _point("2026-01-05", 104, 1040, 1000),
        ],
        _closes(_2025_12_31=40, _2026_01_02=50, _2026_01_05=55),
    )

    assert _days(comparison)[0] == "2026-01-02"
    assert _column(comparison, "benchmark_return") == [0, 0, 0, 0.1]
    assert _column(comparison, "simulated_value") == [1000, 1000, 1000, 1100]


def test_a_weekend_start_takes_the_close_before_it():
    comparison = compare_with_benchmark(
        [
            _point("2026-01-10", 100, 1000, 1000),
            _point("2026-01-12", 110, 1100, 1000),
        ],
        _closes(_2026_01_09=80, _2026_01_12=88),
    )

    assert _days(comparison) == ["2026-01-10", "2026-01-12"]
    assert _column(comparison, "benchmark_return") == [0, 0.1]
    assert _column(comparison, "portfolio_return") == [0, 0.1]


def test_starts_when_both_have_data():
    comparison = compare_with_benchmark(
        [
            _point("2026-01-05", 100, 1000, 1000),
            _point("2026-01-06", 105, 1050, 1000),
            _point("2026-01-07", 110, 1100, 1000),
            _point("2026-01-08", 99, 990, 1000),
        ],
        _closes(_2026_01_07=200, _2026_01_08=210),
    )

    assert _days(comparison) == ["2026-01-07", "2026-01-08"]
    assert comparison.rows[0].simulated_value == Dezimal(1100)
    assert _column(comparison, "portfolio_return") == [0, -0.1]
    assert _column(comparison, "benchmark_return") == [0, 0.05]


def test_money_moved_goes_in_and_out_of_the_benchmark():
    comparison = compare_with_benchmark(
        [
            _point("2026-01-05", 100, 1000, 1000),
            _point("2026-01-06", 110, 1100, 1000),
            _point("2026-01-07", 110, 1600, 1500),
            _point("2026-01-08", 110, 1200, 1100),
        ],
        _closes(_2026_01_05=50, _2026_01_06=55, _2026_01_07="60.5", _2026_01_08="60.5"),
    )

    assert _column(comparison, "simulated_value") == [1000, 1100, 1710, 1310]
    assert _column(comparison, "portfolio_return")[-1] == 0.1
    assert _column(comparison, "benchmark_return")[-1] == 0.21
    assert comparison.rows[-1].portfolio_value == Dezimal(1200)


def test_the_money_moved_is_the_one_the_return_counts():
    # a holding bought long ago for 10000 is first recorded at its 15000 value
    comparison = compare_with_benchmark(
        [
            _point("2026-01-05", 100, 1000, 1000, 1000),
            _point("2026-01-06", 100, 16000, 11000, 16000),
            _point("2026-01-07", 110, 17600, 11000, 16000),
        ],
        _closes(_2026_01_05=100, _2026_01_06=100, _2026_01_07=110),
    )

    assert _column(comparison, "simulated_value") == [1000, 16000, 17600]


def test_the_simulated_value_is_never_negative():
    comparison = compare_with_benchmark(
        [
            _point("2026-03-02", 100, 1000, 1000),
            _point("2026-03-03", 100, 0, 0),
            _point("2026-03-04", 100, 300, 300),
        ],
        _closes(_2026_03_02=100, _2026_03_03=50, _2026_03_04=60),
    )

    assert _column(comparison, "simulated_value") == [1000, 0, 300]


def test_skips_days_without_an_index():
    comparison = compare_with_benchmark(
        [
            _point("2026-01-05", None, 1000, 1000),
            _point("2026-01-06", 100, 1000, 1000),
            _point("2026-01-07", None, 1050, 1000),
            _point("2026-01-08", 110, 1100, 1000),
        ],
        _closes(_2026_01_05=10, _2026_01_08=11),
    )

    assert _days(comparison) == ["2026-01-06", "2026-01-08"]
    assert _column(comparison, "portfolio_return") == [0, 0.1]


def test_ends_at_the_last_close_of_the_benchmark():
    comparison = compare_with_benchmark(
        [
            _point("2026-12-02", 100, 1000, 1000),
            _point("2026-12-03", 101, 1010, 1000),
            _point("2026-12-04", 99, 990, 1000),
        ],
        _closes(_2026_12_02=50, _2026_12_03=51),
    )

    assert _days(comparison) == ["2026-12-02", "2026-12-03"]
    assert comparison.end_reason == ComparisonEndReason.BENCHMARK
    assert _column(comparison, "simulated_value") == [1000, 1020]


def test_ignores_closes_that_are_not_prices():
    comparison = compare_with_benchmark(
        [
            _point("2026-12-04", 100, 1000, 1000),
            _point("2026-12-05", 100, 1000, 1000),
            _point("2026-12-07", 102, 1020, 1000),
        ],
        _closes(_2026_12_04=50, _2026_12_07=52, _2026_12_08=0),
    )

    assert len(comparison.rows) == 3
    assert _column(comparison, "benchmark_return") == [0, 0, 0.04]


_OBSERVED = [
    _point("2026-11-30", 100, 1000, 1000),
    _point("2026-12-01", 102, 1020, 1000),
    _point("2026-12-02", 104, 1040, 1000),
    _point("2026-12-03", 104, 1040, 1000),
    _point("2026-12-04", 104, 1040, 1000),
]
_OBSERVED_CLOSES = _closes(
    _2026_11_30=10,
    _2026_12_01="10.1",
    _2026_12_02="10.2",
    _2026_12_03="10.5",
    _2026_12_04=11,
)


def test_ends_when_the_portfolio_was_last_updated():
    comparison = compare_with_benchmark(_OBSERVED, _OBSERVED_CLOSES, date(2026, 12, 2))

    assert comparison.end_reason == ComparisonEndReason.PORTFOLIO_DATA
    assert _days(comparison) == ["2026-11-30", "2026-12-01", "2026-12-02"]
    assert _column(comparison, "portfolio_return")[-1] == 0.04
    assert _column(comparison, "benchmark_return")[-1] == 0.02


def test_a_portfolio_updated_after_the_last_close_ends_with_the_benchmark():
    comparison = compare_with_benchmark(
        _OBSERVED, _OBSERVED_CLOSES[:4], date(2026, 12, 4)
    )

    assert comparison.end_reason == ComparisonEndReason.BENCHMARK
    assert _days(comparison)[-1] == "2026-12-03"


@pytest.mark.parametrize("start", [2, 3])
def test_values_only_repeated_are_not_compared(start):
    assert (
        compare_with_benchmark(_OBSERVED[start:], _OBSERVED_CLOSES, date(2026, 12, 2))
        is None
    )


@pytest.mark.parametrize(
    "points, closes",
    [
        ([], {"_2026_01_05": 10}),
        ([_point("2026-01-05", 100, 1000, 1000)], {}),
        ([_point("2026-01-05", None, 1000, 1000)], {"_2026_01_05": 10}),
        ([_point("2026-01-05", 100, 1000, 1000)], {"_2026_01_06": 10}),
        ([_point("2026-02-05", 100, 1000, 1000)], {"_2026_01_05": 10}),
    ],
)
def test_nothing_to_compare(points, closes):
    assert compare_with_benchmark(points, _closes(**closes)) is None
