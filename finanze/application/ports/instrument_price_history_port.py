import abc
from dataclasses import dataclass, field
from datetime import date

from domain.instrument_history import InstrumentPricePoint, InstrumentSplit


@dataclass
class KnownPrices:
    """All that is kept about an instrument."""

    points: list[InstrumentPricePoint] = field(default_factory=list)
    symbol: tuple[str, str] | None = None
    empty_days: set[date] = field(default_factory=set)
    no_result: bool = False
    splits: list[InstrumentSplit] = field(default_factory=list)
    splits_checked: tuple[date | None, date | None] | None = None


class InstrumentPriceHistoryPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_known(self, instrument_keys: list[str]) -> dict[str, KnownPrices]:
        """All that is kept about each of them, read at once: on mobile every
        query crosses the native bridge."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_history(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> list[InstrumentPricePoint]:
        raise NotImplementedError

    @abc.abstractmethod
    async def upsert(
        self,
        instrument_key: str,
        points: list[InstrumentPricePoint],
        source: str,
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_covered_range(self, instrument_key: str) -> tuple[date, date] | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_resolved_symbol(self, instrument_key: str) -> tuple[str, str] | None:
        raise NotImplementedError

    @abc.abstractmethod
    async def save_resolved_symbol(
        self, instrument_key: str, symbol: str, source: str
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_splits(self, instrument_key: str) -> list[InstrumentSplit]:
        raise NotImplementedError

    @abc.abstractmethod
    async def save_splits(
        self, instrument_key: str, splits: list[InstrumentSplit]
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def forget_prices_before_split(
        self, instrument_key: str, split_day: date
    ) -> None:
        """Drops the prices before a split if any was kept since before it took
        place, as providers have divided them by it since."""
        raise NotImplementedError

    @abc.abstractmethod
    async def is_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> bool:
        raise NotImplementedError

    @abc.abstractmethod
    async def mark_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_empty_gap_days(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> set[date]:
        raise NotImplementedError

    @abc.abstractmethod
    async def mark_empty_gap_days(self, instrument_key: str, days: list[date]) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def is_no_result(self, instrument_key: str) -> bool:
        raise NotImplementedError

    @abc.abstractmethod
    async def mark_no_result(self, instrument_key: str) -> None:
        raise NotImplementedError
