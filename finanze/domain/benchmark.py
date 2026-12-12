from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional

from domain.dezimal import Dezimal

BENCHMARK_CURRENCIES = frozenset({"EUR", "USD"})
BENCHMARK_STALE_DAYS = 6


class BenchmarkId(str, Enum):
    SP500 = "SP500"
    MSCI_WORLD = "MSCI_WORLD"
    GOLD = "GOLD"


class BenchmarkProxyKind(str, Enum):
    # an accumulating exchange-traded product, identified by its ISIN
    FUND = "FUND"
    # a futures listing, identified by its ticker
    FUTURES = "FUTURES"


@dataclass(frozen=True)
class BenchmarkProxy:
    name: str
    isin: Optional[str] = None
    ticker: Optional[str] = None
    kind: BenchmarkProxyKind = BenchmarkProxyKind.FUND


@dataclass(frozen=True)
class BenchmarkPoint:
    date: date
    value: Dezimal


@dataclass(frozen=True)
class BenchmarkSeries:
    """Ascending daily closes of a benchmark in one currency.

    Stored as aligned tuples instead of point objects: a full series holds
    thousands of days and is parsed on mobile (Pyodide) as well.
    """

    days: tuple[date, ...]
    values: tuple[Dezimal, ...]
    source: Optional[str] = None

    @property
    def last_day(self) -> Optional[date]:
        return self.days[-1] if self.days else None

    def window(
        self, from_date: Optional[date], to_date: Optional[date]
    ) -> list[BenchmarkPoint]:
        start = 0
        if from_date is not None:
            # Keep the last close before the window so a start on a non-trading
            # day can still be valued.
            start = max(bisect_left(self.days, from_date) - 1, 0)
        end = len(self.days)
        if to_date is not None:
            end = bisect_right(self.days, to_date)
        return [
            BenchmarkPoint(date=self.days[i], value=self.values[i])
            for i in range(start, end)
        ]


@dataclass(frozen=True)
class BenchmarkDataset:
    benchmark: BenchmarkId
    updated_at: datetime
    proxy: Optional[BenchmarkProxy] = None
    series: dict[str, BenchmarkSeries] = field(default_factory=dict)

    @property
    def last_day(self) -> Optional[date]:
        days = [s.last_day for s in self.series.values() if s.last_day is not None]
        return max(days) if days else None


@dataclass(frozen=True)
class BenchmarkHistoryQuery:
    benchmark: BenchmarkId
    currency: str
    from_date: Optional[date] = None
    to_date: Optional[date] = None


@dataclass(frozen=True)
class BenchmarkHistory:
    benchmark: BenchmarkId
    currency: str
    updated_at: datetime
    stale: bool
    last_date: date
    proxy: Optional[BenchmarkProxy] = None
    source: Optional[str] = None
    points: list[BenchmarkPoint] = field(default_factory=list)
