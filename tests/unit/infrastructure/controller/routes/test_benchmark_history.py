from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from domain.benchmark import (
    BenchmarkHistory,
    BenchmarkHistoryQuery,
    BenchmarkId,
    BenchmarkPoint,
    BenchmarkProxy,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import BenchmarkHistoryUnavailable
from infrastructure.controller.config import quart
from infrastructure.controller.routes.benchmark_history import benchmark_history


def _history(**overrides) -> BenchmarkHistory:
    values = {
        "benchmark": BenchmarkId.SP500,
        "currency": "EUR",
        "updated_at": datetime(2026, 12, 4, 5, 30, 12, tzinfo=timezone.utc),
        "stale": False,
        "last_date": date(2026, 12, 3),
        "proxy": BenchmarkProxy(isin="IE00B5BMR087", name="iShares Core S&P 500"),
        "source": "justetf",
        "points": [
            BenchmarkPoint(date=date(2026, 12, 2), value=Dezimal("612.34")),
            BenchmarkPoint(date=date(2026, 12, 3), value=Dezimal("615")),
        ],
    }
    values.update(overrides)
    return BenchmarkHistory(**values)


@pytest.mark.asyncio
async def test_parses_query_and_serializes_history():
    use_case = AsyncMock()
    use_case.execute.return_value = _history()
    app = quart(Path("."))

    async with app.test_request_context(
        "/?currency=eur&from_date=2026-12-01&to_date=2026-12-03"
    ):
        response, status = await benchmark_history(use_case, "sp500")

    assert status == 200
    use_case.execute.assert_awaited_once_with(
        BenchmarkHistoryQuery(
            benchmark=BenchmarkId.SP500,
            currency="EUR",
            from_date=date(2026, 12, 1),
            to_date=date(2026, 12, 3),
        )
    )
    assert await response.get_json() == {
        "id": "SP500",
        "currency": "EUR",
        "source": "justetf",
        "updated_at": "2026-12-04T05:30:12+00:00",
        "stale": False,
        "last_date": "2026-12-03",
        "proxy": {
            "kind": "FUND",
            "name": "iShares Core S&P 500",
            "isin": "IE00B5BMR087",
            "ticker": None,
        },
        "points": [
            {"date": "2026-12-02", "value": 612.34},
            {"date": "2026-12-03", "value": 615.0},
        ],
    }


@pytest.mark.asyncio
async def test_serializes_missing_proxy_as_null():
    use_case = AsyncMock()
    use_case.execute.return_value = _history(proxy=None, source=None, stale=True)
    app = quart(Path("."))

    async with app.test_request_context("/?currency=USD"):
        response, status = await benchmark_history(use_case, "SP500")

    payload = await response.get_json()
    assert status == 200
    assert payload["proxy"] is None
    assert payload["stale"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "benchmark_id,query",
    [
        ("NASDAQ", "currency=EUR"),
        ("SP500", ""),
        ("SP500", "currency=GBP"),
        ("SP500", "currency=EUR&from_date=2026-13-01"),
        ("SP500", "currency=EUR&from_date=2026-12-03&to_date=2026-12-01"),
    ],
)
async def test_rejects_invalid_requests(benchmark_id, query):
    use_case = AsyncMock()
    app = quart(Path("."))

    async with app.test_request_context(f"/?{query}"):
        response, status = await benchmark_history(use_case, benchmark_id)

    assert status == 400
    assert (await response.get_json())["code"] == "INVALID_REQUEST"
    use_case.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_unavailable_benchmark_maps_to_503():
    use_case = AsyncMock()
    use_case.execute.side_effect = BenchmarkHistoryUnavailable("offline")
    app = quart(Path("."))

    @app.route("/benchmarks/<benchmark_id>/history")
    async def route(benchmark_id: str):
        return await benchmark_history(use_case, benchmark_id)

    response = await app.test_client().get("/benchmarks/SP500/history?currency=EUR")

    assert response.status_code == 503
    assert (await response.get_json())["code"] == "BENCHMARK_UNAVAILABLE"
