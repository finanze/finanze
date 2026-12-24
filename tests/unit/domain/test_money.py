from datetime import date

import pytest

from domain.dezimal import Dezimal
from domain.manual_entry_options import ManualPurchase
from domain.money import (
    currency_precision,
    in_main_units,
    round_money,
    round_shares,
)

D = Dezimal


@pytest.mark.parametrize(
    "currency, places",
    [("EUR", 2), ("usd", 2), ("JPY", 0), ("KWD", 3), (None, 2), ("", 2)],
)
def test_precision_follows_the_currency_minor_unit(currency, places):
    assert currency_precision(currency) == places


@pytest.mark.parametrize(
    "value, currency, rounded",
    [
        ("499.9999944515", "EUR", "500.00"),
        ("1321.4100055485", "EUR", "1321.41"),
        ("0.005", "EUR", "0.01"),
        ("-0.005", "EUR", "-0.01"),
        ("1234.5", "JPY", "1235"),
        ("1.23456", "KWD", "1.235"),
    ],
)
def test_amounts_round_half_up_to_the_minor_unit(value, currency, rounded):
    result = round_money(D(value), currency)

    assert str(result) == rounded


@pytest.mark.parametrize(
    "amount, label, expected",
    [
        ("6841", "GBp", ("68.41", "GBP")),
        ("6841", "GBX", ("68.41", "GBP")),
        ("6841", "Gbx", ("68.41", "GBP")),
        ("108.79", "GBP", ("108.79", "GBP")),
        ("5250", "ZAc", ("52.5", "ZAR")),
        ("9900", "ILA", ("99", "ILS")),
        ("12.5", " usd ", ("12.5", "USD")),
    ],
)
def test_only_what_is_quoted_in_hundredths_is_divided(amount, label, expected):
    value, currency = in_main_units(D(amount), label)

    assert (value, currency) == (D(expected[0]), expected[1])


def test_a_listing_without_a_price_still_gets_its_currency():
    assert in_main_units(None, "GBX") == (None, "GBP")


def test_shares_keep_six_decimals():
    assert str(round_shares(D(500) / D("64.2821"))) == "7.778215"


def test_a_purchase_keeps_the_amount_typed():
    typed = ManualPurchase(
        date=date(2025, 3, 10),
        shares=D("7.778215"),
        price=D("64.2821"),
        amount=D(500),
    )
    worked_out = ManualPurchase(
        date=date(2025, 3, 10), shares=D("7.778215"), price=D("64.2821")
    )

    assert str(typed.amount_in("EUR")) == "500.00"
    assert str(worked_out.amount_in("EUR")) == "500.00"
    assert str(worked_out.amount_in("KWD")) == "500.000"
