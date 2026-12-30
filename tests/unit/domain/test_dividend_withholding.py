from datetime import date
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.dividend_withholding import (
    ANY_COUNTRY,
    DividendPayer,
    DividendWithholdingRules,
    PayerKind,
    WithholdingEstimate,
    WithholdingRule,
)

D = Dezimal
BROKER, FOREIGN_BROKER, OWN = uuid4(), uuid4(), uuid4()
DAY = date(2025, 6, 2)
US_SHARE = DividendPayer("US0378331005", PayerKind.STOCK, "Apple Inc.", "AAPL")


def _rule(country, rate, **extra):
    return WithholdingRule(country, D(rate) if rate is not None else None, **extra)


def _rules(**extra):
    return DividendWithholdingRules(
        **{
            "checked_on": date(2025, 1, 1),
            "origin": [
                _rule("US", "15"),
                _rule("ES", "19"),
                _rule("FR", "30", until=date(2017, 12, 31)),
                _rule("FR", "25", since=date(2022, 1, 1)),
                _rule("IE", "25", kind=PayerKind.STOCK),
                _rule("IE", "0", kind=PayerKind.FUND),
                _rule("CH", "35"),
            ],
            "origin_at_entity": [],
            "issuers": [],
            "residence": [
                _rule("ES", "0"),
                _rule("ES", "19"),
                _rule("ES", "19", entity_id=BROKER),
                _rule("ES", "0", entity_id=FOREIGN_BROKER),
                _rule("PT", "0", entity_id=FOREIGN_BROKER),
            ],
            **extra,
        }
    )


def _share(country, **extra):
    return DividendPayer(f"{country}0000000001", PayerKind.STOCK, **extra)


def _rates(rules, payer, residence="ES", entity_id=BROKER, day=DAY):
    return [
        estimate.rate for estimate in rules.estimates(residence, entity_id, payer, day)
    ]


class TestEstimates:
    def test_the_entity_withholds_from_what_the_country_of_the_issuer_left(self):
        assert _rates(_rules(), US_SHARE) == [D("31.15")]
        assert _rates(_rules(), US_SHARE, entity_id=FOREIGN_BROKER) == [D(15)]

    def test_an_issuer_of_the_country_of_the_user_is_taxed_once(self):
        (estimate,) = _rules().estimates("ES", BROKER, _share("ES"), DAY)

        assert (estimate.rate, estimate.residence) == (D(19), None)
        assert _rates(_rules(), _share("ES"), entity_id=OWN) == [D(19)]

    def test_only_the_user_knows_what_an_entity_of_their_own_does(self):
        assert _rates(_rules(), US_SHARE, entity_id=OWN) == [D(15), D("31.15")]

    def test_nothing_is_assumed_of_a_residence_without_rules(self):
        # the ones of an entity are never completed with those of the rest
        assert _rates(_rules(), US_SHARE, residence="PT") == []
        assert _rates(_rules(), US_SHARE, "PT", FOREIGN_BROKER) == [D(15)]
        assert _rates(_rules(), US_SHARE, "DE", OWN) == []

    def test_the_rate_is_the_one_of_that_day(self):
        french = _share("FR")

        assert _rates(_rules(), french, "ES", FOREIGN_BROKER, date(2017, 12, 31)) == [
            D(30)
        ]
        assert _rates(_rules(), french, "ES", FOREIGN_BROKER, date(2022, 1, 1)) == [
            D(25)
        ]
        assert _rates(_rules(), french, "ES", FOREIGN_BROKER, date(2020, 1, 1)) == []

    def test_funds_are_not_taxed_as_the_shares_of_their_country(self):
        fund = DividendPayer("IE0000000001", PayerKind.FUND)

        assert _rates(_rules(), fund) == [D(19)]
        assert _rates(_rules(), _share("IE")) == [D("39.25")]

    def test_an_unknown_country(self):
        assert _rates(_rules(), _share("AU")) == []

    def test_what_an_entity_does_goes_before_what_is_usual(self):
        rules = _rules(
            origin_at_entity=[
                _rule("US", "30", entity_id=BROKER),
                _rule("FR", "12.8", entity_id=BROKER),
                _rule("FR", "25", entity_id=BROKER),
                _rule(ANY_COUNTRY, None, entity_id=BROKER),
            ]
        )

        assert _rates(rules, US_SHARE) == [D("43.3")]
        assert _rates(rules, _share("FR")) == [D("29.368"), D("39.25")]
        # the rest of countries are known not to be known there
        assert _rates(rules, _share("CH")) == []
        assert _rates(rules, _share("CH"), entity_id=FOREIGN_BROKER) == [D(35)]

    def test_an_issuer_taxed_elsewhere_goes_before_everything(self):
        payer = _share("IE")
        rules = _rules(
            issuers=[_rule("GB", "0", isin=payer.isin)],
            origin_at_entity=[_rule("IE", "25", entity_id=BROKER)],
        )

        assert _rates(rules, payer) == [D(19)]
        assert _rates(_rules(issuers=[_rule("IT", None, isin=payer.isin)]), payer) == []


class TestTaxedApart:
    @pytest.mark.parametrize(
        "payer",
        [
            _share("US", name="Alibaba Group Holding ADR"),
            _share("US", name="Taiwan Semiconductor (ADRs)"),
            _share("US", name="AstraZeneca PLC ADS"),
            _share("US", name="Samsung Electronics GDR"),
            _share("US", name="Example Office REIT"),
            _share("US", name="Energy Transfer LP"),
            _share("US", name="Enterprise Products Partners L.P."),
            _share("CA", ticker="REI.UN"),
            _share("CA", ticker="REI-UN.TO"),
        ],
    )
    def test_nothing_is_expected_from_them(self, payer):
        assert _rates(_rules(), payer) == []

    @pytest.mark.parametrize(
        "payer",
        [
            _share("US", name="Adrenalina Inc."),
            _share("US", name="LPL Financial Holdings"),
            _share("US", ticker="UN"),
            # funds of those shares are taxed as any other fund
            DividendPayer("US0000000001", PayerKind.FUND, "Global REIT ETF"),
        ],
    )
    def test_similar_names_are_not(self, payer):
        assert not payer.taxed_apart and not payer.looks_a_receipt

    def test_neither_from_the_depositary_receipts_known_by_their_isin(self):
        receipt = _share("US", name="Taiwan Semiconductor")
        fund = DividendPayer(receipt.isin, PayerKind.FUND)
        rules = _rules(depositary_receipts={receipt.isin: None})

        assert _rates(rules, receipt) == []
        assert not rules.taxed_as_its_country(receipt)
        assert _rates(rules, US_SHARE) == [D("31.15")]
        assert rules.taxed_as_its_country(US_SHARE)
        assert _rates(rules, fund) == [D("31.15")]


class TestDepositaryReceipts:
    RECEIPT = _share("US", name="Example SA ADR")

    def _rates_behind(self, isin, receipt=RECEIPT, **extra):
        rules = _rules(depositary_receipts={receipt.isin: isin}, **extra)
        return _rates(rules, receipt)

    def test_are_taxed_by_the_country_of_the_share_behind_them(self):
        # 35 of Switzerland, and 19 of what is left
        assert self._rates_behind("CH0000000001") == [D("47.35")]

    def test_what_an_entity_does_with_the_share_itself_does_not_count(self):
        at_entity = [_rule("CH", "15", entity_id=BROKER)]

        assert self._rates_behind("CH0000000001", origin_at_entity=at_entity) == [
            D("47.35")
        ]

    def test_follow_the_share_when_it_is_not_taxed_where_its_isin_says(self):
        issuers = [_rule("GB", "0", isin="IE0000000001")]

        assert self._rates_behind("IE0000000001", issuers=issuers) == [D(19)]

    @pytest.mark.parametrize("country", ["TW", "ES"])
    def test_nothing_is_expected_without_a_rule_or_from_the_own_country(self, country):
        assert self._rates_behind(f"{country}0000000001") == []

    def test_a_property_company_is_still_taxed_apart(self):
        receipt = _share("US", name="Example REIT ADR")

        assert self._rates_behind("CH0000000001", receipt) == []

    def test_do_not_tell_about_the_rest_of_their_country(self):
        rules = _rules(depositary_receipts={self.RECEIPT.isin: "CH0000000001"})

        assert not rules.taxed_as_its_country(self.RECEIPT)


class TestWithheld:
    def _estimate(self, origin, residence):
        return WithholdingEstimate(
            _rule("US", origin),
            _rule("ES", residence) if residence is not None else None,
            DAY,
        )

    def test_each_tax_is_rounded_as_it_is_withheld(self):
        estimate = self._estimate("15", "19")

        # 1.50 and then 1.61 of the 8.47 left
        assert estimate.withheld_from(D("9.97"), "EUR") == D("3.11")
        assert estimate.withheld_from(D(997), "JPY") == D(311)
        assert self._estimate("19", None).withheld_from(D("9.97"), "EUR") == D("1.89")

    @pytest.mark.parametrize(
        "withheld, explained",
        [
            ("311.50", True),
            # each part was exchanged on its own
            ("312.40", True),
            ("150", False),
            ("0", False),
            ("313", False),
        ],
    )
    def test_tells_whether_it_is_what_was_withheld(self, withheld, explained):
        estimate = self._estimate("15", "19")

        assert estimate.explains(D(1000), D(withheld), "EUR") is explained

    def test_the_cents_of_a_small_one_do_not_matter(self):
        estimate = self._estimate("15", "19")

        assert estimate.explains(D("0.15"), D("0.04"), "EUR")
        assert not estimate.explains(D("0.15"), D("0.02"), "EUR")
