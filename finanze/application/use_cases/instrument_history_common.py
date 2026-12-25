from datetime import date, timedelta
from typing import Optional

from application.ports.instrument_history_provider import InstrumentHistoryProvider
from application.ports.instrument_price_history_port import InstrumentPriceHistoryPort
from application.use_cases.known_price_history import KnownPriceHistory
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.global_position import ProductType
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentPricePoint

# Only blacklist a fetch's empty tail once providers have had time to publish it.
TAIL_SETTLE_DAYS = 7
# providers known to give old prices divided by every split since
SPLIT_ADJUSTED_SOURCES = {"yfinance"}


def has_weekday(from_date: date, to_date: date) -> bool:
    span = (to_date - from_date).days + 1
    if span > 7:
        return True
    day = from_date
    while day <= to_date:
        if day.weekday() < 5:
            return True
        day += timedelta(days=1)
    return False


def days_between(from_date: date, to_date: date) -> list[date]:
    days = []
    day = from_date
    while day <= to_date:
        days.append(day)
        day += timedelta(days=1)
    return days


class InstrumentHistoryLoader:
    """Daily prices and splits of stocks, ETFs and funds, fetched from the
    providers once and kept in the cache that every reader shares: the gains
    timeline and the prices suggested for a purchase date."""

    def __init__(
        self,
        provider: Optional[InstrumentHistoryProvider],
        storage: Optional[InstrumentPriceHistoryPort],
    ):
        self._provider = provider
        self._storage = storage

    async def knowing(
        self, instruments: set[tuple[ProductType, str]]
    ) -> "InstrumentHistoryLoader":
        """The same loader with all that is kept about these read already."""
        if self._storage is None or not instruments:
            return self
        known = await self._storage.get_known(
            # prices are kept by type and key, and splits only by key
            sorted(
                {self.price_key(*instrument) for instrument in instruments}
                | {key for kind, key in instruments if kind == ProductType.STOCK_ETF}
            )
        )
        return InstrumentHistoryLoader(
            self._provider, KnownPriceHistory(self._storage, known)
        )

    @staticmethod
    def price_key(product_type: ProductType, asset_key: str) -> str:
        return f"{product_type.value}:{asset_key}"

    @staticmethod
    def request_for(
        asset_key: str,
        instrument_type: InstrumentType,
        name: Optional[str] = None,
        currency: Optional[str] = None,
    ) -> InstrumentDataRequest:
        looks_like_isin = (
            len(asset_key) == 12
            and asset_key[:2].isalpha()
            and asset_key[:2].isupper()
            and asset_key[2:].isalnum()
        )
        if looks_like_isin:
            return InstrumentDataRequest(
                type=instrument_type, isin=asset_key, name=name, currency=currency
            )
        return InstrumentDataRequest(
            type=instrument_type, ticker=asset_key, name=name, currency=currency
        )

    async def history(
        self,
        key: str,
        request: InstrumentDataRequest,
        window_start: date,
        window_end: date,
        yesterday: date,
    ) -> list[InstrumentPricePoint]:
        """The prices of the window by day, from the cache and, for the days it
        lacks, from the providers, which are asked only once for each gap.
        Empty when nothing is known."""
        storage = self._storage
        if storage is None:
            stored = []
            covered = None
            no_result = False
        else:
            stored = await storage.get_history(key, window_start, window_end)
            covered = await storage.get_covered_range(key)
            no_result = await storage.is_no_result(key)
        if no_result and not stored:
            return []
        preferred_symbol = None
        preferred_source = None
        if storage is not None:
            resolved = await storage.get_resolved_symbol(key)
            if resolved:
                preferred_symbol, preferred_source = resolved

        gaps: list[tuple[date, date]] = []
        if covered is None:
            gaps.append((window_start, window_end))
        else:
            covered_start, covered_end = covered
            if covered_start > window_start:
                gaps.append((window_start, covered_start - timedelta(days=1)))
            if covered_end < window_end:
                gaps.append((covered_end + timedelta(days=1), window_end))

        merged = list(stored)
        provider_failed = False
        for gap_start, gap_end in gaps:
            if self._provider is None:
                break
            if gap_start > gap_end:
                continue
            if not has_weekday(gap_start, gap_end):
                continue
            if storage is not None:
                known_empty = await storage.get_empty_gap_days(key, gap_start, gap_end)
            else:
                known_empty = set()
            fetch_start = gap_start
            while fetch_start in known_empty and fetch_start <= gap_end:
                fetch_start += timedelta(days=1)
            fetch_end = gap_end
            while fetch_end in known_empty and fetch_end >= fetch_start:
                fetch_end -= timedelta(days=1)
            if fetch_start > fetch_end:
                continue
            if not has_weekday(fetch_start, fetch_end):
                if storage is not None:
                    await storage.mark_empty_gap_days(
                        key,
                        [
                            day
                            for day in days_between(fetch_start, fetch_end)
                            if day not in known_empty
                        ],
                    )
                continue
            try:
                fetched, symbol, source = await self._provider.get_history(
                    request,
                    fetch_start,
                    fetch_end + timedelta(days=1),
                    preferred_symbol,
                    preferred_source,
                )
            except InstrumentProviderUnavailable:
                # a throttled provider says nothing about the instrument
                provider_failed = True
                continue
            if not fetched:
                if storage is not None:
                    empty_days = [
                        day
                        for day in days_between(fetch_start, fetch_end)
                        if day not in known_empty
                    ]
                    await storage.mark_empty_gap_days(key, empty_days)
                continue
            for point in fetched:
                point.source = source
            if storage is not None:
                await storage.upsert(key, fetched, source=source or "unknown")
                if symbol:
                    await storage.save_resolved_symbol(
                        key, symbol, source=source or "unknown"
                    )
                    preferred_symbol = symbol
                    preferred_source = source
                last_point = max(point.date for point in fetched)
                settled_before = yesterday - timedelta(days=TAIL_SETTLE_DAYS)
                if last_point < fetch_end and fetch_end <= settled_before:
                    await storage.mark_empty_gap_days(
                        key,
                        [
                            day
                            for day in days_between(
                                last_point + timedelta(days=1), fetch_end
                            )
                            if day not in known_empty
                        ],
                    )
            merged.extend(fetched)
        if merged:
            return sorted(
                {point.date: point for point in merged}.values(),
                key=lambda point: point.date,
            )
        if (
            not stored
            and not provider_failed
            and self._provider is not None
            and storage is not None
        ):
            await storage.mark_no_result(key)
        return []

    async def splits(
        self,
        requests: dict[str, InstrumentDataRequest],
        windows_by_key: dict[str, tuple[date, date]],
        today: date,
    ) -> dict[str, dict[date, Dezimal]]:
        """The splits of each stock or ETF by day, asked to the provider at most
        once a week for the window and kept in the cache."""
        get_splits = getattr(self._provider, "get_splits", None)
        result: dict[str, dict[date, Dezimal]] = {}
        checked_until = today - timedelta(days=1)
        storage = self._storage
        for key, request in requests.items():
            if request.type == InstrumentType.MUTUAL_FUND:
                continue
            window_start, window_end = windows_by_key[key]
            price_key = self.price_key(ProductType.STOCK_ETF, key)
            if get_splits is None:
                if storage is not None:
                    cached = await storage.get_splits(key)
                    if cached:
                        result[key] = {split.date: split.ratio for split in cached}
                continue
            if storage is not None:
                # new splits are caught by the weekly expiry, not by requiring today
                if await storage.is_splits_checked(
                    key, window_start, min(window_end, checked_until)
                ):
                    cached = await storage.get_splits(key)
                    if cached:
                        result[key] = {split.date: split.ratio for split in cached}
                    continue
            preferred_symbol = None
            preferred_source = None
            if storage is not None:
                resolved = await storage.get_resolved_symbol(price_key)
                if resolved:
                    preferred_symbol, preferred_source = resolved
            splits = await get_splits(
                request, window_start, today, preferred_symbol, preferred_source
            )
            if splits is None:
                if storage is not None:
                    cached = await storage.get_splits(key)
                    if cached:
                        result[key] = {split.date: split.ratio for split in cached}
                continue
            if storage is not None:
                if splits:
                    await storage.save_splits(key, splits)
                    for split in splits:
                        await storage.forget_prices_before_split(price_key, split.date)
                await storage.mark_splits_checked(key, window_start, checked_until)
            if splits:
                result[key] = {split.date: split.ratio for split in splits}
        return result
