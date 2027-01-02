"""What each source tells of the assets, regions and sectors of an instrument."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.instrument_exposure import (
    AssetBucket,
    ExposureDimension,
    ExposureSource,
    InstrumentKind,
    Region,
    Sector,
)
from infrastructure.client.instrument import yfinance_client
from infrastructure.client.instrument.extraetf_client import ExtraEtfClient
from infrastructure.client.instrument.finect_client import FinectClient
from infrastructure.client.instrument.ft_client import FtClient, read_composition
from infrastructure.client.instrument.local_etf_client import LocalEtfClient
from infrastructure.client.instrument.yfinance_client import YFinanceClient

ISIN = "IE00B4L5Y983"
EQUITY, BONDS, CASH = AssetBucket.EQUITY, AssetBucket.FIXED_INCOME, AssetBucket.CASH


def _response(status=200, body=None, text=""):
    response = MagicMock(ok=status < 400, status=status)
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value=text)
    response.raise_for_status = MagicMock(
        side_effect=None if status < 400 else RuntimeError(f"HTTP {status}")
    )
    return response


def _floats(weights):
    return {code: float(weight) for code, weight in weights.items()}


class TestFinect:
    BREAKDOWN = {
        "asset-allocation": {"Stock": 94, "Bond": 1, "Convertible": 2, "Cash": (9, 6)},
        "market-capitalization": {"Giant": 60},
        "regional-exposure": {
            "Estados Unidos": 60,
            "Asia Emergente": 34,
            "Mercado Emergente": 34,
            "País Desarrollado": 60,
        },
        "stock-sector": {"Technology": 50, "Financial Services": 44, "Unheard Of": 1},
    }

    def _client(self, response):
        client = FinectClient()
        client._session = MagicMock(get=AsyncMock(return_value=response))
        return client

    def _body(self, breakdown):
        def values(weight):
            long, short = weight if isinstance(weight, tuple) else (weight, 0)
            return {"long": long, "short": short}

        return {
            "data": {
                "breakdown": [
                    {
                        "type": type,
                        "items": [
                            {"drawer": drawer, "values": values(weight)}
                            for drawer, weight in rows.items()
                        ],
                    }
                    for type, rows in breakdown.items()
                ]
            }
        }

    @pytest.mark.asyncio
    async def test_reads_what_a_fund_holds_net_of_its_short_positions(self):
        client = self._client(_response(body=self._body(self.BREAKDOWN)))

        composition = await client.get_composition(ISIN, InstrumentKind.MUTUAL_FUND)

        assert composition.source == ExposureSource.FINECT
        assert _floats(composition.assets) == {EQUITY: 94, BONDS: 3, CASH: 3}
        # the ones that add up several regions are left out
        assert _floats(composition.regions) == {
            Region.UNITED_STATES: 60,
            Region.EMERGING_ASIA: 34,
        }
        assert _floats(composition.sectors) == {
            Sector.TECHNOLOGY: 50,
            Sector.FINANCIAL_SERVICES: 44,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("kind", "code", "path"),
        [
            (InstrumentKind.MUTUAL_FUND, ISIN, "funds"),
            (InstrumentKind.PRIVATE_EQUITY, ISIN, "funds"),
            (InstrumentKind.ETF, ISIN, "etfs"),
            (InstrumentKind.PENSION_FUND, "N5396", "plans"),
        ],
    )
    async def test_asks_for_each_kind_where_it_is(self, kind, code, path):
        client = self._client(_response(body=self._body(self.BREAKDOWN)))

        await client.get_composition(code, kind)

        call = client._session.get.await_args
        assert call.args[0].endswith(f"/products/collectives/{path}/{code}")
        assert call.kwargs["params"] == {"expand": "breakdown"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "response",
        [
            _response(404),
            _response(body={"data": {}}),
            _response(body={"data": None}),
            _response(body={"data": {"breakdown": []}}),
        ],
    )
    async def test_none_when_it_is_not_known(self, response):
        composition = await self._client(response).get_composition(
            ISIN, InstrumentKind.ETF
        )

        assert composition is None

    @pytest.mark.asyncio
    async def test_a_failure_is_not_a_no(self):
        with pytest.raises(RuntimeError):
            await self._client(_response(503)).get_composition(ISIN, InstrumentKind.ETF)

    def _page(self, isin=ISIN):
        product = self._body(self.BREAKDOWN)["data"] | {"isin": isin}
        state = json.dumps({"fund": {"fund": {"model": product}}})
        return f"<script>window.INITIAL_STATE={json.dumps(state)};</script>"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "failure",
        [
            _response(401, {"code": 401}),
            _response(503),
            # what it answers where there is nothing to ask
            _response(404, {"message": "no Route matched with those values"}),
            TimeoutError(),
        ],
    )
    @pytest.mark.parametrize(
        ("kind", "code", "section"),
        [
            (InstrumentKind.MUTUAL_FUND, ISIN, "fondos-inversion"),
            (InstrumentKind.ETF, ISIN, "etfs"),
            (InstrumentKind.PENSION_FUND, "N5396", "planes-pensiones"),
        ],
    )
    async def test_reads_the_page_when_the_api_fails(
        self, failure, kind, code, section
    ):
        client = self._client(None)
        client._session.get.side_effect = [failure, _response(text=self._page(code))]

        composition = await client.get_composition(code, kind)

        assert (
            client._session.get.await_args.args[0]
            == f"https://www.finect.com/{section}/{code}"
        )
        by_api = self._client(_response(body=self._body(self.BREAKDOWN)))
        assert composition == await by_api.get_composition(code, kind)

    @pytest.mark.asyncio
    async def test_the_page_may_not_know_it_either(self):
        client = self._client(None)
        client._session.get.side_effect = [_response(401), _response(404)]

        assert await client.get_composition(ISIN, InstrumentKind.ETF) is None

    @pytest.mark.asyncio
    async def test_does_not_read_the_page_of_what_the_api_does_not_know(self):
        client = self._client(_response(404, {"code": 404, "internalCode": "E-404"}))

        assert await client.get_composition(ISIN, InstrumentKind.ETF) is None
        client._session.get.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_does_not_read_the_page_when_asked_to_slow_down(self):
        client = self._client(_response(429, {"code": 429}))

        with pytest.raises(RuntimeError):
            await client.get_composition(ISIN, InstrumentKind.ETF)
        client._session.get.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("isin", ["IE00B5BMR087", None])
    async def test_an_unexpected_page_is_a_failure(self, isin):
        page = self._page(isin) if isin else "<html>Another design</html>"
        client = self._client(None)
        client._session.get.side_effect = [_response(401), _response(text=page)]

        with pytest.raises(ValueError):
            await client.get_composition(ISIN, InstrumentKind.ETF)


class TestExtraEtf:
    def _client(self, response):
        client = ExtraEtfClient()
        client._session = MagicMock(get=AsyncMock(return_value=response))
        return client

    def _detail(self, asset_class=2, **lists):
        return {
            "results": [
                {
                    "isin": ISIN,
                    "asset_class_id": asset_class,
                    "portfolio_breakdown": {
                        f"{name}_exposure_list": [
                            {"code": code, "value": value}
                            for code, value in rows.items()
                        ]
                        for name, rows in lists.items()
                    },
                }
            ]
        }

    @pytest.mark.asyncio
    async def test_reads_the_countries_as_regions(self):
        body = self._detail(
            asset_allocation={"stock": 99.6, "cash": 0.4, "bond": 0, "other": None},
            country_stocks={"US": 70, "DE": 10, "FR": 9.6, "JP": 10, "??": 1},
            global_stock={"technology": 60, "consumer_defense": 39.6},
        )

        composition = await self._client(_response(body=body)).get_composition(ISIN)

        assert composition.source == ExposureSource.EXTRAETF
        assert _floats(composition.assets) == {EQUITY: 99.6, CASH: 0.4, BONDS: 0}
        assert _floats(composition.regions) == {
            Region.UNITED_STATES: 70,
            Region.EUROZONE: 19.6,
            Region.JAPAN: 10,
        }
        assert _floats(composition.sectors) == {
            Sector.TECHNOLOGY: 60,
            Sector.CONSUMER_DEFENSIVE: 39.6,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("asset_class, code", [(4, "COMMODITY"), (1240, "CRYPTO")])
    async def test_one_of_commodities_or_crypto_has_nothing_else(
        self, asset_class, code
    ):
        body = self._detail(asset_class=asset_class)

        composition = await self._client(_response(body=body)).get_composition(ISIN)

        assert _floats(composition.weights(ExposureDimension.SECTOR)) == {code: 100}

    @pytest.mark.asyncio
    async def test_none_when_it_does_not_tell_what_it_holds(self):
        client = self._client(_response(body=self._detail()))

        assert await client.get_composition(ISIN) is None


def _table(rows, columns=("% Net assets", "% Short", "% Long")):
    head = "".join(f"<th>{column}</th>" for column in ("Type", *columns))
    body = "".join(
        f'<tr><td class="c"><span style="color:#fff; ">{name}</span></td>'
        f"<td>{weight}</td><td>1.00%</td></tr>"
        for name, weight in rows.items()
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


class TestFinancialTimes:
    ASSETS = _table({"Non-UK stock": "90.00%", "UK stock": "8.00%", "Cash": "2.00%"})
    SECTORS = _table({"Technology": "60.00%", "Healthcare": "20.00%", "Other": "18%"})
    REGIONS = _table(
        {
            "Americas": "70.00%",
            "United States": "70.00%",
            "Greater Europe": "28.00%",
            "Europe - ex Euro": "20.00%",
            "United Kingdom": "8.00%",
        }
    )
    HOLDINGS = _table({"Apple Inc.": "+25.44%", "Cash &amp; others": "--"})
    PAGE = f"<html>{ASSETS}<p>{SECTORS}{REGIONS}{HOLDINGS}</p></html>"
    LISTED = {"equities": [{"name": "Fund", "symbol": f"{ISIN}:EUR"}]}

    @pytest_asyncio.fixture(autouse=True)
    async def _clear_cache(self):
        await FtClient._search_equities.cache.clear()
        yield
        await FtClient._search_equities.cache.clear()

    def _client(self, monkeypatch, *responses):
        session = MagicMock(headers={}, request=AsyncMock(side_effect=responses))
        monkeypatch.setattr(
            "infrastructure.client.instrument.ft_client.new_impersonated_http_session",
            lambda **_: session,
        )
        return FtClient(), session.request

    def test_reads_the_tables_of_the_page(self):
        composition = read_composition(self.PAGE)

        assert composition.source == ExposureSource.FINANCIAL_TIMES
        assert _floats(composition.assets) == {EQUITY: 98, CASH: 2}
        assert _floats(composition.regions) == {
            Region.UNITED_STATES: 70,
            Region.REST_OF_EUROPE: 20,
            Region.UNITED_KINGDOM: 8,
        }
        # the ones it does not list are "Other", which stays unknown
        assert _floats(composition.sectors) == {
            Sector.TECHNOLOGY: 60,
            Sector.HEALTHCARE: 20,
        }

    def test_none_without_the_table_of_assets(self):
        assert read_composition("<html></html>") is None
        assert read_composition(self.REGIONS + self.HOLDINGS) is None

    @pytest.mark.asyncio
    async def test_looks_for_the_fund_and_reads_its_page(self, monkeypatch):
        client, request = self._client(
            monkeypatch, _response(body=self.LISTED), _response(text=self.PAGE)
        )

        composition = await client.get_composition(ISIN)

        assert composition.assets[CASH] == 2
        assert request.await_args.args == ("GET", client.HOLDINGS_URL)
        assert request.await_args.kwargs["params"] == {"s": f"{ISIN}:EUR"}

    @pytest.mark.asyncio
    async def test_does_not_ask_for_a_fund_that_is_not_listed(self, monkeypatch):
        listed = {"equities": [{"name": "Another", "symbol": "LU0000000000:EUR"}]}
        client, request = self._client(monkeypatch, _response(body=listed))

        assert await client.get_composition(ISIN) is None
        assert request.await_count == 1

    @pytest.mark.asyncio
    async def test_tries_with_another_profile_when_rejected(self, monkeypatch):
        client, _ = self._client(
            monkeypatch,
            _response(body=self.LISTED),
            _response(403),
            _response(text=self.PAGE),
        )

        assert await client.get_composition(ISIN) is not None

    @pytest.mark.asyncio
    async def test_a_failure_is_not_a_no(self, monkeypatch):
        client, _ = self._client(
            monkeypatch, _response(body=self.LISTED), _response(500)
        )

        with pytest.raises(RuntimeError):
            await client.get_composition(ISIN)


class TestLocalEtfs:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("asset_class", "bucket"),
        [
            ("Bonds", BONDS),
            ("Money Market", CASH),
            ("Precious Metals", AssetBucket.COMMODITY),
            ("Cryptocurrencies", AssetBucket.CRYPTO),
            ("Equity", None),
            (None, None),
        ],
    )
    async def test_only_the_ones_without_shares(self, asset_class, bucket):
        client = LocalEtfClient()
        client._data = {ISIN: {"asset_class": asset_class}}

        composition = await client.get_composition(ISIN)

        assert (composition and composition.assets) == (bucket and {bucket: 100})
        assert await client.get_composition("XX") is None

    @pytest.mark.asyncio
    async def test_the_list_of_the_app_has_what_is_read(self):
        # iShares Physical Gold
        composition = await LocalEtfClient().get_composition("IE00B4ND3602")

        assert composition.assets == {AssetBucket.COMMODITY: 100}


class TestYahoo:
    @pytest.fixture
    def yahoo(self, monkeypatch):
        def build(infos):
            asked = []

            def ticker(symbol):
                asked.append(symbol)
                return SimpleNamespace(info=infos[symbol])

            monkeypatch.setattr(yfinance_client.yf, "Ticker", ticker)
            monkeypatch.setattr(
                YFinanceClient, "_search_symbols", lambda *_: list(infos)
            )
            return YFinanceClient(), asked

        return build

    @pytest.mark.asyncio
    async def test_the_country_and_sector_of_the_company(self, yahoo):
        client, _ = yahoo({"SAN.MC": {"country": "Spain", "sector": "Healthcare"}})

        composition = await client.get_composition("ES0113900J37")

        assert composition.source == ExposureSource.YAHOO
        assert composition.regions == {Region.EUROZONE: 100}
        assert composition.sectors == {Sector.HEALTHCARE: 100}

    @pytest.mark.asyncio
    async def test_looks_in_a_few_listings_until_one_tells(self, yahoo):
        client, asked = yahoo(
            {"A.MC": None, "B.MI": {}, "C.F": {"sector": "Energy"}, "D": {}}
        )

        composition = await client.get_composition("ES0113900J37")

        assert (composition.regions, composition.sectors) == ({}, {Sector.ENERGY: 100})
        assert asked == ["A.MC", "B.MI", "C.F"]

    @pytest.mark.asyncio
    async def test_none_when_no_listing_tells(self, yahoo):
        client, asked = yahoo({f"{letter}.F": {} for letter in "ABCDEF"})

        assert await client.get_composition("ES0113900J37") is None
        assert len(asked) == 3
