from datetime import date

from application.ports.instrument_price_history_port import (
    InstrumentPriceHistoryPort,
    KnownPrices,
)
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit


class KnownPriceHistory(InstrumentPriceHistoryPort):
    """A price history that answers with what was read of many instruments at once.
    Once something is written about one of them, the history itself is asked."""

    def __init__(
        self, history: InstrumentPriceHistoryPort, known: dict[str, KnownPrices]
    ):
        self._history = history
        self._known = known

    async def get_known(self, instrument_keys: list[str]) -> dict[str, KnownPrices]:
        return await self._history.get_known(instrument_keys)

    async def get_history(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> list[InstrumentPricePoint]:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.get_history(instrument_key, from_date, to_date)
        return [point for point in known.points if from_date <= point.date <= to_date]

    async def upsert(
        self, instrument_key: str, points: list[InstrumentPricePoint], source: str
    ) -> None:
        self._known.pop(instrument_key, None)
        await self._history.upsert(instrument_key, points, source=source)

    async def get_covered_range(self, instrument_key: str) -> tuple[date, date] | None:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.get_covered_range(instrument_key)
        if not known.points:
            return None
        return known.points[0].date, known.points[-1].date

    async def get_resolved_symbol(self, instrument_key: str) -> tuple[str, str] | None:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.get_resolved_symbol(instrument_key)
        return known.symbol

    async def save_resolved_symbol(
        self, instrument_key: str, symbol: str, source: str
    ) -> None:
        self._known.pop(instrument_key, None)
        await self._history.save_resolved_symbol(instrument_key, symbol, source=source)

    async def get_splits(self, instrument_key: str) -> list[InstrumentSplit]:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.get_splits(instrument_key)
        return known.splits

    async def save_splits(
        self, instrument_key: str, splits: list[InstrumentSplit]
    ) -> None:
        self._known.pop(instrument_key, None)
        await self._history.save_splits(instrument_key, splits)

    async def forget_prices_before_split(
        self, instrument_key: str, split_day: date
    ) -> None:
        self._known.pop(instrument_key, None)
        await self._history.forget_prices_before_split(instrument_key, split_day)

    async def is_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> bool:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.is_splits_checked(
                instrument_key, from_date, to_date
            )
        if known.splits_checked is None:
            return False
        checked_from, checked_to = known.splits_checked
        return (
            from_date is None
            or (checked_from is not None and checked_from <= from_date)
        ) and (to_date is None or (checked_to is not None and checked_to >= to_date))

    async def mark_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> None:
        self._known.pop(instrument_key, None)
        await self._history.mark_splits_checked(instrument_key, from_date, to_date)

    async def get_empty_gap_days(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> set[date]:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.get_empty_gap_days(
                instrument_key, from_date, to_date
            )
        return {day for day in known.empty_days if from_date <= day <= to_date}

    async def mark_empty_gap_days(self, instrument_key: str, days: list[date]) -> None:
        self._known.pop(instrument_key, None)
        await self._history.mark_empty_gap_days(instrument_key, days)

    async def is_no_result(self, instrument_key: str) -> bool:
        known = self._known.get(instrument_key)
        if known is None:
            return await self._history.is_no_result(instrument_key)
        return known.no_result

    async def mark_no_result(self, instrument_key: str) -> None:
        self._known.pop(instrument_key, None)
        await self._history.mark_no_result(instrument_key)
