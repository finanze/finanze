"""The Yahoo client of the mobile app, which asks through the bridge of the app."""

import importlib.util
import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_exposure import Region, Sector
from infrastructure.client.instrument.instrument_provider_adapter import (
    InstrumentProviderAdapter,
)
from tests.unit.application.use_cases.instrument_history_fakes import MemoryPriceHistory

D = Dezimal
CLIENT = (
    Path(__file__).resolve().parents[5]
    / "frontend/app/src/python/finanze/infrastructure/client/instrument"
    / "yfinance_client.py"
)
SINCE, UNTIL = date(2024, 1, 1), date(2024, 12, 31)
DAY = date(2024, 6, 10)


class _Bridge:
    """The app's bridge to Yahoo, which answers null when it cannot ask."""

    def __init__(self, symbols, charts):
        self.symbols = symbols
        self.charts = charts

    async def searchSymbols(self, query, _type):
        return json.dumps(self.symbols.get(query, []))

    async def getHistory(self, symbol, _since, _until):
        return json.dumps(self.charts.get(symbol))

    async def getSplits(self, symbol, _since, _until):
        chart = self.charts.get(symbol)
        return json.dumps(chart and chart["splits"])

    async def getDividends(self, symbol, _since, _until):
        return json.dumps(self.charts.get(symbol))

    async def getProfile(self, symbol):
        return json.dumps(self.charts.get(symbol))


@pytest.fixture
def yahoo(monkeypatch):
    def build(symbols, charts=None):
        bridge = SimpleNamespace(yahooFinance=_Bridge(symbols, charts or {}))
        monkeypatch.setitem(sys.modules, "js", SimpleNamespace(jsBridge=bridge))
        spec = importlib.util.spec_from_file_location("mobile_yfinance_client", CLIENT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.YFinanceClient()

    return build


def _request(isin="US02079K3059", ticker="GOOGL"):
    return InstrumentDataRequest(type=InstrumentType.STOCK, isin=isin, ticker=ticker)


def _chart(dividends=(), splits=((DAY, 10),)):
    return {
        "known": True,
        "currency": "USD",
        "dividends": [
            {"date": day.isoformat(), "amount": amount, "currency": None}
            for day, amount in dividends
        ],
        "splits": [{"date": day.isoformat(), "ratio": ratio} for day, ratio in splits],
    }


def _prices(*prices, currency="USD"):
    return {
        "points": [
            {"date": (DAY + timedelta(days=offset)).isoformat(), "price": price}
            for offset, price in enumerate(prices)
        ],
        "currency": currency,
    }


NO_PRICES = {"points": [], "currency": None}


class TestHistory:
    @pytest.mark.asyncio
    async def test_the_prices_of_its_listing(self, yahoo):
        client = yahoo({"US02079K3059": ["GOOGL"]}, {"GOOGL": _prices(175, 176)})

        points, symbol, source = await client.get_history(_request(), SINCE, UNTIL)

        assert [point.price for point in points] == [D(175), D(176)]
        # the bridge writes them as text, and they are compared with dates
        assert [point.date for point in points] == [DAY, DAY + timedelta(days=1)]
        assert (symbol, source) == ("GOOGL", "yfinance")

    @pytest.mark.asyncio
    async def test_not_answering_is_not_having_no_prices(self, yahoo):
        found = {"US02079K3059": ["GOOGL"]}
        without_prices = yahoo(found, {"GOOGL": NO_PRICES})
        assert await without_prices.get_history(_request(), SINCE, UNTIL) == (
            [],
            None,
            None,
        )
        assert await yahoo({}).get_history(_request(ticker=None), SINCE, UNTIL) == (
            [],
            None,
            None,
        )

        for symbols in (found, {"US02079K3059": None}):
            with pytest.raises(InstrumentProviderUnavailable):
                await yahoo(symbols).get_history(_request(), SINCE, UNTIL)

    @pytest.mark.asyncio
    async def test_a_known_listing_does_not_need_the_search(self, yahoo):
        client = yahoo({"US02079K3059": None}, {"GOOGL": _prices(175)})

        points, symbol, _ = await client.get_history(
            _request(), SINCE, UNTIL, preferred_symbol="GOOGL"
        )

        assert ([point.price for point in points], symbol) == ([D(175)], "GOOGL")

    @pytest.mark.asyncio
    async def test_the_prices_missed_offline_are_asked_again(self, yahoo):
        storage = MemoryPriceHistory()

        async def history(client):
            provider = InstrumentProviderAdapter.__new__(InstrumentProviderAdapter)
            provider._log = logging.getLogger(__name__)
            provider._yf = client
            loader = InstrumentHistoryLoader(provider, storage)
            return await loader.history("GOOGL", _request(), SINCE, UNTIL, UNTIL)

        assert await history(yahoo({"US02079K3059": None})) == []
        assert await history(yahoo({"US02079K3059": ["GOOGL"]})) == []
        assert (storage.no_result, storage.gaps["GOOGL"]) == (set(), set())

        online = yahoo({"US02079K3059": ["GOOGL"]}, {"GOOGL": _prices(175)})
        assert [point.price for point in await history(online)] == [D(175)]


class TestSplits:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("isin", ["US02079K3059", None])
    async def test_the_ticker_finds_it_without_its_isin(self, yahoo, isin):
        client = yahoo({"GOOGL": ["GOOGLA.DE", "GOOGL"]}, {"GOOGL": _chart()})

        [found] = await client.get_splits(_request(isin), SINCE, UNTIL)

        assert (str(found.date), found.ratio) == ("2024-06-10", D(10))

    @pytest.mark.asyncio
    async def test_not_knowing_it_is_not_having_none(self, yahoo):
        unknown = yahoo({}).get_splits(_request(ticker=None), SINCE, UNTIL)
        unanswered = yahoo({"US02079K3059": ["GOOGL"]}).get_splits(
            _request(), SINCE, UNTIL
        )

        assert (await unknown, await unanswered) == (None, None)
        with pytest.raises(InstrumentProviderUnavailable):
            await yahoo({"US02079K3059": None}).get_splits(_request(), SINCE, UNTIL)

    @pytest.mark.asyncio
    async def test_one_without_splits(self, yahoo):
        client = yahoo({"US02079K3059": ["GOOGL"]}, {"GOOGL": _chart(splits=())})

        assert await client.get_splits(_request(), SINCE, UNTIL) == []


class TestDividends:
    @pytest.mark.asyncio
    async def test_are_what_was_paid_then(self, yahoo):
        client = yahoo(
            {"GOOGL": ["GOOGL"]}, {"GOOGL": _chart([(date(2024, 3, 5), 0.04)])}
        )

        found = await client.get_dividends(_request(), SINCE)

        assert found.symbol == "GOOGL"
        assert [paid.amount for paid in found.dividends] == [D("0.4")]

    @pytest.mark.asyncio
    async def test_a_ticker_its_search_does_not_know_either(self, yahoo):
        request = _request(isin=None, ticker="ZZQQXY")

        assert await yahoo({}).get_dividends(request, SINCE) is None
        with pytest.raises(InstrumentProviderUnavailable):
            await yahoo({"ZZQQXY": ["ZZQQXY"]}).get_dividends(request, SINCE)


class TestComposition:
    NOTHING = {"country": None, "sector": None}

    @pytest.mark.asyncio
    async def test_the_first_listing_that_tells_of_the_company(self, yahoo):
        client = yahoo(
            {"US02079K3059": ["GOOGL", "ABEA.F"]},
            {
                "ABEA.F": self.NOTHING,
                "GOOGL": {"country": "United States", "sector": "Real Estate"},
            },
        )

        composition = await client.get_composition("US02079K3059")

        assert composition.regions == {Region.UNITED_STATES: 100}
        assert composition.sectors == {Sector.REAL_ESTATE: 100}

    @pytest.mark.asyncio
    async def test_none_when_it_says_nothing_of_it(self, yahoo):
        client = yahoo({"US02079K3059": ["GOOGL"]}, {"GOOGL": self.NOTHING})

        assert await client.get_composition("US02079K3059") is None
        assert await client.get_composition("US0378331005") is None

    @pytest.mark.asyncio
    async def test_not_answering_is_not_knowing_nothing(self, yahoo):
        client = yahoo({"US02079K3059": ["GOOGL"]})

        with pytest.raises(InstrumentProviderUnavailable):
            await client.get_composition("US02079K3059")
