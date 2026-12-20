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


def _allocation_rows(kind: str, items: list[tuple[str, str]]) -> str:
    return "".join(
        f'<tr data-testid="etf-holdings_{kind}_row">'
        f'<td data-testid="tl_etf-holdings_{kind}_value_name">{name}</td>'
        f'<td><span data-testid="tl_etf-holdings_{kind}_value_percentage">{pct}</span></td>'
        "</tr>"
        for name, pct in items
    )


def _allocation_table(kind: str, items, load_more: bool) -> str:
    link = (
        f'<a data-testid="etf-holdings_{kind}_load-more_link">Show more</a>'
        if load_more
        else ""
    )
    return (
        f'<table data-testid="etf-holdings_{kind}_table">'
        f"{_allocation_rows(kind, items)}</table>{link}"
    )


def _ajax(*components: tuple[str, str]) -> str:
    body = "".join(
        f'<component id="{cid}"><![CDATA[{html}]]></component>'
        for cid, html in components
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><ajax-response>{body}</ajax-response>'
    )


PAGE_COUNTRIES = [("United States", "70.50%"), ("Other", "29.50%")]
FULL_COUNTRIES = [("United States", "70.50%"), ("Japan", "5.70%"), ("Other", "23.80%")]
PAGE_SECTORS = [("Technology", "27.00%"), ("Other", "73.00%")]
FULL_SECTORS = [("Technology", "27.00%"), ("Financials", "16.00%"), ("Other", "57.00%")]


def _patch_site(page: str, countries_ajax=None, sectors_ajax=None):
    def respond(url, **_):
        if "loadMoreCountries" in url:
            return MagicMock(status_code=200, text=countries_ajax or "")
        if "loadMoreSectors" in url:
            return MagicMock(status_code=200, text=sectors_ajax or "")
        return MagicMock(status_code=200, text=page)

    client = MagicMock()
    client.get = AsyncMock(side_effect=respond)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return (
        patch(
            "infrastructure.client.instrument.jetf_client.etf_profile.httpx.AsyncClient",
            return_value=client,
        ),
        client,
    )


def _names(items) -> list[str]:
    return [item["name"] for item in items]


class TestAllocations:
    @pytest.mark.asyncio
    async def test_expanded_lists_found_by_testid_whatever_the_component_id(self):
        page = _page(
            BASICS_TABLE,
            _allocation_table("countries", PAGE_COUNTRIES, load_more=True),
            _allocation_table("sectors", PAGE_SECTORS, load_more=True),
        )
        countries_ajax = _ajax(
            ("id9a", "<div>unrelated</div>"),
            ("id3f", _allocation_table("countries", FULL_COUNTRIES, False)),
        )
        sectors_ajax = _ajax(
            ("idb1", _allocation_table("sectors", FULL_SECTORS, False))
        )
        patcher, _ = _patch_site(page, countries_ajax, sectors_ajax)

        with patcher:
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert _names(overview["countries"]) == ["United States", "Japan", "Other"]
        assert overview["countries"][1]["percentage"] == 5.7
        assert _names(overview["sectors"]) == ["Technology", "Financials", "Other"]

    @pytest.mark.asyncio
    async def test_no_ajax_call_without_a_show_more_link(self):
        page = _page(
            _allocation_table("countries", PAGE_COUNTRIES, load_more=False),
            _allocation_table("sectors", PAGE_SECTORS, load_more=False),
        )
        patcher, client = _patch_site(page)

        with patcher:
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert client.get.await_count == 1
        assert _names(overview["countries"]) == ["United States", "Other"]
        assert _names(overview["sectors"]) == ["Technology", "Other"]

    @pytest.mark.asyncio
    async def test_page_rows_kept_when_ajax_redirects(self):
        page = _page(
            _allocation_table("countries", PAGE_COUNTRIES, load_more=True),
            _allocation_table("sectors", PAGE_SECTORS, load_more=True),
        )
        redirect = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<ajax-response><redirect><![CDATA[/en/etf-profile.html]]></redirect>"
            "</ajax-response>"
        )
        patcher, _ = _patch_site(page, redirect, redirect)

        with patcher:
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert _names(overview["countries"]) == ["United States", "Other"]
        assert _names(overview["sectors"]) == ["Technology", "Other"]

    @pytest.mark.asyncio
    async def test_page_rows_kept_when_ajax_has_no_matching_table(self):
        page = _page(
            _allocation_table("countries", PAGE_COUNTRIES, load_more=True),
            _allocation_table("sectors", PAGE_SECTORS, load_more=True),
        )
        unrelated = _ajax(("id47", "<div>nothing here</div>"))
        patcher, _ = _patch_site(page, unrelated, unrelated)

        with patcher:
            overview = await get_etf_overview(ISIN, include_gettex=False)

        assert _names(overview["countries"]) == ["United States", "Other"]
        assert _names(overview["sectors"]) == ["Technology", "Other"]

    @pytest.mark.asyncio
    async def test_page_rows_only_when_not_expanding(self):
        page = _page(
            _allocation_table("countries", PAGE_COUNTRIES, load_more=True),
            _allocation_table("sectors", PAGE_SECTORS, load_more=True),
        )
        patcher, client = _patch_site(page)

        with patcher:
            overview = await get_etf_overview(
                ISIN, include_gettex=False, expand_allocations=False
            )

        assert client.get.await_count == 1
        assert _names(overview["countries"]) == ["United States", "Other"]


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
