from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Optional

from domain.benchmark import BenchmarkPoint
from domain.dezimal import Dezimal
from domain.gains_timeline import GainsMetrics, GainsTimelinePoint


class ComparisonEndReason(str, Enum):
    # the benchmark has no later closes yet
    BENCHMARK = "BENCHMARK"
    # the portfolio has not been updated since
    PORTFOLIO_DATA = "PORTFOLIO_DATA"


@dataclass(frozen=True)
class BenchmarkComparisonRow:
    date: date
    portfolio_return: Dezimal
    benchmark_return: Dezimal
    portfolio_value: Dezimal
    # what the portfolio would be worth with the same money moved in and out of
    # the benchmark on the same days
    simulated_value: Dezimal


@dataclass(frozen=True)
class BenchmarkComparison:
    rows: list[BenchmarkComparisonRow]
    end_reason: ComparisonEndReason


def _return_flows(metrics: GainsMetrics) -> Dezimal:
    if metrics.net_return_flows is not None:
        return metrics.net_return_flows
    return metrics.net_contributions


def compare_with_benchmark(
    points: list[GainsTimelinePoint],
    benchmark: list[BenchmarkPoint],
    observed_until: Optional[date] = None,
) -> Optional[BenchmarkComparison]:
    """Time-weighted return of the portfolio next to the one of a benchmark, both
    from the first day they share. Same rules as ``buildBenchmarkComparison`` in
    the frontend: it ends at the last close of the benchmark, or before if the
    portfolio only repeats its last known values from then on. None when there
    is nothing to compare."""
    closes = [close for close in benchmark if close.value > 0]
    if not closes:
        return None
    end = closes[-1].date
    end_reason = ComparisonEndReason.BENCHMARK
    if observed_until is not None and observed_until < end:
        end = observed_until
        end_reason = ComparisonEndReason.PORTFOLIO_DATA

    rows: list[BenchmarkComparisonRow] = []
    first_index = first_close = last_close = Dezimal(0)
    last_flows = simulated = Dezimal(0)
    close: Optional[Dezimal] = None
    upcoming = 0
    for point in points:
        metrics = point.metrics
        if point.date > end:
            break
        if metrics.index is None:
            continue
        while upcoming < len(closes) and closes[upcoming].date <= point.date:
            close = closes[upcoming].value
            upcoming += 1
        if close is None:
            continue
        flows = _return_flows(metrics)
        if not rows:
            if metrics.index <= 0:
                continue
            first_index, first_close = metrics.index, close
            simulated = max(metrics.value, Dezimal(0))
        else:
            simulated = max(
                simulated * close / last_close + flows - last_flows, Dezimal(0)
            )
        rows.append(
            BenchmarkComparisonRow(
                date=point.date,
                portfolio_return=metrics.index / first_index - 1,
                benchmark_return=close / first_close - 1,
                portfolio_value=metrics.value,
                simulated_value=simulated,
            )
        )
        last_close, last_flows = close, flows

    # a single observed day compares nothing, the rest only repeats its values
    if not rows or (end_reason == ComparisonEndReason.PORTFOLIO_DATA and len(rows) < 2):
        return None
    return BenchmarkComparison(rows=rows, end_reason=end_reason)
