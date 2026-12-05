import asyncio
import copy
import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from dateutil.tz import tzlocal

from domain.benchmark import BenchmarkId
from domain.dezimal import Dezimal
from infrastructure.client.benchmark.benchmark_dataset_client import (
    BenchmarkDatasetClient,
    parse_benchmark_dataset,
)
from infrastructure.client.dataset.static_dataset_loader import previous_weekday


def _today() -> date:
    return datetime.now(tzlocal()).date()


def _raw(last_day: date, benchmark: str = "SP500") -> dict:
    days = [last_day - timedelta(days=offset) for offset in (3, 2, 1, 0)]
    return {
        "v": 1,
        "id": benchmark,
        "updated_at": "2026-12-04T05:30:12Z",
        "proxy": {"isin": "IE00B5BMR087", "name": "iShares Core S&P 500 UCITS ETF"},
        "sources": {"EUR": "justetf", "USD": "yahoo"},
        "dates": [day.isoformat() for day in days],
        "values": {
            "EUR": ["100.5", "101", None, "102.25"],
            "USD": ["110", "111", "112", "113"],
        },
    }


FRESH = _raw(previous_weekday(_today()))
OUTDATED = _raw(previous_weekday(_today()) - timedelta(days=10))


class MemoryStore:
    def __init__(self, initial: dict | None = None):
        self.data = dict(initial or {})
        self.saved: list[str] = []

    async def load(self, key):
        return self.data.get(key)

    async def save(self, key, raw_text):
        self.saved.append(key)
        self.data[key] = raw_text


def _response(raw, ok=True, status=200):
    response = MagicMock()
    response.ok = ok
    response.status = status
    response.json = AsyncMock(return_value=raw)
    response.text = AsyncMock(return_value="boom")
    return response


def _client(store=None, response=None, error=None) -> BenchmarkDatasetClient:
    client = BenchmarkDatasetClient(store=store)
    session = MagicMock()
    if error is not None:
        session.get = AsyncMock(side_effect=error)
    else:
        session.get = AsyncMock(return_value=response)
    client._loader._session = session
    return client


def _get_mock(client: BenchmarkDatasetClient) -> AsyncMock:
    return client._loader._session.get


class TestParse:
    def test_parses_series_per_currency_skipping_nulls(self):
        dataset = parse_benchmark_dataset("SP500", FRESH)

        assert dataset.benchmark == BenchmarkId.SP500
        assert dataset.updated_at == datetime(
            2026, 12, 4, 5, 30, 12, tzinfo=timezone.utc
        )
        assert dataset.proxy.isin == "IE00B5BMR087"
        eur = dataset.series["EUR"]
        assert len(eur.days) == 3
        assert eur.values == (Dezimal("100.5"), Dezimal("101"), Dezimal("102.25"))
        assert eur.source == "justetf"
        assert dataset.series["USD"].source == "yahoo"
        assert dataset.last_day == previous_weekday(_today())

    def test_rejects_other_version(self):
        raw = copy.deepcopy(FRESH)
        raw["v"] = 2
        assert parse_benchmark_dataset("SP500", raw) is None

    def test_rejects_id_mismatch(self):
        assert parse_benchmark_dataset("GOLD", FRESH) is None

    def test_rejects_unknown_id(self):
        with pytest.raises(ValueError):
            parse_benchmark_dataset("NASDAQ", _raw(_today(), "NASDAQ"))

    def test_rejects_misaligned_values(self):
        raw = copy.deepcopy(FRESH)
        raw["values"]["EUR"] = ["1", "2"]
        assert parse_benchmark_dataset("SP500", raw) is None

    def test_rejects_unsorted_dates(self):
        raw = copy.deepcopy(FRESH)
        raw["dates"] = list(reversed(raw["dates"]))
        assert parse_benchmark_dataset("SP500", raw) is None

    def test_rejects_non_positive_values(self):
        raw = copy.deepcopy(FRESH)
        raw["values"]["USD"][1] = "0"
        assert parse_benchmark_dataset("SP500", raw) is None

    def test_rejects_dataset_without_values(self):
        raw = copy.deepcopy(FRESH)
        raw["values"] = {"EUR": [None, None, None, None]}
        assert parse_benchmark_dataset("SP500", raw) is None

    def test_missing_proxy_is_allowed(self):
        raw = copy.deepcopy(FRESH)
        del raw["proxy"]
        assert parse_benchmark_dataset("SP500", raw).proxy is None


class TestPreviousWeekday:
    @pytest.mark.parametrize(
        "today,expected",
        [
            (date(2026, 12, 8), date(2026, 12, 7)),  # Tuesday -> Monday
            (date(2026, 12, 7), date(2026, 12, 4)),  # Monday -> Friday
            (date(2026, 12, 6), date(2026, 12, 4)),  # Sunday -> Friday
            (date(2026, 12, 5), date(2026, 12, 4)),  # Saturday -> Friday
        ],
    )
    def test_previous_weekday(self, today, expected):
        assert previous_weekday(today) == expected


class TestLoading:
    @pytest.mark.asyncio
    async def test_downloads_parses_and_persists(self):
        store = MemoryStore()
        client = _client(store=store, response=_response(FRESH))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset.series["USD"].values[-1] == Dezimal("113")
        url = _get_mock(client).call_args.args[0]
        assert url.endswith("/SP500.json")
        assert json.loads(store.data["SP500"])["id"] == "SP500"

    @pytest.mark.asyncio
    async def test_fresh_dataset_is_served_from_memory(self):
        client = _client(response=_response(FRESH))

        await client.get_dataset(BenchmarkId.SP500)
        await client.get_dataset(BenchmarkId.SP500)

        assert _get_mock(client).await_count == 1

    @pytest.mark.asyncio
    async def test_fresh_stored_dataset_skips_network(self):
        store = MemoryStore({"SP500": json.dumps(FRESH)})
        client = _client(store=store, response=_response(FRESH))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset is not None
        _get_mock(client).assert_not_awaited()

    @pytest.mark.asyncio
    async def test_outdated_stored_dataset_is_refreshed(self):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        client = _client(store=store, response=_response(FRESH))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset.last_day == previous_weekday(_today())
        assert store.saved == ["SP500"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error",
        [
            httpx.ConnectError("offline"),
            httpx.ReadTimeout("slow"),
            httpx.NetworkError("CapacitorHttp error"),
            TimeoutError(),
        ],
    )
    async def test_network_failure_serves_stored_copy(self, error):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        client = _client(store=store, error=error)

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset.last_day == parse_benchmark_dataset("SP500", OUTDATED).last_day
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_http_error_serves_stored_copy(self):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        client = _client(store=store, response=_response(None, ok=False, status=503))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset is not None
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_invalid_json_body_serves_stored_copy(self):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        response = _response(None)
        response.json = AsyncMock(side_effect=json.JSONDecodeError("bad", "", 0))
        client = _client(store=store, response=response)

        assert await client.get_dataset(BenchmarkId.SP500) is not None
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_invalid_remote_dataset_does_not_replace_stored_copy(self):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        broken = copy.deepcopy(FRESH)
        broken["values"]["EUR"] = ["1"]
        client = _client(store=store, response=_response(broken))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset.last_day == parse_benchmark_dataset("SP500", OUTDATED).last_day
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_corrupt_stored_copy_is_ignored(self):
        store = MemoryStore({"SP500": "{not json"})
        client = _client(store=store, response=_response(FRESH))

        dataset = await client.get_dataset(BenchmarkId.SP500)

        assert dataset is not None
        _get_mock(client).assert_awaited_once()

    @pytest.mark.asyncio
    async def test_nothing_available_returns_none(self):
        client = _client(store=MemoryStore(), error=httpx.ConnectError("offline"))

        assert await client.get_dataset(BenchmarkId.GOLD) is None

    @pytest.mark.asyncio
    async def test_refresh_attempts_are_throttled(self):
        store = MemoryStore({"SP500": json.dumps(OUTDATED)})
        client = _client(store=store, error=httpx.ConnectError("offline"))

        await client.get_dataset(BenchmarkId.SP500)
        await client.get_dataset(BenchmarkId.SP500)

        assert _get_mock(client).await_count == 1

    @pytest.mark.asyncio
    async def test_retry_after_cooldown(self):
        client = _client(store=MemoryStore(), error=httpx.ConnectError("offline"))

        assert await client.get_dataset(BenchmarkId.SP500) is None
        client._loader._last_attempt["SP500"] -= timedelta(hours=2)
        client._loader._session.get = AsyncMock(return_value=_response(FRESH))

        assert await client.get_dataset(BenchmarkId.SP500) is not None

    @pytest.mark.asyncio
    async def test_store_failures_do_not_break_loading(self):
        store = MagicMock()
        store.load = AsyncMock(side_effect=OSError("disk"))
        store.save = AsyncMock(side_effect=OSError("disk"))
        client = _client(store=store, response=_response(FRESH))

        assert await client.get_dataset(BenchmarkId.SP500) is not None

    @pytest.mark.asyncio
    async def test_concurrent_cold_loads_read_the_store_once(self):
        store = MemoryStore({"SP500": json.dumps(FRESH)})
        reads = 0
        load = store.load

        async def counted_load(key):
            nonlocal reads
            reads += 1
            await asyncio.sleep(0)
            return await load(key)

        store.load = counted_load
        client = _client(store=store, response=_response(FRESH))

        first, second = await asyncio.gather(
            client.get_dataset(BenchmarkId.SP500),
            client.get_dataset(BenchmarkId.SP500),
        )

        assert first is second
        assert reads == 1
        _get_mock(client).assert_not_awaited()
