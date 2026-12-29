from datetime import date
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from domain import native_entities
from domain.dezimal import Dezimal
from domain.dividend_withholding import (
    ANY_COUNTRY,
    DividendPayer,
    PayerKind,
    WithholdingEvidence,
    WithholdingNote,
)
from domain.native_entities import (
    DEGIRO,
    F24,
    IBKR,
    ING,
    MY_INVESTOR,
    TRADE_REPUBLIC,
    UNICAJA,
)
from domain.native_entity import NativeFinancialEntity
from infrastructure.tax.bundled_dividend_withholding_rules import (
    BundledDividendWithholdingRules,
    read_dividend_withholding_rules,
)
from infrastructure.tax.dividend_withholding_data import RULES

TSMC = "US8740391003"

D = Dezimal
DAY = date(2026, 12, 1)
NOBODY = uuid4()
CAJAMAR = native_entities.CAJAMAR
TRADING212 = native_entities.TRADING212

ISINS = {
    "US": "US0378331005",
    "DE": "DE0007164600",
    "FR": "FR0000120271",
    "GB": "GB00BP6MXD84",
    "CH": "CH0038863350",
    "ES": "ES0113900J37",
}


@pytest.fixture
def rules():
    return read_dividend_withholding_rules(RULES)


def _rates(rules, isin, entity_id, residence="ES", day=DAY, kind=PayerKind.STOCK):
    payer = DividendPayer(ISINS.get(isin, isin), kind)
    return [
        str(estimate.rate)
        for estimate in rules.estimates(residence, entity_id, payer, day)
    ]


def _same(rates, expected):
    return [D(rate) for rate in rates] == [D(rate) for rate in expected]


class TestSpain:
    @pytest.mark.parametrize("entity", [MY_INVESTOR, ING, UNICAJA, CAJAMAR])
    def test_banks_withhold_for_spain_too(self, rules, entity):
        for country, rate in {
            "US": "31.15",
            "DE": "40.36375",
            "FR": "39.25",
            "GB": "19",
            "CH": "47.35",
            "ES": "19",
        }.items():
            assert _same(_rates(rules, country, entity.id), [rate]), country
        etf = _rates(rules, "IE00B3RBWM25", entity.id, kind=PayerKind.FUND)
        assert _same(etf, ["19"])

    def test_trade_republic_withholds_since_it_has_a_branch(self, rules):
        def rates(country, day=DAY):
            return _rates(rules, country, TRADE_REPUBLIC.id, day=day)

        assert _same(rates("US"), ["31.15"])
        assert _same(rates("US", date(2025, 6, 5)), ["31.15"])
        assert _same(rates("US", date(2025, 6, 4)), ["15"])
        assert _same(rates("DE"), ["40.36375"])
        assert _same(rates("FR"), ["29.368", "39.25"])
        assert rates("CH") == []

    @pytest.mark.parametrize("entity", [DEGIRO, IBKR, TRADING212])
    def test_foreign_brokers_leave_it_to_the_user(self, rules, entity):
        for country, rate in {
            "US": "15",
            "DE": "26.375",
            "FR": "25",
            "GB": "0",
            "CH": "35",
            "ES": "19",
        }.items():
            assert _same(_rates(rules, country, entity.id), [rate]), country

    def test_freedom24_only_where_it_is_known(self, rules):
        assert _same(_rates(rules, "US", F24.id), ["15"])
        assert _same(_rates(rules, "GB", F24.id), ["0"])
        for country in ("DE", "FR", "CH"):
            assert _rates(rules, country, F24.id) == []

    def test_an_entity_created_by_hand_may_do_either(self, rules):
        assert _same(_rates(rules, "US", NOBODY), ["15", "31.15"])
        assert _same(_rates(rules, "GB", NOBODY), ["0", "19"])
        assert _same(_rates(rules, "ES", NOBODY), ["19"])


class TestIssuerCountries:
    @pytest.mark.parametrize(
        "country, rates",
        [
            ("AT", {2016: "27.5", 2026: "27.5"}),
            ("BE", {2016: "27", 2017: "30", 2026: "30"}),
            ("BR", {2016: "0", 2025: "0", 2026: "10"}),
            ("CA", {2016: "25", 2026: "25"}),
            ("CH", {2016: "35", 2026: "35"}),
            ("CN", {2016: "10", 2026: "10"}),
            ("DE", {2016: "26.375", 2026: "26.375"}),
            ("DK", {2016: "27", 2026: "27"}),
            ("ES", {2016: "19", 2026: "19"}),
            ("FI", {2021: None, 2022: "35", 2026: "35"}),
            (
                "FR",
                {2016: "30", 2019: "30", 2020: "28", 2021: "26.5", 2022: "25"},
            ),
            ("GB", {2016: "0", 2026: "0"}),
            ("HK", {2016: "0", 2026: "0"}),
            ("IE", {2016: "20", 2019: "20", 2020: "25", 2026: "25"}),
            ("IL", {2016: "25", 2026: "25"}),
            ("IT", {2016: "26", 2026: "26"}),
            ("JP", {2016: "15.315", 2026: "15.315"}),
            ("KR", {2016: "22", 2026: "22"}),
            ("LU", {2016: "15", 2026: "15"}),
            ("NL", {2016: "15", 2026: "15"}),
            ("NO", {2016: "25", 2026: "25"}),
            ("SE", {2016: "30", 2026: "30"}),
            ("TW", {2017: None, 2018: "21", 2026: "21"}),
            ("US", {2015: None, 2016: "15", 2026: "15"}),
            ("ZA", {2019: None, 2020: "20", 2026: "20"}),
        ],
    )
    def test_what_each_one_withheld_each_year(self, rules, country, rates):
        isin = f"{country}0000000001"
        for year, rate in rates.items():
            for day in (date(year, 1, 1), date(year, 12, 31)):
                # of the ways it may be, the one in which only the issuer does
                origin = _rates(rules, isin, NOBODY, day=day)[:1]
                assert _same(origin, [rate] if rate else []), day

    @pytest.mark.parametrize(
        "entity, expected",
        [
            (DEGIRO, {"PT": "35", "BE": "30", "IE": "25", "CA": "25", "FI": "35"}),
            (IBKR, {"CA": "15", "JP": "15.315", "NL": "15", "IE": "25"}),
            (TRADING212, {"PT": "35", "CA": "15", "CN": "10", "KR": "22"}),
        ],
    )
    def test_what_only_happens_at_an_entity(self, rules, entity, expected):
        for country, rate in expected.items():
            rates = _rates(rules, f"{country}0000000001", entity.id)
            assert _same(rates, [rate]), country


class TestOtherResidences:
    @pytest.mark.parametrize(
        "entity, residences",
        [
            (DEGIRO, {"ES", "PT", "FR", "IT", "DE", "BE", "IE"}),
            (IBKR, {"ES", "IT", "DE", "FR", "PT", "AT", "BE", "LU"}),
            (TRADING212, {"ES", "PT", "FR", "AT", "IE", "LU", "IT"}),
            (F24, {"ES", "DE", "AT", "IT", "PT", "FR", "IE", "LU", "BE"}),
        ],
    )
    def test_brokers_that_only_pass_on_the_tax_of_the_issuer(
        self, rules, entity, residences
    ):
        estimated = {
            country
            for country in ("ES", "PT", "FR", "IT", "DE", "AT", "BE", "IE", "LU", "NL")
            if _same(_rates(rules, "US", entity.id, country), ["15"])
        }

        assert estimated == residences

    @pytest.mark.parametrize("entity", [MY_INVESTOR, ING, TRADE_REPUBLIC])
    def test_the_rest_say_nothing(self, rules, entity):
        for residence in ("PT", "DE", "FR"):
            assert _rates(rules, "US", entity.id, residence) == []
        assert _rates(rules, "US", NOBODY, "PT") == []


class TestIssuers:
    @pytest.mark.parametrize(
        "isin, rates",
        [
            # Linde, Royal Caribbean and LyondellBasell are not taxed there
            ("IE000S9YS762", ["0"]),
            ("LR0008862868", ["0"]),
            ("NL0009434992", ["0"]),
            # Zegna, which is taxed in Italy
            ("NL0015000PB5", ["26"]),
            # Ferrari and CNH, which cannot be told
            ("NL0011585146", []),
            ("NL0010545661", []),
        ],
    )
    def test_taxed_elsewhere(self, rules, isin, rates):
        assert _same(_rates(rules, isin, DEGIRO.id), rates)

    @pytest.mark.parametrize("country", ["PT", "AU", "PA", "LR"])
    def test_countries_nobody_could_confirm(self, rules, country):
        assert _rates(rules, f"{country}0000000001", NOBODY) == []


class TestData:
    def _items(self):
        return [
            item
            for section in ("origin", "origin_at_entity", "issuers", "residence")
            for item in RULES[section]
        ]

    def test_every_rate_is_one(self, rules):
        for rule in rules.origin + rules.origin_at_entity + rules.issuers:
            assert rule.rate is None or 0 <= rule.rate <= 35
        for rule in rules.residence:
            assert rule.rate in (D(0), D(19))

    def test_everything_said_has_where_it_was_read(self, rules):
        for rule in (
            rules.origin + rules.origin_at_entity + rules.issuers + rules.residence
        ):
            if rule.source is None:
                assert rule.rate is None or (
                    rule.evidence == WithholdingEvidence.USUAL
                ), rule
            else:
                assert urlsplit(rule.source).scheme == "https", rule

    def test_only_of_countries_and_supported_entities(self, rules):
        supported = {
            entity.id
            for entity in vars(native_entities).values()
            if isinstance(entity, NativeFinancialEntity)
        }

        for rule in (
            rules.origin + rules.origin_at_entity + rules.issuers + rules.residence
        ):
            assert rule.country == ANY_COUNTRY or (
                len(rule.country) == 2 and rule.country.isupper()
            )
            assert rule.entity_id is None or rule.entity_id in supported
            assert not (rule.since and rule.until) or rule.since <= rule.until
        assert all(rule.isin and len(rule.isin) == 12 for rule in rules.issuers)
        assert all(rule.entity_id for rule in rules.origin_at_entity)

    def test_a_country_has_one_rate_a_day(self, rules):
        days = {
            day
            for rule in rules.origin
            for day in (rule.since, rule.until)
            if day is not None
        } | {DAY}

        for kind in PayerKind:
            for country in {rule.country for rule in rules.origin}:
                for day in days:
                    payer = DividendPayer(f"{country}0000000001", kind)
                    assert len(rules.estimates("ES", DEGIRO.id, payer, day)) <= 1

    def test_only_uses_what_a_json_file_can_hold(self):
        def plain(value):
            if isinstance(value, dict):
                return all(
                    isinstance(key, str) and plain(item) for key, item in value.items()
                )
            if isinstance(value, list):
                return all(plain(item) for item in value)
            return value is None or isinstance(value, (str, int))

        assert plain(RULES)

    def test_notes_go_where_they_matter(self, rules):
        assert {
            rule.country
            for rule in rules.origin + rules.origin_at_entity
            if rule.note == WithholdingNote.W8BEN
        } == {"US"}
        assert {
            rule.entity_id
            for rule in rules.residence
            if rule.note == WithholdingNote.LOCAL_IBAN
        } == {TRADE_REPUBLIC.id}


@pytest.mark.asyncio
async def test_they_come_with_the_depositary_receipts_known_by_then():
    receipts = MagicMock()
    receipts.get_isins = AsyncMock(side_effect=[frozenset(), frozenset({TSMC})])
    bundled = BundledDividendWithholdingRules(receipts)

    before, after = await bundled.get(), await bundled.get()

    assert before == read_dividend_withholding_rules(RULES)
    assert before.depositary_receipts == frozenset()
    assert after.depositary_receipts == {TSMC}
    assert after.origin == before.origin
