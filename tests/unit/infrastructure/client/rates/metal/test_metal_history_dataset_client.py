import copy
import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from dateutil.tz import tzlocal

from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal
from infrastructure.client.dataset.static_dataset_loader import previous_weekday
from infrastructure.client.rates.metal.metal_history_dataset_client import (
    MetalHistoryDatasetClient,
    parse_metal_dataset,
)


def _today() -> date:
    return datetime.now(tzlocal()).date()


def _raw(last_day: date, key: str = "XAU") -> dict:
    days = [last_day - timedelta(days=offset) for offset in (7, 6, 1, 0)]
    return {
        "v": 1,
        "id": key,
        "metal": "GOLD",
        "unit": "TROY_OUNCE",
        "updated_at": "2026-12-12T06:15:00Z",
        "proxy": {"ticker": "GC=F", "name": "COMEX gold futures (front month)"},
        "sources": {"EUR": "yahoo+ecb", "USD": "yahoo"},
        "dates": [day.isoformat() for day in days],
        "values": {
            "EUR": ["2000", "2010", None, "2050.5"],
            "USD": ["2200", "2210", "2230", "2250"],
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


def _client(store=None, response=None, error=None) -> MetalHistoryDatasetClient:
    client = MetalHistoryDatasetClient(store=store)
    session = MagicMock()
    if error is not None:
        session.get = AsyncMock(side_effect=error)
    else:
        session.get = AsyncMock(return_value=response)
    client._loader._session = session
    return client


class TestParse:
    def test_keeps_the_days_priced_in_every_currency(self):
        rates = parse_metal_dataset("XAU", FRESH).rates

        last = previous_weekday(_today())
        assert rates.unit == WeightUnit.TROY_OUNCE
        assert rates.days == (
            last - timedelta(days=7),
            last - timedelta(days=6),
            last,
        )
        assert rates.prices["EUR"] == (
            Dezimal("2000"),
            Dezimal("2010"),
            Dezimal("2050.5"),
        )
        assert rates.prices["USD"][-1] == Dezimal("2250")

    @pytest.mark.parametrize(
        "change",
        [
            lambda raw: raw.update(v=2),
            lambda raw: raw.update(id="XAG"),
            lambda raw: raw.update(unit="GRAM"),
            lambda raw: raw.update(dates="x"),
            lambda raw: raw.update(values=[]),
            lambda raw: raw.update(values={}),
            lambda raw: raw["values"].update(EUR=["1"]),
            lambda raw: raw.update(dates=list(reversed(raw["dates"]))),
            lambda raw: raw["values"]["USD"].__setitem__(0, "0"),
            lambda raw: raw["values"].update(EUR=[None] * 4),
        ],
    )
    def test_rejects_invalid_documents(self, change):
        raw = copy.deepcopy(FRESH)
        change(raw)
        assert parse_metal_dataset("XAU", raw) is None

    def test_currency_names_keep_their_own_series_whatever_their_case(self):
        raw = copy.deepcopy(FRESH)
        raw["values"] = {"USD": raw["values"]["USD"], "eur": raw["values"]["EUR"]}

        rates = parse_metal_dataset("XAU", raw).rates

        assert rates.prices["EUR"][-1] == Dezimal("2050.5")
        assert rates.prices["USD"][-1] == Dezimal("2250")

    def test_a_currency_given_twice_is_rejected(self):
        raw = copy.deepcopy(FRESH)
        raw["values"]["eur"] = raw["values"]["EUR"]

        assert parse_metal_dataset("XAU", raw) is None

    def test_keeps_what_the_dataset_says_about_itself(self):
        dataset = parse_metal_dataset("XAU", FRESH)

        assert dataset.updated_at == datetime(2026, 12, 12, 6, 15, tzinfo=timezone.utc)
        assert dataset.proxy_ticker == "GC=F"
        assert dataset.proxy_name == "COMEX gold futures (front month)"
        assert dataset.sources == {"EUR": "yahoo+ecb", "USD": "yahoo"}

    def test_a_dataset_without_details_still_parses(self):
        raw = copy.deepcopy(FRESH)
        for key in ("updated_at", "proxy", "sources"):
            del raw[key]

        dataset = parse_metal_dataset("XAU", raw)

        assert dataset.updated_at is None
        assert dataset.proxy_name is None
        assert dataset.sources == {}

    def test_rejects_a_document_that_is_not_an_object(self):
        assert parse_metal_dataset("XAU", ["x"]) is None


class TestPriceLookups:
    def test_price_on_uses_the_last_trading_day_within_a_week(self):
        rates = parse_metal_dataset("XAU", _raw(date(2026, 12, 11))).rates

        assert rates.price_on(date(2026, 12, 4), "EUR") == Dezimal("2000")
        assert rates.price_on(date(2026, 12, 9), "EUR") == Dezimal("2010")
        assert rates.quote_day(date(2026, 12, 9)) == date(2026, 12, 5)
        assert rates.price_on(date(2026, 12, 12), "USD") == Dezimal("2250")

    def test_price_on_never_goes_before_the_history_or_past_a_week(self):
        rates = parse_metal_dataset("XAU", _raw(date(2026, 12, 11))).rates

        assert rates.price_on(date(2026, 12, 3), "EUR") is None
        assert rates.quote_day(date(2026, 12, 3)) is None
        assert rates.price_on(date(2026, 12, 19), "EUR") is None
        assert rates.price_on(date(2026, 12, 11), "GBP") is None
        assert rates.first_priced_day(date(2026, 11, 1)) == date(2026, 12, 4)
        assert rates.first_priced_day(date(2026, 12, 12)) is None


class TestLoading:
    @pytest.mark.asyncio
    async def test_downloads_parses_and_persists(self):
        store = MemoryStore()
        client = _client(store=store, response=_response(FRESH))

        rates = await client.get_price_history(CommodityType.GOLD)

        assert rates.prices["USD"][-1] == Dezimal("2250")
        url = client._loader._session.get.call_args.args[0]
        assert url.endswith("/metals/v1/XAU.json")
        assert json.loads(store.data["XAU"])["id"] == "XAU"

    @pytest.mark.asyncio
    async def test_the_history_and_the_dataset_share_one_download(self):
        client = _client(response=_response(FRESH))

        dataset = await client.get_price_dataset(CommodityType.GOLD)
        rates = await client.get_price_history(CommodityType.GOLD)

        assert rates is dataset.rates
        assert client._loader._session.get.await_count == 1

    @pytest.mark.asyncio
    async def test_each_metal_reads_its_own_file(self):
        client = _client(response=_response(_raw(previous_weekday(_today()), "XPD")))

        await client.get_price_history(CommodityType.PALLADIUM)

        url = client._loader._session.get.call_args.args[0]
        assert url.endswith("/XPD.json")

    @pytest.mark.asyncio
    async def test_fresh_dataset_is_served_from_memory(self):
        client = _client(response=_response(FRESH))

        await client.get_price_history(CommodityType.GOLD)
        await client.get_price_history(CommodityType.GOLD)

        assert client._loader._session.get.await_count == 1

    @pytest.mark.asyncio
    async def test_fresh_stored_dataset_skips_network(self):
        store = MemoryStore({"XAU": json.dumps(FRESH)})
        client = _client(store=store, response=_response(FRESH))

        assert await client.get_price_history(CommodityType.GOLD)
        client._loader._session.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_stale_stored_dataset_is_refreshed(self):
        store = MemoryStore({"XAU": json.dumps(OUTDATED)})
        client = _client(store=store, response=_response(FRESH))

        rates = await client.get_price_history(CommodityType.GOLD)

        assert rates.days[-1] == previous_weekday(_today())
        assert store.saved == ["XAU"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [httpx.ConnectError("offline"), TimeoutError()])
    async def test_offline_serves_the_stale_copy(self, error):
        store = MemoryStore({"XAU": json.dumps(OUTDATED)})
        client = _client(store=store, error=error)

        rates = await client.get_price_history(CommodityType.GOLD)

        assert rates.days[-1] == previous_weekday(_today()) - timedelta(days=10)
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_invalid_remote_dataset_keeps_the_stale_copy(self):
        store = MemoryStore({"XAU": json.dumps(OUTDATED)})
        broken = copy.deepcopy(FRESH)
        broken["unit"] = "GRAM"
        client = _client(store=store, response=_response(broken))

        rates = await client.get_price_history(CommodityType.GOLD)

        assert rates.days[-1] == previous_weekday(_today()) - timedelta(days=10)
        assert store.saved == []

    @pytest.mark.asyncio
    async def test_nothing_available_returns_none(self):
        client = _client(store=MemoryStore(), error=httpx.ConnectError("offline"))

        assert await client.get_price_history(CommodityType.SILVER) is None

    @pytest.mark.asyncio
    async def test_http_error_without_copy_returns_none(self):
        client = _client(response=_response(None, ok=False, status=503))

        assert await client.get_price_history(CommodityType.GOLD) is None

    @pytest.mark.asyncio
    async def test_rejects_unsupported_commodities(self):
        client = _client(response=_response(FRESH))

        with pytest.raises(ValueError):
            await client.get_price_history("RHODIUM")
