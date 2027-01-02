from unittest.mock import AsyncMock

import pytest

from domain.dezimal import Dezimal
from domain.instrument import (
    InstrumentDataRequest,
    InstrumentInfo,
    InstrumentOverview,
    InstrumentType,
)
from infrastructure.client.instrument.instrument_provider_adapter import (
    InstrumentProviderAdapter,
)


@pytest.mark.asyncio
async def test_stock_search_falls_back_to_yfinance_when_tradingview_returns_no_results():
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    request = InstrumentDataRequest(type=InstrumentType.STOCK, ticker="AAPL")
    expected = [
        InstrumentOverview(
            name="Apple Inc.",
            symbol="AAPL",
            type=InstrumentType.STOCK,
        )
    ]
    adapter._tv = AsyncMock()
    adapter._tv.search = AsyncMock(return_value=[])
    adapter._yf = AsyncMock()
    adapter._yf.lookup = AsyncMock(return_value=expected)

    results = await adapter._stock_search(request)

    assert results == expected
    adapter._tv.search.assert_awaited_once_with(request)
    adapter._yf.lookup.assert_awaited_once_with(request)


@pytest.mark.asyncio
async def test_fund_search_falls_back_to_ft_when_finect_returns_no_results():
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    request = InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, name="Fund")
    expected = [
        InstrumentOverview(
            name="Fund result",
            type=InstrumentType.MUTUAL_FUND,
        )
    ]
    adapter._finect = AsyncMock()
    adapter._finect.search = AsyncMock(return_value=[])
    adapter._ft = AsyncMock()
    adapter._ft.search = AsyncMock(return_value=expected)
    adapter._yf = AsyncMock()
    adapter._yf.lookup = AsyncMock(return_value=[])

    results = await adapter._fund_etf_search(request)

    assert results == expected
    adapter._finect.search.assert_awaited_once_with(request)
    adapter._ft.search.assert_awaited_once_with(request)
    adapter._yf.lookup.assert_not_awaited()


@pytest.mark.asyncio
async def test_etf_search_falls_through_empty_providers_to_yfinance():
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    request = InstrumentDataRequest(type=InstrumentType.ETF, isin="IE00TEST")
    expected = [
        InstrumentOverview(
            isin="IE00TEST",
            name="ETF result",
            type=InstrumentType.ETF,
        )
    ]
    calls = []

    async def finect_search(_request):
        calls.append("finect")
        return []

    async def ft_search(_request):
        calls.append("ft")
        return []

    async def extraetf_search(_request):
        calls.append("ee")
        return []

    async def yfinance_lookup(_request):
        calls.append("yf")
        return expected

    adapter._finect = AsyncMock()
    adapter._finect.search = AsyncMock(side_effect=finect_search)
    adapter._ft = AsyncMock()
    adapter._ft.search = AsyncMock(side_effect=ft_search)
    adapter._ee = AsyncMock()
    adapter._ee.search = AsyncMock(side_effect=extraetf_search)
    adapter._yf = AsyncMock()
    adapter._yf.lookup = AsyncMock(side_effect=yfinance_lookup)
    adapter._le = AsyncMock()
    adapter._le.search = AsyncMock(return_value=[])

    results = await adapter._fund_etf_search(request)

    assert results == expected
    assert calls == ["finect", "ft", "ee", "yf"]
    adapter._le.search.assert_not_awaited()


@pytest.mark.asyncio
async def test_etf_search_falls_back_to_local_etf_when_other_providers_return_no_results():
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    request = InstrumentDataRequest(type=InstrumentType.ETF, isin="IE00TEST")
    expected = [
        InstrumentOverview(
            isin="IE00TEST",
            name="Local ETF result",
            type=InstrumentType.ETF,
        )
    ]
    adapter._finect = AsyncMock()
    adapter._finect.search = AsyncMock(return_value=[])
    adapter._ft = AsyncMock()
    adapter._ft.search = AsyncMock(return_value=[])
    adapter._ee = AsyncMock()
    adapter._ee.search = AsyncMock(return_value=[])
    adapter._yf = AsyncMock()
    adapter._yf.lookup = AsyncMock(return_value=[])
    adapter._le = AsyncMock()
    adapter._le.search = AsyncMock(return_value=expected)

    results = await adapter._fund_etf_search(request)

    assert results == expected
    adapter._le.search.assert_awaited_once_with(request)


@pytest.mark.asyncio
async def test_instrument_info_falls_back_to_justetf_when_yfinance_returns_no_info():
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    request = InstrumentDataRequest(type=InstrumentType.ETF, isin="IE00TEST")
    expected = InstrumentInfo(
        name="ETF result",
        currency="EUR",
        type=InstrumentType.ETF,
        price=Dezimal("10.00"),
    )
    adapter._finect = AsyncMock()
    adapter._finect.get_instrument_info = AsyncMock(return_value=None)
    adapter._yf = AsyncMock()
    adapter._yf.get_instrument_info = AsyncMock(return_value=None)
    adapter._je = AsyncMock()
    adapter._je.get_instrument_info = AsyncMock(return_value=expected)
    adapter._ee = AsyncMock()
    adapter._ee.get_instrument_info = AsyncMock()

    result = await adapter._get_instrument_info(request.isin, request.type)

    assert result == expected
    adapter._finect.get_instrument_info.assert_awaited_once_with(
        request.isin, request.type
    )
    adapter._yf.get_instrument_info.assert_awaited_once_with(request.isin, request.type)
    adapter._je.get_instrument_info.assert_awaited_once_with(request.isin, request.type)
    adapter._ee.get_instrument_info.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "label, price", [("GBp", "68.41"), ("GBX", "68.41"), ("GBP", "6841")]
)
async def test_only_pence_are_turned_into_pounds(label, price):
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    adapter._yf = AsyncMock()
    quoted = {"name": "Vanguard S&P 500", "currency": label, "price": Dezimal(6841)}
    adapter._yf.lookup.return_value = [
        InstrumentOverview(type=InstrumentType.ETF, **quoted)
    ]
    adapter._yf.get_instrument_info.return_value = InstrumentInfo(
        type=InstrumentType.ETF, **quoted
    )
    request = InstrumentDataRequest(type=InstrumentType.ETF, ticker="VUSA.L")

    [found] = await adapter.lookup(request)
    # the client hands out the same cached answer again
    await adapter.get_info(request)
    info = await adapter.get_info(request)

    for quote in (found, info):
        assert (quote.price, quote.currency) == (Dezimal(price), "GBP")


def _fund_chain(**answers):
    """Each client answers what it is told, or fails with it if it is an error."""
    adapter = InstrumentProviderAdapter(enabled_clients=[])
    for name, answer in answers.items():
        ask = (
            AsyncMock(side_effect=answer)
            if isinstance(answer, Exception)
            else AsyncMock(return_value=answer)
        )
        client = AsyncMock(search=ask, lookup=ask, get_instrument_info=ask)
        setattr(adapter, f"_{name}", client)
    return adapter


@pytest.mark.asyncio
@pytest.mark.parametrize("finect", [[], RuntimeError()])
async def test_funds_are_searched_in_quefondos_after_finect(finect):
    found = [InstrumentOverview(name="Fund", type=InstrumentType.MUTUAL_FUND)]
    adapter = _fund_chain(finect=finect, qf=found, ft=[], yf=[])

    request = InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, name="Fund")

    assert await adapter.lookup(request) == found
    adapter._ft.search.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("quefondos", [[], RuntimeError()])
async def test_fund_search_goes_on_after_quefondos(quefondos):
    found = [InstrumentOverview(name="Fund", type=InstrumentType.MUTUAL_FUND)]
    adapter = _fund_chain(finect=[], qf=quefondos, ft=found)

    request = InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, name="Fund")

    assert await adapter.lookup(request) == found


@pytest.mark.asyncio
async def test_etfs_are_not_searched_in_quefondos():
    adapter = _fund_chain(finect=[], qf=[], ft=[], ee=[], yf=[], le=[])

    await adapter.lookup(InstrumentDataRequest(type=InstrumentType.ETF, name="ETF"))

    adapter._qf.search.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("yahoo", [None, RuntimeError()])
async def test_the_price_of_a_fund_is_asked_to_quefondos_after_yahoo(yahoo):
    info = InstrumentInfo(
        name="Fund",
        currency="EUR",
        type=InstrumentType.MUTUAL_FUND,
        price=Dezimal("20.26"),
    )
    adapter = _fund_chain(finect=RuntimeError(), yf=yahoo, qf=info, je=None, ee=None)

    request = InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, isin="N5396")

    assert await adapter.get_info(request) == info
    adapter._je.get_instrument_info.assert_not_awaited()
    adapter._ee.get_instrument_info.assert_not_awaited()
