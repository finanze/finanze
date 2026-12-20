from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.instrument import InstrumentType
from infrastructure.client.instrument.jetf_client import JustEtfClient
from infrastructure.client.instrument.jetf_client.etf_profile import get_etf_overview
from infrastructure.client.instrument.jetf_client.jetf_types import Quote

ISIN = "IE00B4L5Y983"
NAME = "iShares Core MSCI World UCITS ETF USD (Acc)"

BASICS_TABLE = """
<table data-testid="etf-basics_data_table">
  <tr><td>Index</td><td>MSCI World</td></tr>
  <tr><td>Fund currency</td><td>USD</td></tr>
  <tr><td>Total expense ratio</td><td>0.20% p.a.</td></tr>
  <tr><td>Replication</td><td>Physical (Optimized sampling)</td></tr>
</table>
"""
COUNTRY_TAX_TABLE = """
<table>
  <tr><td>Germany</td><td>Partial exemption</td></tr>
  <tr><td>Switzerland</td><td>Reporting</td></tr>
</table>
"""


def _page(*tables: str) -> str:
    return f"<html><head><title>{NAME} | A0RPWH | {ISIN}</title></head><body>{''.join(tables)}</body></html>"


def _patch_page(html: str):
    response = MagicMock(status_code=200, text=html)
    client = MagicMock()
    client.get = AsyncMock(return_value=response)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return patch(
        "infrastructure.client.instrument.jetf_client.etf_profile.httpx.AsyncClient",
        return_value=client,
    )


def _quote(mid=130.31, last=130.25, currency="EUR") -> Quote:
    return Quote(
        isin=ISIN,
        timestamp=datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc),
        exchange="gettex",
        currency=currency,
        trend=None,
        ask=130.35,
        bid=130.27,
        mid=mid,
        last=last,
        spread=0.08,
        spread_relative=0.0006,
        spread_percentage=0.06,
        day_to_day=0.5,
        day_to_day_relative=0.004,
        day_to_day_percentage=0.4,
    )


class TestProfileParsing:
    @pytest.mark.asyncio
    async def test_basics_table_first_as_justetf_renders_it_now(self):
        with _patch_page(_page(BASICS_TABLE, COUNTRY_TAX_TABLE)):
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert overview["name"] == NAME
        assert overview["fund_currency"] == "USD"
        assert overview["index"] == "MSCI World"
        assert overview["replication"] == "Physical (Optimized sampling)"

    @pytest.mark.asyncio
    async def test_basics_table_second_as_it_used_to_be(self):
        with _patch_page(_page(COUNTRY_TAX_TABLE, BASICS_TABLE)):
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert overview["fund_currency"] == "USD"

    @pytest.mark.asyncio
    async def test_page_without_basics_table(self):
        with _patch_page(_page(COUNTRY_TAX_TABLE)):
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert overview["fund_currency"] is None
        assert overview["index"] is None


@pytest_asyncio.fixture
async def client():
    await JustEtfClient.get_instrument_info.cache.clear()
    yield JustEtfClient()
    await JustEtfClient.get_instrument_info.cache.clear()


def _patch_overview(**overview):
    return patch(
        "infrastructure.client.instrument.jetf_client.get_etf_overview",
        AsyncMock(return_value={"name": NAME, "fund_currency": "USD", **overview}),
    )


class TestInstrumentInfo:
    @pytest.mark.asyncio
    async def test_gettex_price_keeps_its_own_currency(self, client):
        # a USD fund quoted on gettex in EUR: labelling 130.31 as USD was wrong
        with _patch_overview(gettex=_quote()):
            info = await client.get_instrument_info(ISIN, InstrumentType.ETF)

        assert info.price == Dezimal("130.31")
        assert info.currency == "EUR"
        assert info.name == NAME

    @pytest.mark.asyncio
    async def test_last_price_when_there_is_no_mid(self, client):
        with _patch_overview(gettex=_quote(mid=None)):
            info = await client.get_instrument_info(ISIN, InstrumentType.ETF)

        assert (info.price, info.currency) == (Dezimal("130.25"), "EUR")

    @pytest.mark.asyncio
    async def test_no_gettex_quote_gives_no_info(self, client):
        with _patch_overview(gettex=None):
            info = await client.get_instrument_info(ISIN, InstrumentType.ETF)

        assert info is None

    @pytest.mark.asyncio
    async def test_only_etfs(self, client):
        with _patch_overview(gettex=_quote()) as overview:
            info = await client.get_instrument_info(ISIN, InstrumentType.MUTUAL_FUND)

        assert info is None
        overview.assert_not_awaited()
