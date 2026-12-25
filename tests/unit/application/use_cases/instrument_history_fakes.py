from collections import defaultdict
from datetime import date

from application.ports.instrument_price_history_port import (
    InstrumentPriceHistoryPort,
    KnownPrices,
)
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit


class MemoryPriceHistory(InstrumentPriceHistoryPort):
    """The price cache, kept in memory the way the SQL repository keeps it."""

    def __init__(self):
        self.points: dict[str, dict[date, InstrumentPricePoint]] = {}
        self.today = date.today()
        # the day each price was first kept
        self.kept: dict[tuple[str, date], date] = {}
        self.symbols: dict[str, tuple[str, str]] = {}
        self.splits: dict[str, list[InstrumentSplit]] = {}
        self.split_checked: dict[str, tuple[date, date]] = {}
        self.gaps: dict[str, set[date]] = defaultdict(set)
        self.no_result: set[str] = set()

    async def get_known(self, instrument_keys):
        return {
            key: KnownPrices(
                points=await self.get_history(key, date.min, date.max),
                symbol=await self.get_resolved_symbol(key),
                empty_days=await self.get_empty_gap_days(key, date.min, date.max),
                no_result=await self.is_no_result(key),
                splits=await self.get_splits(key),
                splits_checked=self.split_checked.get(key),
            )
            for key in instrument_keys
        }

    async def get_history(self, instrument_key, from_date, to_date):
        stored = self.points.get(instrument_key, {})
        return [stored[day] for day in sorted(stored) if from_date <= day <= to_date]

    async def upsert(self, instrument_key, points, source):
        stored = self.points.setdefault(instrument_key, {})
        for point in points:
            self.kept.setdefault((instrument_key, point.date), self.today)
            stored[point.date] = InstrumentPricePoint(
                date=point.date,
                price=point.price,
                currency=point.currency,
                source=source,
            )

    async def get_covered_range(self, instrument_key):
        stored = self.points.get(instrument_key)
        return (min(stored), max(stored)) if stored else None

    async def get_resolved_symbol(self, instrument_key):
        return self.symbols.get(instrument_key)

    async def save_resolved_symbol(self, instrument_key, symbol, source):
        self.symbols[instrument_key] = (symbol, source)

    async def get_splits(self, instrument_key):
        return list(self.splits.get(instrument_key, []))

    async def save_splits(self, instrument_key, splits):
        self.splits[instrument_key] = list(splits)

    async def forget_prices_before_split(self, instrument_key, split_day):
        stored = self.points.get(instrument_key, {})
        before = [day for day in stored if day < split_day]
        if any(self.kept[(instrument_key, day)] <= split_day for day in before):
            for day in before:
                del stored[day], self.kept[(instrument_key, day)]

    async def is_splits_checked(self, instrument_key, from_date=None, to_date=None):
        checked = self.split_checked.get(instrument_key)
        return (
            checked is not None
            and (from_date is None or checked[0] <= from_date)
            and (to_date is None or checked[1] >= to_date)
        )

    async def mark_splits_checked(self, instrument_key, from_date=None, to_date=None):
        self.split_checked[instrument_key] = (from_date, to_date)

    async def get_empty_gap_days(self, instrument_key, from_date, to_date):
        return {day for day in self.gaps[instrument_key] if from_date <= day <= to_date}

    async def mark_empty_gap_days(self, instrument_key, days):
        self.gaps[instrument_key].update(days)

    async def is_no_result(self, instrument_key):
        return instrument_key in self.no_result

    async def mark_no_result(self, instrument_key):
        self.no_result.add(instrument_key)


class FakeHistoryProvider:
    """A history provider with a fixed series; counts what it is asked."""

    def __init__(self, points=(), source="yfinance", symbol="SYM", splits=()):
        self.points = list(points)
        self.source = source
        self.symbol = symbol
        # None when it cannot say
        self.splits = None if splits is None else list(splits)
        self.calls: list[tuple] = []
        self.split_calls: list[tuple] = []

    async def get_history(
        self,
        request,
        from_date,
        to_date,
        preferred_symbol=None,
        preferred_source=None,
    ):
        self.calls.append((request, from_date, to_date))
        # like the providers, the end is exclusive and points carry no source
        points = [
            InstrumentPricePoint(
                date=point.date, price=point.price, currency=point.currency
            )
            for point in self.points
            if from_date <= point.date < to_date
        ]
        if not points:
            return [], None, None
        return points, self.symbol, self.source

    async def get_splits(
        self,
        request,
        from_date,
        to_date,
        preferred_symbol=None,
        preferred_source=None,
    ):
        self.split_calls.append((request, from_date, to_date))
        return None if self.splits is None else list(self.splits)
