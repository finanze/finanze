from datetime import date

from domain.dezimal import Dezimal
from domain.exchange_rate import (
    CurrencyConverter,
    HistoricExchangeRates,
    HistoricExchangeRateSeries,
)

CURRENT = {"EUR": {"USD": Dezimal("1.10")}, "USD": {"EUR": Dezimal("0.90")}}

HISTORIC = HistoricExchangeRates(
    series={
        "USD": HistoricExchangeRateSeries(
            days=(date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)),
            units_per_eur=(Dezimal("1.25"), Dezimal("1.00"), Dezimal("2.00")),
        ),
        "GBP": HistoricExchangeRateSeries(
            days=(date(2025, 1, 2),),
            units_per_eur=(Dezimal("0.80"),),
        ),
    }
)


def test_same_currency_is_returned_untouched():
    converter = CurrencyConverter(CURRENT, HISTORIC)

    assert converter.convert(Dezimal(10), "eur", "EUR", date(2025, 1, 2)) == 10
    assert converter.convert(Dezimal(10), None, "EUR", date(2025, 1, 2)) == 10
    assert converter.current_rate_fallbacks == set()


def test_uses_rate_of_the_day():
    converter = CurrencyConverter(CURRENT, HISTORIC)

    assert converter.convert(Dezimal(125), "USD", "EUR", date(2025, 1, 2)) == 100
    assert converter.convert(Dezimal(125), "USD", "EUR", date(2025, 1, 3)) == 125
    assert converter.convert(Dezimal(100), "EUR", "USD", date(2025, 1, 6)) == 200
    assert converter.current_rate_fallbacks == set()


def test_weekend_uses_previous_published_rate():
    converter = CurrencyConverter(CURRENT, HISTORIC)

    assert converter.convert(Dezimal(100), "USD", "EUR", date(2025, 1, 5)) == 100


def test_cross_rate_through_euro():
    converter = CurrencyConverter(CURRENT, HISTORIC)

    assert converter.convert(Dezimal(80), "GBP", "USD", date(2025, 1, 2)) == 125


def test_falls_back_to_current_rate_and_records_it():
    converter = CurrencyConverter(CURRENT, HISTORIC)

    before_series = converter.convert(Dezimal(110), "USD", "EUR", date(2024, 12, 31))
    too_stale = converter.convert(Dezimal(110), "USD", "EUR", date(2025, 1, 20))

    assert before_series == Dezimal(100)
    assert too_stale == Dezimal(100)
    assert converter.current_rate_fallbacks == {"USD"}


def test_currency_without_history_falls_back():
    converter = CurrencyConverter({"EUR": {"CHF": Dezimal("0.5")}}, HISTORIC)

    assert converter.convert(Dezimal(1), "CHF", "EUR", date(2025, 1, 2)) == 2
    assert converter.current_rate_fallbacks == {"CHF"}


def test_without_historic_every_dated_conversion_is_a_fallback():
    converter = CurrencyConverter(CURRENT)

    assert converter.convert(Dezimal(110), "USD", "EUR", date(2025, 1, 2)) == 100
    assert converter.current_rate_fallbacks == {"USD"}


def test_undated_conversion_is_not_a_fallback():
    converter = CurrencyConverter(CURRENT)

    assert converter.convert(Dezimal(110), "USD", "EUR") == 100
    assert converter.current_rate_fallbacks == set()


def test_missing_or_zero_rate_returns_none():
    converter = CurrencyConverter({"EUR": {"JPY": Dezimal(0)}})

    assert converter.convert(Dezimal(1), "JPY", "EUR", date(2025, 1, 2)) is None
    assert converter.convert(Dezimal(1), "ARS", "EUR", date(2025, 1, 2)) is None
    assert converter.current_rate_fallbacks == set()


def test_version_reflects_loaded_series():
    assert HISTORIC.version() == "GBP:2025-01-02,USD:2025-01-06"
    assert HistoricExchangeRates().version() == ""


def _series(*days, ended=False):
    return HistoricExchangeRateSeries(
        days=days, units_per_eur=tuple(Dezimal(1) for _ in days), ended=ended
    )


def test_series_settles_until_the_next_publication_day():
    # Friday: the weekend lookups already resolve to it
    assert _series(date(2025, 1, 3)).settled_until == date(2025, 1, 5)
    # Wednesday: Thursday's rate is still pending
    assert _series(date(2025, 1, 1)).settled_until == date(2025, 1, 1)


def test_ended_or_empty_series_never_holds_back():
    assert _series(date(2025, 1, 1), ended=True).settled_until is None
    assert _series().settled_until is None


def test_settled_until_is_the_earliest_pending_series():
    rates = HistoricExchangeRates(
        series={
            "USD": _series(date(2025, 1, 3)),
            "GBP": _series(date(2025, 1, 1)),
            "RUB": _series(date(2022, 3, 1), ended=True),
        }
    )

    assert rates.settled_until({"USD", "GBP", "RUB"}) == date(2025, 1, 1)
    assert rates.settled_until({"usd"}) == date(2025, 1, 5)
    assert rates.settled_until({"RUB", "JPY"}) is None
