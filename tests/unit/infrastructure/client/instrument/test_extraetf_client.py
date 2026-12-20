from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.instrument import InstrumentDataRequest, InstrumentType
from infrastructure.client.instrument.extraetf_client import ExtraEtfClient

ISIN = "IE00B4L5Y983"


def _response(status: int, body=None):
    response = MagicMock(ok=200 <= status < 300, status=status)
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value="<title>Not Found</title>")
    response.raise_for_status = MagicMock(side_effect=RuntimeError(f"HTTP {status}"))
    return response


def _client(response) -> ExtraEtfClient:
    client = ExtraEtfClient()
    client._session = MagicMock()
    client._session.get = AsyncMock(return_value=response)
    return client


@pytest_asyncio.fixture(autouse=True)
async def _clear_caches():
    for method in (ExtraEtfClient._search, ExtraEtfClient.get_instrument_info):
        await method.cache.clear()
    yield
    for method in (ExtraEtfClient._search, ExtraEtfClient.get_instrument_info):
        await method.cache.clear()


class TestSearch:
    @pytest.mark.asyncio
    async def test_requests_the_search_url_with_a_single_slash(self):
        body = {
            "docs": [
                {
                    "isin": ISIN,
                    "fondname": "iShares Core MSCI World UCITS ETF (Acc)",
                    "currency": "USD",
                }
            ]
        }
        client = _client(_response(200, body))

        results = await client.search(
            InstrumentDataRequest(type=InstrumentType.ETF, isin=ISIN)
        )

        url = client._session.get.await_args.args[0]
        assert url == "https://extraetf.com/api-v3/search/full/"
        assert [(r.isin, r.currency) for r in results] == [(ISIN, "USD")]

    @pytest.mark.asyncio
    async def test_not_found_raises_so_the_next_provider_is_asked(self):
        client = _client(_response(404))

        with pytest.raises(RuntimeError, match="HTTP 404"):
            await client.search(
                InstrumentDataRequest(type=InstrumentType.ETF, isin=ISIN)
            )

    @pytest.mark.asyncio
    async def test_only_etfs_are_searched(self):
        client = _client(_response(200, {"docs": []}))

        results = await client.search(
            InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, isin=ISIN)
        )

        assert results == []
        client._session.get.assert_not_awaited()


class TestInstrumentInfo:
    @pytest.mark.asyncio
    async def test_requests_the_detail_url(self):
        body = {
            "results": [
                {
                    "fondname": "iShares Core MSCI World UCITS ETF (Acc)",
                    "currency": "USD",
                    "last_quote": {"m": "130.31", "c": "EUR"},
                }
            ]
        }
        client = _client(_response(200, body))

        info = await client.get_instrument_info(ISIN, InstrumentType.ETF)

        url = client._session.get.await_args.args[0]
        assert url == "https://extraetf.com/api-v2/detail/"
        assert (info.price, info.currency) == (Dezimal("130.31"), "EUR")
