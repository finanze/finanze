import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.exception.exceptions import InvalidInstrumentExposure
from domain.fetch_record import DataSource
from domain.global_position import (
    AssetType,
    EquityType,
    FundDetail,
    FundInvestments,
    FundType,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.instrument_exposure import (
    _REGION_BY_COUNTRY,
    EXPOSURE_CODES,
    UNKNOWN,
    AIComposition,
    AssetBucket,
    ExposureBasis,
    ExposureDimension,
    ExposureHolding,
    ExposureSource,
    InstrumentComposition,
    InstrumentExposure,
    InstrumentKind,
    RegisteredInstrument,
    Region,
    Sector,
    ai_origin,
    best_exposure,
    check_manual_weights,
    composition_by_asset_type,
    distribute,
    held_instruments,
    region_of,
    tells_all,
)

D = Dezimal
REGION, SECTOR = ExposureDimension.REGION, ExposureDimension.SECTOR
NOW = datetime(2026, 1, 10, tzinfo=timezone.utc)
EQUITY, BONDS, CASH = AssetBucket.EQUITY, AssetBucket.FIXED_INCOME, AssetBucket.CASH
US, JAPAN = Region.UNITED_STATES, Region.JAPAN


def _composition(assets=None, regions=None, sectors=None, source=ExposureSource.FINECT):
    def decimals(weights):
        return {code: D(str(weight)) for code, weight in (weights or {}).items()}

    return InstrumentComposition(
        source, decimals(assets), decimals(regions), decimals(sectors)
    )


def _regions(composition):
    return {code: float(weight) for code, weight in composition.weights(REGION).items()}


class TestWeights:
    def test_what_is_not_in_shares_counts_apart(self):
        fund = _composition({EQUITY: 60, BONDS: 30, CASH: 10}, {US: 45, JAPAN: 15})

        assert _regions(fund) == {
            "UNITED_STATES": 45,
            "JAPAN": 15,
            "FIXED_INCOME": 30,
            "CASH": 10,
        }

    def test_a_fund_without_shares_is_only_what_it_holds(self):
        assert _regions(_composition({EQUITY: 0.4, BONDS: 79.6, CASH: 20})) == {
            "FIXED_INCOME": 79.9197,
            "CASH": 20.0803,
        }

    def test_what_is_lost_by_rounding_is_shared_out(self):
        fund = _composition({EQUITY: 100}, {US: 74.6, JAPAN: 24.8})

        assert sum(fund.weights(REGION).values()) == 100

    def test_a_larger_gap_is_left_unknown(self):
        fund = _composition({EQUITY: 100}, {US: 70, JAPAN: 24})

        assert _regions(fund) == {"UNITED_STATES": 70, "JAPAN": 24}

    @pytest.mark.parametrize("told", [80, 115])
    def test_regions_far_from_its_shares_do_not_hold_up(self, told):
        fund = _composition({EQUITY: 95, CASH: 5}, {US: told})

        assert _regions(fund) == {"CASH": 5}

    def test_borrowed_money_does_not_make_it_larger_than_it_is(self):
        fund = _composition(
            {EQUITY: 120, CASH: -20}, {US: 90, JAPAN: 30, Region.AFRICA: -0.2}
        )

        assert _regions(fund) == {"UNITED_STATES": 75, "JAPAN": 25}

    def test_a_source_without_assets_is_taken_as_it_is(self):
        assert _regions(_composition(regions={US: 60})) == {"UNITED_STATES": 60}
        assert _regions(_composition(regions={US: 90, JAPAN: 30})) == {
            "UNITED_STATES": 75,
            "JAPAN": 25,
        }
        assert _regions(_composition()) == {}


class TestBestExposure:
    COMPLETE = _composition({EQUITY: 100}, {US: 95}, source=ExposureSource.EXTRAETF)
    HALF = _composition({EQUITY: 50, BONDS: 50}, {US: 20})

    def test_the_first_one_that_tells_nearly_all(self):
        first = _composition({EQUITY: 100}, {US: 91})

        best = best_exposure(REGION, [self.HALF, first, self.COMPLETE], NOW)

        assert best.source == ExposureSource.FINECT
        assert best.weights == {"UNITED_STATES": 91}
        assert best.updated_at == NOW

    def test_or_else_the_one_that_tells_most(self):
        less = _composition({EQUITY: 70, CASH: 30}, source=ExposureSource.EXTRAETF)

        assert best_exposure(REGION, [less, self.HALF], NOW).weights == {
            "FIXED_INCOME": 50
        }

    def test_none_when_nobody_tells_anything(self):
        assert best_exposure(SECTOR, [_composition({EQUITY: 100})], NOW) is None

    def test_nothing_else_is_asked_once_both_are_told(self):
        sectors = _composition({EQUITY: 100}, sectors={Sector.ENERGY: 100})

        assert not tells_all([self.COMPLETE])
        assert tells_all([self.COMPLETE, sectors])

    def test_the_kind_of_fund_tells_it_when_it_is_only_one(self):
        def by(asset_type):
            composition = composition_by_asset_type(asset_type)
            return composition and composition.weights(SECTOR)

        assert by(AssetType.FIXED_INCOME) == {"FIXED_INCOME": 100}
        assert by(AssetType.MONEY_MARKET) == {"CASH": 100}
        assert by(AssetType.EQUITY) is by(AssetType.MIXED) is by(None) is None


def _exposure(weights, source=ExposureSource.FINECT, dimension=REGION):
    return InstrumentExposure(
        dimension,
        {code: D(weight) for code, weight in weights.items()},
        source,
        NOW,
        manual=source == ExposureSource.MANUAL,
    )


class TestRegisteredInstrument:
    def _instrument(self, **extra):
        return RegisteredInstrument(
            **{
                "id": uuid4(),
                "key": "US0378331005",
                "kind": InstrumentKind.STOCK,
                "name": "Apple",
                **extra,
            }
        )

    def test_what_the_user_said_goes_first(self):
        found = _exposure({"UNITED_STATES": 100})
        said = _exposure({"JAPAN": 100}, ExposureSource.MANUAL)
        instrument = self._instrument(exposures=[found, said])

        assert instrument.exposure(REGION) == said
        assert instrument.found_exposure(REGION) == found
        assert instrument.exposure(SECTOR) is None

    def test_a_worse_answer_does_not_replace_a_better_one(self):
        whole = _exposure({"JAPAN": 95})
        part = _exposure({"JAPAN": 60})

        assert part.is_worse_than(whole)
        assert not whole.is_worse_than(part)
        assert not _exposure({"JAPAN": 92}).is_worse_than(whole)

    @pytest.mark.parametrize(
        ("days", "extra", "due"),
        [
            (89, {}, False),
            (90, {}, True),
            (59, {"kind": InstrumentKind.ETF}, False),
            (60, {"kind": InstrumentKind.MUTUAL_FUND}, True),
            (6, {"exposures": []}, False),
            (7, {"exposures": []}, True),
            (1, {"answered": False}, True),
            (0, {"answered": False}, False),
            (900, {"key": "AAPL"}, False),
        ],
    )
    def test_is_looked_for_again_after_some_time(self, days, extra, due):
        whole = [
            _exposure({"JAPAN": 100}),
            _exposure({"ENERGY": 100}, dimension=SECTOR),
        ]
        instrument = self._instrument(
            **{
                "checked_at": NOW - timedelta(days=days),
                "answered": True,
                "exposures": whole,
                **extra,
            }
        )

        assert instrument.is_due(NOW) is due

    def test_what_an_ai_said_does_not_stop_looking_for_it(self):
        instrument = self._instrument(
            checked_at=NOW - timedelta(days=7),
            answered=True,
            exposures=[
                _exposure({"JAPAN": 100}, ExposureSource.AI),
                _exposure({"ENERGY": 100}, dimension=SECTOR),
            ],
        )

        assert instrument.is_due(NOW)

    def test_is_looked_for_as_soon_as_it_is_known(self):
        assert self._instrument().is_due(NOW)

    @pytest.mark.parametrize(
        ("minutes", "extra", "due"),
        [
            (59, {}, False),
            (60, {}, True),
            (0, {"answered": False}, True),
            (900, {"key": "AAPL"}, False),
        ],
    )
    def test_is_looked_for_sooner_when_the_user_asks(self, minutes, extra, due):
        instrument = self._instrument(
            **{
                "checked_at": NOW - timedelta(minutes=minutes),
                "answered": True,
                **extra,
            }
        )

        assert instrument.is_due(NOW, force=True) is due


PUBLISHED, INDEX, ESTIMATE = ExposureBasis
FUND, STOCK = InstrumentKind.MUTUAL_FUND, InstrumentKind.STOCK


def _answer(assets=None, areas=None, sectors=None, basis=(PUBLISHED,) * 3):
    def decimals(weights):
        return {code: D(str(weight)) for code, weight in (weights or {}).items()}

    return AIComposition(decimals(assets), decimals(areas), decimals(sectors), *basis)


class TestAIComposition:
    def test_countries_are_grouped_and_counted_over_the_whole_fund(self):
        fund = _answer(
            {EQUITY: 60, BONDS: 30, CASH: 10}, {"DE": 30, "FR": 20, "JAPAN": 50}
        )

        assert fund.weights(REGION, FUND) == {
            "EUROZONE": 30,
            "JAPAN": 30,
            "FIXED_INCOME": 30,
            "CASH": 10,
        }
        # the part in shares is there, but nobody said where
        assert fund.weights(SECTOR, FUND) == {"FIXED_INCOME": 30, "CASH": 10}

    def test_what_is_left_out_is_not_shared_out(self):
        fund = _answer({EQUITY: 100}, {"US": 50, "XX": 20, "JP": 10})

        assert fund.weights(REGION, FUND) == {"UNITED_STATES": 50, "JAPAN": 10}

    def test_nothing_said_of_the_assets_means_shares(self):
        assert _answer(areas={"US": 40}).weights(REGION, FUND) == {"UNITED_STATES": 40}
        assert _answer().weights(REGION, FUND) == {}

    def test_what_does_not_add_up_is_dropped(self):
        fund = _answer({EQUITY: 50, BONDS: 50}, {"US": 90, "JP": 40})

        assert fund.weights(REGION, FUND) == {"FIXED_INCOME": 50}
        assert (
            _answer({EQUITY: 100}, {"US": "NaN", "JP": -5}).weights(REGION, FUND) == {}
        )

    def test_never_adds_up_to_more_than_all(self):
        fund = _answer(
            {EQUITY: "99.7", CASH: "0.9"},
            {"US": "33.337", "JP": "33.337", "DE": "34.1"},
        )
        weights = fund.weights(REGION, FUND)

        assert sum(weights.values(), D(0)) == 100
        assert check_manual_weights(REGION, FUND, weights) == weights

    def test_a_company_is_in_one_place(self):
        company = _answer({EQUITY: 100}, {"US": 70, "IE": 30}, {Sector.ENERGY: 100})

        assert company.weights(REGION, STOCK) == {"UNITED_STATES": 100}
        assert company.weights(SECTOR, STOCK) == {"ENERGY": 100}
        assert _answer().weights(REGION, STOCK) == {}

    @pytest.mark.parametrize(
        ("assets", "basis", "expected"),
        [
            ({EQUITY: 100}, (PUBLISHED, PUBLISHED, ESTIMATE), PUBLISHED),
            ({EQUITY: 100}, (ESTIMATE, PUBLISHED, PUBLISHED), ESTIMATE),
            ({EQUITY: 100}, (PUBLISHED, INDEX, PUBLISHED), INDEX),
            ({BONDS: 100}, (PUBLISHED, None, None), PUBLISHED),
            ({EQUITY: 40, BONDS: 60}, (PUBLISHED, None, None), PUBLISHED),
            ({}, (None, PUBLISHED, None), PUBLISHED),
            ({EQUITY: 100}, (None, None, None), ESTIMATE),
        ],
    )
    def test_is_as_good_as_its_weakest_part(self, assets, basis, expected):
        assert _answer(assets, {"US": 100}, basis=basis).basis(REGION, FUND) == expected

    def test_is_only_published_when_it_was_read_somewhere(self):
        def origin(basis=PUBLISHED, as_of="2026-07", links=(), has_read=False):
            return ai_origin("OPENAI", "gpt-6", basis, as_of, links, has_read)

        read = origin(
            links=["https://a.com/x", "javascript:alert(1)", "https://a.com/x"]
        )
        assert (read.basis, read.as_of) == (PUBLISHED, "2026-07")
        assert read.links == ["https://a.com/x"]
        assert origin(has_read=True).basis == PUBLISHED

        made_up = origin()
        assert (made_up.basis, made_up.as_of) == (ESTIMATE, None)
        estimated = origin(ESTIMATE, links=["https://a.com"])
        assert (estimated.as_of, estimated.links) == (None, ["https://a.com"])
        assert origin(as_of="last month", has_read=True).as_of is None


class TestManualWeights:
    def test_keeps_what_has_a_weight(self):
        weights = {"JAPAN": D(60), "CASH": D(10), "AFRICA": D(0)}

        assert check_manual_weights(REGION, InstrumentKind.ETF, weights) == {
            "JAPAN": D(60),
            "CASH": D(10),
        }

    @pytest.mark.parametrize(
        ("dimension", "kind", "weights"),
        [
            (REGION, InstrumentKind.ETF, {}),
            (REGION, InstrumentKind.ETF, {"JAPAN": 0}),
            (REGION, InstrumentKind.ETF, {"ENERGY": 100}),
            (SECTOR, InstrumentKind.ETF, {"UNKNOWN": 100}),
            (REGION, InstrumentKind.ETF, {"JAPAN": 60, "AFRICA": 41}),
            (REGION, InstrumentKind.ETF, {"JAPAN": 60, "AFRICA": -1}),
            (REGION, InstrumentKind.ETF, {"JAPAN": "NaN"}),
            (REGION, InstrumentKind.STOCK, {"JAPAN": 60}),
            (REGION, InstrumentKind.STOCK, {"JAPAN": 60, "AFRICA": 40}),
        ],
    )
    def test_rejects_what_makes_no_sense(self, dimension, kind, weights):
        weights = {code: D(weight) for code, weight in weights.items()}

        with pytest.raises(InvalidInstrumentExposure):
            check_manual_weights(dimension, kind, weights)


def test_every_country_is_in_a_single_region():
    assert region_of("us") == US
    assert region_of("ES") == Region.EUROZONE
    assert region_of("CH") == Region.REST_OF_EUROPE
    assert region_of("PL") == Region.EMERGING_EUROPE
    assert region_of("TW") == Region.DEVELOPED_ASIA
    assert region_of("CN") == Region.EMERGING_ASIA
    assert region_of("XX") is region_of(None) is None


def test_the_app_tells_the_countries_each_region_really_has():
    app = Path(__file__).parents[3] / "frontend/app/src"
    shown = re.findall(
        r'(\w+):\s*"([A-Z]{2}(?: [A-Z]{2})+)"',
        (app / "components/exposure/RegionCountries.tsx").read_text(),
    )

    assert {region for region, _ in shown} == {region.value for region in Region} - {
        "UNITED_STATES",
        "CANADA",
        "UNITED_KINGDOM",
        "JAPAN",
    }
    for region, countries in shown:
        listed = countries.split()
        assert len(set(listed)) == len(listed)
        # the Netherlands Antilles are only in old ISINs, and named as Curaçao
        assert set(listed) == {
            country for country, of in _REGION_BY_COUNTRY.items() if of == region
        } - {"AN"}


def test_equity_is_no_region_nor_sector():
    for codes in EXPOSURE_CODES.values():
        assert "EQUITY" not in codes and {"CASH", "COMMODITY", "CRYPTO"} <= codes


def _stock(isin, ticker="", name="Stock", type=EquityType.STOCK, **extra):
    return StockDetail(
        **{
            "id": uuid4(),
            "name": name,
            "ticker": ticker,
            "isin": isin,
            "shares": D(1),
            "market_value": D(100),
            "currency": "EUR",
            "type": type,
            "initial_investment": D(100),
            **extra,
        }
    )


def _fund(isin, name="Fund", **extra):
    return FundDetail(
        **{
            "id": uuid4(),
            "name": name,
            "isin": isin,
            "market": None,
            "shares": D(1),
            "market_value": D(50),
            "currency": "USD",
            "type": FundType.MUTUAL_FUND,
            "initial_investment": D(50),
            **extra,
        }
    )


def _position(stocks=(), funds=()):
    entity = Entity(
        id=uuid4(),
        name="Entity",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )
    return GlobalPosition(
        id=uuid4(),
        entity=entity,
        products={
            ProductType.STOCK_ETF: StockInvestments(list(stocks)),
            ProductType.FUND: FundInvestments(list(funds)),
        },
    )


class TestHeldInstruments:
    def test_the_same_one_in_several_entities_is_one(self):
        [held] = held_instruments(
            [
                _position(
                    [_stock("IE00B4L5Y983", "MINE", "Typed", source=DataSource.MANUAL)]
                ),
                _position([_stock("ie00b4l5y983", "IWDA", "As a share")]),
                _position(
                    [
                        _stock(
                            "IE00B4L5Y983",
                            "EUNL",
                            "iShares World",
                            EquityType.ETF,
                            market_value=D(20),
                            currency="USD",
                            issuer="iShares",
                        )
                    ]
                ),
            ]
        )

        assert (held.key, held.kind) == ("IE00B4L5Y983", InstrumentKind.ETF)
        assert (held.name, held.ticker, held.issuer) == (
            "iShares World",
            "EUNL",
            "iShares",
        )
        assert sorted(held.values) == [(D(20), "USD"), (D(100), "EUR"), (D(100), "EUR")]

    def test_without_an_isin_it_is_followed_by_its_ticker_or_name(self):
        held = held_instruments(
            [_position([_stock("", "san"), _stock("", "", "Unlisted")], [_fund("")])]
        )

        assert [(h.key, h.code) for h in held] == [
            ("SAN", None),
            ("UNLISTED", None),
            ("FUND", None),
        ]

    def test_a_fund_keeps_what_its_entity_says_it_invests_in(self):
        [held] = held_instruments(
            [
                _position(
                    funds=[
                        _fund(
                            "N5396",
                            type=FundType.PENSION_FUND,
                            asset_type=AssetType.FIXED_INCOME,
                        )
                    ]
                )
            ]
        )

        assert (held.code, held.kind, held.asset_type) == (
            "N5396",
            InstrumentKind.PENSION_FUND,
            AssetType.FIXED_INCOME,
        )


class TestDistribute:
    def _holding(self, value, weights=None):
        return ExposureHolding(
            key="K",
            kind=InstrumentKind.ETF,
            name="Name",
            value=D(value),
            region=_exposure(weights) if weights else None,
        )

    def test_adds_up_what_each_holding_has_in_each_region(self):
        slices = distribute(
            [
                self._holding(300, {"UNITED_STATES": 60, "JAPAN": 30}),
                self._holding(100, {"JAPAN": 50, "CASH": 50}),
                self._holding(100),
            ],
            REGION,
        )

        assert [(s.code, float(s.value), float(s.percentage)) for s in slices] == [
            ("UNITED_STATES", 180, 36),
            ("JAPAN", 140, 28),
            ("CASH", 50, 10),
            (UNKNOWN, 130, 26),
        ]

    def test_is_empty_without_anything_of_value(self):
        assert distribute([], REGION) == distribute([self._holding(0)], REGION) == []
