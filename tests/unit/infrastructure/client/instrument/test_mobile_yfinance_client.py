"""The Yahoo client of the mobile app, which asks through the bridge of the app."""

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import InstrumentDataRequest, InstrumentType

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

    async def getSplits(self, symbol, _since, _until):
        chart = self.charts.get(symbol)
        return json.dumps(chart and chart["splits"])

    async def getDividends(self, symbol, _since, _until):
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
