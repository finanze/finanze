import copy
import json
import logging
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from dateutil.tz import tzlocal

from domain.dezimal import Dezimal
from infrastructure.client.dataset.static_dataset_loader import previous_weekday
from infrastructure.client.rates.fx.historic_exchange_rate_client import (
    HistoricExchangeRateClient,
    is_fx_dataset_fresh,
    parse_fx_dataset,
)


def _raw(ccy: str, last_day=None) -> dict:
    last_day = last_day or previous_weekday(datetime.now(tzlocal()).date())
    days = [last_day - timedelta(days=offset) for offset in (2, 1, 0)]
    return {
        "v": 1,
        "base": "EUR",
        "ccy": ccy,
        "updated_at": "2026-12-04T15:20:00Z",
        "source": "ecb",
        "dates": [day.isoformat() for day in days],
        "values": ["1.0801", "1.0827", "1.0856"],
    }


def _response(raw, ok=True, status=200):
    response = MagicMock()
    response.ok = ok
    response.status = status
    response.json = AsyncMock(return_value=raw)
    response.text = AsyncMock(return_value="Not Found")
    return response


def _client(responses: dict, store=None) -> HistoricExchangeRateClient:
    client = HistoricExchangeRateClient(store=store)

    async def get(url, **_):
        ccy = url.rsplit("/", 1)[-1].removesuffix(".json")
        result = responses.get(ccy)
        if isinstance(result, Exception):
            raise result
        if result is None:
            return _response(None, ok=False, status=404)
        return _response(result)

    client._loader._session = MagicMock()
    client._loader._session.get = AsyncMock(side_effect=get)
    return client


class TestParse:
    def test_parses_series(self):
        series = parse_fx_dataset("USD", _raw("USD"))

        assert len(series.days) == 3
        assert series.units_per_eur[-1] == Dezimal("1.0856")

    @pytest.mark.parametrize(
        "mutation",
        [
            lambda raw: raw.update(v=2),
            lambda raw: raw.update(base="USD"),
            lambda raw: raw.update(ccy="GBP"),
            lambda raw: raw.update(values=["1"]),
            lambda raw: raw.update(values=["1", "0", "1"]),
            lambda raw: raw.update(dates=list(reversed(raw["dates"]))),
            lambda raw: raw.update(dates=[], values=[]),
            lambda raw: raw.update(dates="2025-01-01"),
        ],
    )
    def test_rejects_invalid_payloads(self, mutation):
        raw = copy.deepcopy(_raw("USD"))
        mutation(raw)

        assert parse_fx_dataset("USD", raw) is None

    def test_reads_ended_flag(self):
        raw = _raw("RUB")
        raw["ended"] = True

        assert parse_fx_dataset("RUB", raw).ended is True
        assert parse_fx_dataset("USD", _raw("USD")).ended is False

    def test_ended_series_is_always_fresh(self):
        raw = _raw("RUB", datetime(2022, 3, 1).date())

        assert is_fx_dataset_fresh(parse_fx_dataset("RUB", raw)) is False
        raw["ended"] = True
        assert is_fx_dataset_fresh(parse_fx_dataset("RUB", raw)) is True

    def test_rejects_unparseable_values(self):
        raw = _raw("USD")
        raw["values"][0] = "N/A"

        with pytest.raises(ValueError):
            parse_fx_dataset("USD", raw)


class TestGetHistoricRates:
    @pytest.mark.asyncio
    async def test_loads_only_valid_non_base_currencies(self):
        client = _client({"USD": _raw("USD"), "GBP": _raw("GBP")})

        rates = await client.get_historic_rates({"eur", "usd", "GBP", "BTC1", ""})

        assert set(rates.series) == {"USD", "GBP"}
        requested = sorted(
            call.args[0].rsplit("/", 1)[-1]
            for call in client._loader._session.get.await_args_list
        )
        assert requested == ["GBP.json", "USD.json"]

    @pytest.mark.asyncio
    async def test_only_euro_needs_no_request(self):
        client = _client({})

        rates = await client.get_historic_rates({"EUR"})

        assert rates.series == {}
        client._loader._session.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_currency_is_left_out(self):
        client = _client({"USD": _raw("USD")})

        rates = await client.get_historic_rates({"USD", "ARS"})

        assert set(rates.series) == {"USD"}

    @pytest.mark.asyncio
    async def test_nothing_loaded_returns_none(self):
        client = _client({"USD": httpx.ConnectError("offline")})

        assert await client.get_historic_rates({"USD"}) is None

    @pytest.mark.asyncio
    async def test_stored_copy_is_used_when_offline(self):
        old = _raw(
            "USD", previous_weekday(datetime.now(tzlocal()).date()) - timedelta(days=30)
        )
        store = MagicMock()
        store.load = AsyncMock(return_value=json.dumps(old))
        store.save = AsyncMock()
        client = _client({"USD": httpx.ReadTimeout("slow")}, store=store)

        rates = await client.get_historic_rates({"USD"})

        assert rates.series["USD"].days[-1].isoformat() == old["dates"][-1]
        store.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_stored_ended_series_is_not_downloaded_again(self):
        ended = _raw("RUB", datetime(2022, 3, 1).date())
        ended["ended"] = True
        store = MagicMock()
        store.load = AsyncMock(return_value=json.dumps(ended))
        client = _client({"RUB": ended}, store=store)

        rates = await client.get_historic_rates({"RUB"})
        await client.get_historic_rates({"RUB"})

        assert rates.series["RUB"].ended is True
        client._loader._session.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unpublished_currency_warns_and_waits_a_day(self, caplog):
        client = _client({"USD": _raw("USD")})

        with caplog.at_level(logging.WARNING):
            rates = await client.get_historic_rates({"USD", "XAF"})

        assert set(rates.series) == {"USD"}
        records = [r for r in caplog.records if "XAF" in r.getMessage()]
        assert [r.levelno for r in records] == [logging.WARNING]

        client._loader._last_attempt["XAF"] -= timedelta(hours=2)
        await client.get_historic_rates({"XAF"})
        assert client._loader._session.get.await_count == 2

        client._loader._last_attempt["XAF"] -= timedelta(hours=23)
        await client.get_historic_rates({"XAF"})
        assert client._loader._session.get.await_count == 3
