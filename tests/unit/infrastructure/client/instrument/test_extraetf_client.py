from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentDividend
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


_CACHED = (
    ExtraEtfClient._search,
    ExtraEtfClient.get_instrument_info,
    ExtraEtfClient.get_dividends,
)


@pytest_asyncio.fixture(autouse=True)
async def _clear_caches():
    for method in _CACHED:
        await method.cache.clear()
    yield
    for method in _CACHED:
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


def _detail(**fields):
    return {"results": [{"isin": ISIN, "currency": "USD", **fields}]}


class TestDividends:
    @pytest.mark.asyncio
    async def test_gives_what_the_fund_announced_oldest_first(self):
        body = _detail(
            is_distributing=True,
            distribution_frequency_months={
                "2026": [
                    {
                        "ex_date": "2026-03-19",
                        "pay_date": "",
                        "total_in_tc": "0.131",
                        "total_in_eur": 0.113162254,
                    }
                ],
                "2025": [
                    {
                        "ex_date": "2025-12-18",
                        "pay_date": "2025-12-31",
                        "total_in_tc": "0.299086",
                    },
                    {"ex_date": "", "pay_date": "", "total_in_tc": "0.3"},
                    {"ex_date": "2025-09-18", "total_in_tc": None},
                    {"ex_date": "2025-06-18", "total_in_tc": "0"},
                ],
            },
        )
        client = _client(_response(200, body))

        dividends = await client.get_dividends(ISIN)

        assert client._session.get.await_args.args[0] == (
            "https://extraetf.com/api-v2/detail/"
        )
        assert dividends == [
            InstrumentDividend(
                ex_date=date(2025, 12, 18),
                amount=Dezimal("0.299086"),
                currency="USD",
                pay_date=date(2025, 12, 31),
            ),
            InstrumentDividend(
                ex_date=date(2026, 3, 19), amount=Dezimal("0.131"), currency="USD"
            ),
        ]

    @pytest.mark.asyncio
    async def test_an_accumulating_etf_pays_none(self):
        client = _client(
            _response(
                200, _detail(is_accumulating=True, distribution_frequency_months={})
            )
        )

        assert await client.get_dividends(ISIN) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            {"results": []},
            _detail(is_distributing=True, distribution_frequency_months={}),
            _detail(is_distributing=True, distribution_frequency_months=None),
            _detail(
                currency=None,
                is_distributing=True,
                distribution_frequency_months={
                    "2025": [{"ex_date": "2025-12-18", "total_in_tc": "1"}]
                },
            ),
        ],
    )
    async def test_says_nothing_when_it_does_not_know(self, body):
        client = _client(_response(200, body))

        assert await client.get_dividends(ISIN) is None

    @pytest.mark.asyncio
    async def test_unknown_isin(self):
        assert await _client(_response(404)).get_dividends(ISIN) is None

    @pytest.mark.asyncio
    async def test_an_error_is_raised_and_asked_again(self):
        client = _client(_response(503))
        with pytest.raises(RuntimeError, match="HTTP 503"):
            await client.get_dividends(ISIN)

        client._session.get.return_value = _response(200, _detail(is_accumulating=True))
        assert await client.get_dividends(ISIN) == []
