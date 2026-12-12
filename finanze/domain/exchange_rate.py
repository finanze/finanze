from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

from domain.commodity import WeightUnit
from domain.dezimal import Dezimal

ExchangeRates = dict[str, dict[str, Dezimal]]


@dataclass
class CommodityExchangeRate:
    unit: WeightUnit
    currency: str
    price: Dezimal


METAL_PRICE_MAX_STALENESS_DAYS = 7
# the currencies the metal price history is published in
METAL_PRICE_CURRENCIES = frozenset({"EUR", "USD"})


@dataclass(frozen=True)
class HistoricMetalRates:
    """A sparse daily series of metal prices per troy ounce.

    ``days`` is ascending and each currency series in ``prices`` is aligned to
    it. ``price_at`` resolves a missing day to the closest previous known day,
    so gaps (if any) are handled on lookup rather than expanded in memory.
    """

    unit: WeightUnit
    days: tuple[date, ...]
    prices: dict[str, tuple[Dezimal, ...]] = field(default_factory=dict)

    @property
    def currencies(self) -> tuple[str, ...]:
        return tuple(self.prices.keys())

    def price_at(self, day: date, currency: str) -> Optional[Dezimal]:
        series = self.prices.get(currency)
        if not series:
            return None
        index = bisect_right(self.days, day) - 1
        if index < 0:
            index = 0
        return series[index]

    def price_on(self, day: date, currency: str) -> Optional[Dezimal]:
        """The price of ``day`` or of the last trading day before it, never one
        from before the history starts nor one older than a week."""
        series = self.prices.get(currency)
        if not series:
            return None
        index = bisect_right(self.days, day) - 1
        if index < 0 or (day - self.days[index]).days > METAL_PRICE_MAX_STALENESS_DAYS:
            return None
        return series[index]

    def quote_day(self, day: date) -> Optional[date]:
        """The trading day whose price ``price_on`` gives for ``day``."""
        index = bisect_right(self.days, day) - 1
        if index < 0 or (day - self.days[index]).days > METAL_PRICE_MAX_STALENESS_DAYS:
            return None
        return self.days[index]

    def first_priced_day(self, since: date) -> Optional[date]:
        """The first day on or after ``since`` that has a price."""
        index = bisect_left(self.days, since)
        return self.days[index] if index < len(self.days) else None


@dataclass(frozen=True)
class MetalPriceDataset:
    """A published metal price history with what it says about itself: when
    it was built, the listing it follows and where each currency comes from."""

    rates: HistoricMetalRates
    updated_at: Optional[datetime] = None
    proxy_ticker: Optional[str] = None
    proxy_name: Optional[str] = None
    sources: dict[str, str] = field(default_factory=dict)


FX_HISTORY_BASE = "EUR"
FX_HISTORY_MAX_STALENESS_DAYS = 7


@dataclass(frozen=True)
class HistoricExchangeRateSeries:
    """Daily reference rates of one currency, as units per 1 EUR.

    ``ended`` marks a series that is no longer published, so its last day is
    final rather than a sign of a pending update."""

    days: tuple[date, ...]
    units_per_eur: tuple[Dezimal, ...]
    ended: bool = False

    @property
    def last_day(self) -> Optional[date]:
        return self.days[-1] if self.days else None

    @property
    def settled_until(self) -> Optional[date]:
        """Last day whose lookup can no longer change: up to the day before the
        next publication day after ``last_day``, so a weekend following a
        Friday rate is already final. ``None`` when nothing is pending."""
        if self.ended or not self.days:
            return None
        next_publication = self.days[-1] + timedelta(days=1)
        while next_publication.weekday() >= 5:
            next_publication += timedelta(days=1)
        return next_publication - timedelta(days=1)

    def rate_at(self, day: date) -> Optional[Dezimal]:
        index = bisect_right(self.days, day) - 1
        if index < 0:
            return None
        if (day - self.days[index]).days > FX_HISTORY_MAX_STALENESS_DAYS:
            return None
        return self.units_per_eur[index]


@dataclass(frozen=True)
class HistoricExchangeRates:
    series: dict[str, HistoricExchangeRateSeries] = field(default_factory=dict)

    def units_per_eur(self, currency: str, day: date) -> Optional[Dezimal]:
        currency = currency.upper()
        if currency == FX_HISTORY_BASE:
            return Dezimal(1)
        series = self.series.get(currency)
        if series is None:
            return None
        return series.rate_at(day)

    def days_between(self, currencies: set[str], start: date, end: date) -> set[date]:
        days: set[date] = set()
        for currency in currencies:
            series = self.series.get(currency.upper())
            if series is None:
                continue
            first = bisect_left(series.days, start)
            last = bisect_right(series.days, end)
            days.update(series.days[first:last])
        return days

    def settled_until(self, currencies: set[str]) -> Optional[date]:
        settled = [
            series.settled_until
            for currency in currencies
            if (series := self.series.get(currency.upper())) is not None
            and series.settled_until is not None
        ]
        return min(settled) if settled else None

    def version(self) -> str:
        return ",".join(
            f"{currency}:{series.last_day.isoformat() if series.last_day else ''}"
            for currency, series in sorted(self.series.items())
        )


class CurrencyConverter:
    """Converts amounts with the reference rate of the given day when historic
    rates are available, falling back to today's rates otherwise. Fallbacks
    on dated conversions are recorded so callers can flag the result."""

    def __init__(
        self,
        current: ExchangeRates,
        historic: Optional[HistoricExchangeRates] = None,
    ):
        self._current = current
        self._historic = historic
        self.current_rate_fallbacks: set[str] = set()

    @property
    def current(self) -> ExchangeRates:
        return self._current

    @property
    def historic(self) -> Optional[HistoricExchangeRates]:
        return self._historic

    def convert(
        self,
        value: Dezimal,
        source_currency: Optional[str],
        target_currency: str,
        day: Optional[date] = None,
    ) -> Optional[Dezimal]:
        if not source_currency or source_currency.upper() == target_currency.upper():
            return value
        if day is not None and self._historic is not None:
            source_units = self._historic.units_per_eur(source_currency, day)
            target_units = self._historic.units_per_eur(target_currency, day)
            if source_units and target_units:
                return value / source_units * target_units
        rate = self._current_rate(source_currency, target_currency)
        if rate is None or rate == 0:
            return None
        if day is not None:
            self.current_rate_fallbacks.add(source_currency.upper())
        return value / rate

    def _current_rate(
        self, source_currency: str, target_currency: str
    ) -> Optional[Dezimal]:
        quotes = (
            self._current.get(target_currency)
            or self._current.get(target_currency.upper())
            or {}
        )
        rate = quotes.get(source_currency)
        if rate is None:
            rate = quotes.get(source_currency.upper())
        return rate
