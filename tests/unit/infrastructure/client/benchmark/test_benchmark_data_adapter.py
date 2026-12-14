from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from dateutil.tz import tzlocal

from application.use_cases.get_benchmark_history import GetBenchmarkHistoryImpl
from domain.benchmark import (
    BenchmarkHistoryQuery,
    BenchmarkId,
    BenchmarkProxyKind,
)
from domain.commodity import CommodityType
from domain.dezimal import Dezimal
from domain.exception.exceptions import BenchmarkHistoryUnavailable
from infrastructure.client.benchmark.benchmark_data_adapter import (
    BenchmarkDataAdapter,
)
from infrastructure.client.dataset.static_dataset_loader import previous_weekday
from infrastructure.client.rates.metal.metal_history_dataset_client import (
    MetalHistoryDatasetClient,
)


def _today() -> date:
    return datetime.now(tzlocal()).date()


def _weekdays(end: date, count: int) -> list[date]:
    days = []
    day = end
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return list(reversed(days))


def _gold(last_day: date) -> dict:
    days = _weekdays(last_day, 6)
    return {
        "v": 1,
        "id": "XAU",
        "metal": "GOLD",
        "unit": "TROY_OUNCE",
        "updated_at": "2026-12-12T06:15:00Z",
        "proxy": {"ticker": "GC=F", "name": "COMEX gold futures (front month)"},
        "sources": {"EUR": "yahoo+ecb", "USD": "yahoo"},
        "dates": [day.isoformat() for day in days],
        "values": {
            "EUR": ["3400", "3410", "3420", "3430", "3440", "3450"],
            "USD": ["3700", "3710", "3720", "3730", "3740", "3750"],
        },
    }


def _metals(raw=None, error=None) -> MetalHistoryDatasetClient:
    client = MetalHistoryDatasetClient()
    response = MagicMock()
    response.ok = True
    response.status = 200
    response.json = AsyncMock(return_value=raw)
    session = MagicMock()
    session.get = (
        AsyncMock(side_effect=error) if error else AsyncMock(return_value=response)
    )
    client._loader._session = session
    return client


def _use_case(metals, benchmarks=None):
    benchmarks = benchmarks or AsyncMock()
    return GetBenchmarkHistoryImpl(BenchmarkDataAdapter(benchmarks, metals)), benchmarks


@pytest.mark.asyncio
async def test_gold_comes_from_the_metal_history():
    last = previous_weekday(_today())
    metals = _metals(_gold(last))
    use_case, benchmarks = _use_case(metals)

    history = await use_case.execute(
        BenchmarkHistoryQuery(benchmark=BenchmarkId.GOLD, currency="eur")
    )

    benchmarks.get_dataset.assert_not_awaited()
    url = metals._loader._session.get.call_args.args[0]
    assert url.endswith("/metals/v1/XAU.json")
    assert history.last_date == last
    assert history.points[-1].value == Dezimal("3450")
    assert history.source == "yahoo+ecb"
    assert history.stale is False
    assert history.updated_at.isoformat() == "2026-12-12T06:15:00+00:00"
    assert history.proxy.kind == BenchmarkProxyKind.FUTURES
    assert history.proxy.ticker == "GC=F"
    assert history.proxy.isin is None
    assert history.proxy.name == "COMEX gold futures (front month)"


@pytest.mark.asyncio
async def test_gold_keeps_the_window_logic():
    last = previous_weekday(_today())
    days = _weekdays(last, 6)
    use_case, _ = _use_case(_metals(_gold(last)))

    history = await use_case.execute(
        BenchmarkHistoryQuery(
            benchmark=BenchmarkId.GOLD,
            currency="USD",
            from_date=days[2],
            to_date=days[4],
        )
    )

    # the close before the window values a start on a non-trading day
    assert [point.date for point in history.points] == days[1:5]
    assert history.points[0].value == Dezimal("3710")


@pytest.mark.asyncio
async def test_old_gold_prices_are_stale():
    use_case, _ = _use_case(_metals(_gold(_today() - timedelta(days=20))))

    history = await use_case.execute(
        BenchmarkHistoryQuery(benchmark=BenchmarkId.GOLD, currency="EUR")
    )

    assert history.stale is True


@pytest.mark.asyncio
async def test_gold_without_metal_history_is_unavailable():
    use_case, _ = _use_case(_metals(error=httpx.ConnectError("offline")))

    with pytest.raises(BenchmarkHistoryUnavailable):
        await use_case.execute(
            BenchmarkHistoryQuery(benchmark=BenchmarkId.GOLD, currency="EUR")
        )


@pytest.mark.asyncio
async def test_other_benchmarks_still_come_from_their_datasets():
    metals = AsyncMock()
    benchmarks = AsyncMock()
    adapter = BenchmarkDataAdapter(benchmarks, metals)

    dataset = await adapter.get_dataset(BenchmarkId.SP500)

    assert dataset is benchmarks.get_dataset.return_value
    benchmarks.get_dataset.assert_awaited_once_with(BenchmarkId.SP500)
    metals.get_price_dataset.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_metal_dataset_without_its_date_is_not_a_benchmark():
    raw = _gold(previous_weekday(_today()))
    del raw["updated_at"]
    adapter = BenchmarkDataAdapter(AsyncMock(), _metals(raw))

    assert await adapter.get_dataset(BenchmarkId.GOLD) is None


@pytest.mark.asyncio
async def test_gold_asks_the_metal_provider_for_gold():
    metals = AsyncMock()
    metals.get_price_dataset.return_value = None
    adapter = BenchmarkDataAdapter(AsyncMock(), metals)

    assert await adapter.get_dataset(BenchmarkId.GOLD) is None
    metals.get_price_dataset.assert_awaited_once_with(CommodityType.GOLD)
