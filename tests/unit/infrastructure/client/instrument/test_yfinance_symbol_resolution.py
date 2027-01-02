import logging
from datetime import date
from unittest.mock import Mock

import pandas as pd
import pytest
import yfinance as yf
from yfinance.data import YfData
from yfinance.exceptions import YFPricesMissingError, YFTzMissingError

from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import InstrumentDataRequest, InstrumentType
from infrastructure.client.instrument.yfinance_client import YFinanceClient


@pytest.mark.parametrize(
    "query",
    [
        "ISHRS EMRG MARKT INDX FND D EU",
        "Fondo Naranja Prudente FI",
        "IE00BYWYCC39",
        "0P0001AINL.F.EXTRA.LONG",
    ],
)
def test_non_ticker_queries_are_not_ticker_shaped(query):
    assert YFinanceClient._looks_like_ticker(query) is False


@pytest.mark.parametrize("query", ["AAPL", "REP.MC", "0P0001AINL.F", "BRK-B", "^GSPC"])
def test_ticker_shaped_queries(query):
    assert YFinanceClient._looks_like_ticker(query) is True


@pytest.mark.asyncio
async def test_empty_lookup_for_name_returns_no_candidates(monkeypatch):
    client = YFinanceClient.__new__(YFinanceClient)

    class _EmptyLookup:
        def __init__(self, query):
            pass

        def get_mutualfund(self):
            return None

    monkeypatch.setattr(
        "infrastructure.client.instrument.yfinance_client.yf.Lookup", _EmptyLookup
    )

    candidates = await client._resolve_symbol_candidates.__wrapped__(
        client, "ISHRS EMRG MARKT INDX FND D EU", InstrumentType.MUTUAL_FUND
    )

    assert candidates == []


@pytest.mark.parametrize(
    "instrument_type",
    [InstrumentType.MUTUAL_FUND, InstrumentType.ETF, InstrumentType.STOCK],
)
@pytest.mark.asyncio
async def test_name_never_becomes_a_ticker_for_any_type(monkeypatch, instrument_type):
    client = YFinanceClient.__new__(YFinanceClient)

    class _EmptyLookup:
        def __init__(self, query):
            pass

        def get_mutualfund(self):
            return None

        get_etf = get_mutualfund
        get_stock = get_mutualfund

    monkeypatch.setattr(
        "infrastructure.client.instrument.yfinance_client.yf.Lookup", _EmptyLookup
    )

    candidates = await client._resolve_symbol_candidates.__wrapped__(
        client, "Vanguard FTSE All-World UCITS ETF", instrument_type
    )

    assert candidates == []


@pytest.mark.asyncio
async def test_name_search_still_returns_symbols_when_lookup_hits(monkeypatch):
    import pandas as pd

    client = YFinanceClient.__new__(YFinanceClient)

    class _HitLookup:
        def __init__(self, query):
            pass

        def get_etf(self):
            return pd.DataFrame(
                {"exchange": ["GER", "AMS"]}, index=["VWCE.DE", "VWRL.AS"]
            )

    monkeypatch.setattr(
        "infrastructure.client.instrument.yfinance_client.yf.Lookup", _HitLookup
    )

    candidates = await client._resolve_symbol_candidates.__wrapped__(
        client, "Vanguard FTSE All-World UCITS ETF", InstrumentType.ETF
    )

    assert set(candidates) == {"VWCE.DE", "VWRL.AS"}


@pytest.mark.parametrize(
    "error, answered",
    [
        (YFPricesMissingError("MSFT", ""), True),
        (YFTzMissingError("MSFT"), True),
        (ConnectionError("Offline"), False),
    ],
)
@pytest.mark.asyncio
async def test_not_answering_is_not_having_no_prices(monkeypatch, error, answered):
    client = YFinanceClient.__new__(YFinanceClient)
    client._log = logging.getLogger(__name__)

    async def candidates(_query, _type):
        return ["MSFT"]

    class _Ticker:
        def __init__(self, _symbol):
            pass

        def history(self, raise_errors=False, **_):
            if raise_errors:
                raise error

    monkeypatch.setattr(client, "_resolve_symbol_candidates", candidates)
    monkeypatch.setattr(
        "infrastructure.client.instrument.yfinance_client.yf.Ticker", _Ticker
    )
    history = client.get_history(
        InstrumentDataRequest(type=InstrumentType.STOCK, ticker="MSFT"),
        date(2024, 1, 1),
        date(2024, 2, 1),
    )

    if answered:
        assert await history == ([], None, None)
    else:
        with pytest.raises(InstrumentProviderUnavailable):
            await history


@pytest.mark.asyncio
async def test_not_reaching_yahoo_for_the_timezone_is_not_having_no_prices(monkeypatch):
    client = YFinanceClient.__new__(YFinanceClient)
    client._log = logging.getLogger(__name__)
    request = InstrumentDataRequest(type=InstrumentType.STOCK, ticker="MSFT")
    missing = {"code": "Not Found", "description": "No data found, delisted"}

    async def candidates(_query, _type):
        return ["MSFT"]

    def offline(*_, **__):
        raise ConnectionError("Offline")

    def no_data(*_, **__):
        return Mock(json=lambda: {"chart": {"result": None, "error": missing}})

    tz_cache = Mock(lookup=lambda _symbol: None)
    monkeypatch.setattr(client, "_resolve_symbol_candidates", candidates)
    monkeypatch.setattr(yf.base.cache, "get_tz_cache", lambda: tz_cache)
    # it looks elsewhere for the first two timezones it cannot find
    monkeypatch.setattr(yf.base, "_tz_info_fetch_ctr", 2)

    for name in ("get", "cache_get"):
        monkeypatch.setattr(YfData, name, offline)
    with pytest.raises(InstrumentProviderUnavailable):
        await client.get_history(request, date(2024, 1, 1), date(2024, 2, 1))

    for name in ("get", "cache_get"):
        monkeypatch.setattr(YfData, name, no_data)
    history = await client.get_history(request, date(2024, 1, 1), date(2024, 2, 1))
    assert history == ([], None, None)
    assert yf.config.debug.hide_exceptions is True


@pytest.mark.asyncio
async def test_lookup_leaves_out_the_results_without_a_name(monkeypatch):
    rows = pd.DataFrame(
        {
            "shortName": [float("nan"), None, "Fund"],
            "longName": ["Long name", float("nan"), "Other"],
        },
        index=["A.F", "B.F", "C.F"],
    )
    lookup = Mock(get_mutualfund=Mock(return_value=rows))
    monkeypatch.setattr(yf, "Lookup", Mock(return_value=lookup))

    found = await YFinanceClient().lookup(
        InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, name="Fund")
    )

    assert [(entry.symbol, entry.name) for entry in found] == [
        ("A.F", "Long name"),
        ("C.F", "Fund"),
    ]
