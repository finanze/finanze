from datetime import date, timedelta

import pytest

from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.instrument import InstrumentType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from tests.unit.application.use_cases.instrument_history_fakes import (
    FakeHistoryProvider,
    MemoryPriceHistory,
)

D = Dezimal
YESTERDAY = date(2025, 6, 30)
KEY = InstrumentHistoryLoader.price_key(ProductType.STOCK_ETF, "IE00B4L5Y983")


def _series(start, days, currency="EUR"):
    return [
        InstrumentPricePoint(
            date=start + timedelta(days=offset),
            price=D(100 + offset),
            currency=currency,
        )
        for offset in range(days)
        if (start + timedelta(days=offset)).weekday() < 5
    ]


def _request():
    return InstrumentHistoryLoader.request_for(
        "IE00B4L5Y983", InstrumentType.ETF, "World", "EUR"
    )


class TestRequests:
    def test_isins_go_as_isin_and_anything_else_as_ticker(self):
        request_for = InstrumentHistoryLoader.request_for

        assert (
            request_for("IE00BYX5NX33", InstrumentType.MUTUAL_FUND).isin
            == "IE00BYX5NX33"
        )
        assert request_for("N5138", InstrumentType.MUTUAL_FUND).ticker == "N5138"
        assert request_for("My Fund", InstrumentType.MUTUAL_FUND).ticker == "My Fund"

    def test_keys_follow_the_gains_timeline(self):
        assert KEY == "STOCK_ETF:IE00B4L5Y983"


class TestHistory:
    @pytest.mark.asyncio
    async def test_fetches_once_and_then_reads_the_cache(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider(_series(date(2025, 1, 1), 181))
        loader = InstrumentHistoryLoader(provider, storage)

        first = await loader.history(
            KEY, _request(), date(2025, 3, 1), YESTERDAY, YESTERDAY
        )
        again = await loader.history(
            KEY, _request(), date(2025, 4, 1), date(2025, 4, 30), YESTERDAY
        )

        assert len(provider.calls) == 1
        assert first[0].date == date(2025, 3, 3)
        assert [point.source for point in first] == ["yfinance"] * len(first)
        assert again[0].date == date(2025, 4, 1)
        assert again[-1].date == date(2025, 4, 30)
        assert all(point.source == "yfinance" for point in again)
        assert storage.symbols[KEY] == ("SYM", "yfinance")

    @pytest.mark.asyncio
    async def test_asks_only_for_the_days_the_cache_lacks(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider(_series(date(2025, 1, 1), 181))
        loader = InstrumentHistoryLoader(provider, storage)
        await loader.history(KEY, _request(), date(2025, 3, 1), YESTERDAY, YESTERDAY)

        await loader.history(KEY, _request(), date(2025, 2, 1), YESTERDAY, YESTERDAY)

        assert len(provider.calls) == 2
        _, start, end = provider.calls[1]
        assert (start, end) == (date(2025, 2, 1), date(2025, 3, 3))

    @pytest.mark.asyncio
    async def test_an_instrument_no_provider_knows_is_not_asked_again(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider([])
        loader = InstrumentHistoryLoader(provider, storage)

        assert (
            await loader.history(
                KEY, _request(), date(2025, 3, 1), YESTERDAY, YESTERDAY
            )
            == []
        )
        assert (
            await loader.history(
                KEY, _request(), date(2025, 3, 1), YESTERDAY, YESTERDAY
            )
            == []
        )

        assert len(provider.calls) == 1
        assert KEY in storage.no_result

    @pytest.mark.asyncio
    async def test_without_a_provider_only_the_cache_answers(self):
        storage = MemoryPriceHistory()
        await storage.upsert(KEY, _series(date(2025, 3, 3), 5), "justetf")
        loader = InstrumentHistoryLoader(None, storage)

        points = await loader.history(
            KEY, _request(), date(2025, 3, 1), YESTERDAY, YESTERDAY
        )

        assert [point.date for point in points][0] == date(2025, 3, 3)
        assert KEY not in storage.no_result


class TestSplits:
    @pytest.mark.asyncio
    async def test_asks_the_provider_once_for_the_window(self):
        storage = MemoryPriceHistory()
        split = InstrumentSplit(date=date(2025, 5, 2), ratio=D(2))
        provider = FakeHistoryProvider(splits=[split])
        loader = InstrumentHistoryLoader(provider, storage)
        today = YESTERDAY + timedelta(days=1)
        requests = {"IE00B4L5Y983": _request()}
        windows = {"IE00B4L5Y983": (date(2025, 3, 1), YESTERDAY)}

        first = await loader.splits(requests, windows, today)
        second = await loader.splits(requests, windows, today)

        assert first == second == {"IE00B4L5Y983": {date(2025, 5, 2): D(2)}}
        assert len(provider.split_calls) == 1

    @pytest.mark.asyncio
    async def test_not_knowing_is_not_having_none(self):
        storage = MemoryPriceHistory()
        provider = FakeHistoryProvider(splits=None)
        loader = InstrumentHistoryLoader(provider, storage)
        requests = {"IE00B4L5Y983": _request()}
        windows = {"IE00B4L5Y983": (date(2025, 3, 1), YESTERDAY)}

        for _ in range(2):
            assert await loader.splits(requests, windows, YESTERDAY) == {}

        assert len(provider.split_calls) == 2
        assert storage.split_checked == {}

    @pytest.mark.asyncio
    async def test_one_just_found_has_the_prices_kept_before_it_asked_again(self):
        storage = MemoryPriceHistory()
        storage.today = date(2025, 4, 30)
        provider = FakeHistoryProvider(
            _series(date(2025, 3, 3), 120),
            splits=[InstrumentSplit(date=date(2025, 5, 2), ratio=D(2))],
        )
        loader = InstrumentHistoryLoader(provider, storage)
        first_day, april = date(2025, 3, 3), date(2025, 4, 29)
        await loader.history(KEY, _request(), first_day, april, april)
        storage.today = YESTERDAY + timedelta(days=1)
        await loader.history(KEY, _request(), first_day, YESTERDAY, YESTERDAY)
        provider.points = [
            InstrumentPricePoint(
                date=point.date, price=point.price / D(2), currency="EUR"
            )
            for point in provider.points
        ]

        await loader.splits(
            {"IE00B4L5Y983": _request()},
            {"IE00B4L5Y983": (first_day, YESTERDAY)},
            YESTERDAY + timedelta(days=1),
        )
        points = await loader.history(KEY, _request(), first_day, YESTERDAY, YESTERDAY)

        prices = {point.date: point.price for point in points}
        assert prices[first_day] == D(50)
        assert prices[april] == D("78.5")
        # the ones kept after it were right already
        assert prices[date(2025, 6, 2)] == D(191)
