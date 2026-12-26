from datetime import date

import pytest

from domain.dezimal import Dezimal
from domain.dividends import (
    HeldShares,
    SharesCertainty,
    SharesHeld,
    dividend_tx_ref,
    dividends_dated,
    ex_date_of_ref,
    recorded_dividends,
    retention_rate,
)
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentSplit,
    changes_share_count,
    dividends_as_paid,
    without_repeated,
)
from domain.manual_holdings import HoldingHistory, HoldingRecord
from domain.manual_lots import LotTrade, split_factor_from
from domain.transactions import TxType

D = Dezimal


def _day(text):
    return date.fromisoformat(text)


def _history(*records, absent_since=None):
    return HoldingHistory(
        [HoldingRecord(_day(day), D(shares)) for day, shares in records],
        absent_since=_day(absent_since) if absent_since else None,
    )


def _trade(kind, day, shares):
    return LotTrade(kind, _day(day), D(shares), D(shares) * D(10))


def _buy(day, shares):
    return _trade(TxType.BUY, day, shares)


def _sell(day, shares):
    return _trade(TxType.SELL, day, shares)


def _known(shares):
    return SharesHeld(D(shares), SharesCertainty.KNOWN)


def _dividend(ex_date, amount="1", pay_date=None, currency="EUR"):
    return InstrumentDividend(
        ex_date=_day(ex_date),
        amount=D(amount),
        currency=currency,
        pay_date=_day(pay_date) if pay_date else None,
    )


class TestHeldShares:
    def test_after_the_first_save_they_are_the_ones_it_showed(self):
        held = HeldShares(_history(("2025-03-01", "100")), [])

        assert held.before(_day("2025-03-02")) == _known("100")
        assert held.before(_day("2026-01-01")) == _known("100")

    def test_before_the_first_save_nothing_is_known_without_purchases(self):
        held = HeldShares(_history(("2025-03-01", "100")), [])

        assert held.before(_day("2025-02-01")) is None
        # the save shows what there was when it was made, not that morning
        assert held.before(_day("2025-03-01")) is None

    def test_before_the_first_save_purchases_tell_it(self):
        held = HeldShares(
            _history(("2025-03-01", "100")),
            [_buy("2024-05-10", "60"), _buy("2024-11-20", "40")],
        )

        assert held.before(_day("2024-05-01")) == _known("0")
        # who buys on the ex-date is not paid
        assert held.before(_day("2024-05-10")) == _known("0")
        assert held.before(_day("2024-05-11")) == _known("60")
        assert held.before(_day("2025-01-01")) == _known("100")

    def test_purchases_of_only_some_shares_are_a_minimum(self):
        held = HeldShares(_history(("2025-03-01", "100")), [_buy("2024-05-10", "60")])

        assert held.before(_day("2024-04-01")) is None
        assert held.before(_day("2024-06-01")) == SharesHeld(
            D(60), SharesCertainty.PARTIAL_HISTORY
        )

    def test_rounded_purchases_still_explain_everything(self):
        held = HeldShares(
            _history(("2025-03-01", "100")),
            [_buy("2024-05-10", "33.33"), _buy("2024-06-10", "66.66")],
        )

        assert held.before(_day("2024-05-01")) == _known("0")

    def test_trades_from_an_earlier_time_it_was_held_are_left_out(self):
        held = HeldShares(
            _history(("2025-03-01", "10"), absent_since="2024-01-01"),
            [
                _buy("2022-01-01", "50"),
                _sell("2023-01-01", "50"),
                _buy("2025-02-01", "10"),
            ],
        )

        assert held.first_purchase == _day("2025-02-01")
        assert held.before(_day("2025-02-20")) == _known("10")

    def test_a_trade_counts_from_its_own_day_not_from_the_save(self):
        held = HeldShares(
            _history(("2025-03-01", "100"), ("2025-06-20", "150")),
            [_buy("2025-05-10", "50")],
        )

        assert held.before(_day("2025-05-10")) == _known("100")
        assert held.before(_day("2025-05-20")) == _known("150")

    def test_a_trade_a_save_did_not_show_yet_counts_once_another_does(self):
        held = HeldShares(
            _history(
                ("2025-03-01", "10"),
                ("2025-05-10", "10"),
                ("2025-05-12", "10"),
                ("2025-05-14", "15"),
            ),
            [_buy("2025-05-08", "5")],
        )

        assert held.before(_day("2025-05-08")) == _known("10")
        assert held.before(_day("2025-05-11")) == _known("15")

    def test_a_trade_no_save_shows_is_not_counted(self):
        held = HeldShares(
            _history(("2025-03-01", "10"), ("2025-06-01", "10")),
            [_buy("2025-05-08", "5")],
        )

        assert held.before(_day("2025-05-20")) == _known("10")

    def test_a_change_without_a_trade_is_uncertain_between_its_saves(self):
        held = HeldShares(_history(("2025-03-01", "100"), ("2025-06-01", "80")), [])

        assert held.before(_day("2025-03-02")) == _known("100")
        assert held.before(_day("2025-04-10")) == SharesHeld(
            D(100), SharesCertainty.CHANGED_BETWEEN_SAVES
        )
        assert held.before(_day("2025-06-01")) == SharesHeld(
            D(100), SharesCertainty.CHANGED_BETWEEN_SAVES
        )
        assert held.before(_day("2025-06-02")) == _known("80")

    def test_selling_leaves_fewer(self):
        held = HeldShares(
            _history(("2025-03-01", "100"), ("2025-04-01", "40")),
            [_sell("2025-04-01", "60")],
        )

        assert held.before(_day("2025-04-01")) == _known("100")
        assert held.before(_day("2025-04-02")) == _known("40")

    def test_they_are_the_shares_of_that_day_whatever_splits_came_later(self):
        factor = split_factor_from({_day("2024-06-01"): D(10)})
        held = HeldShares(
            _history(("2025-03-01", "100")), [_buy("2024-01-10", "10")], factor
        )

        assert held.before(_day("2024-03-01")) == _known("10")
        assert held.before(_day("2024-07-01")) == _known("100")

    def test_a_holding_without_saves_is_refused(self):
        with pytest.raises(ValueError):
            HeldShares(HoldingHistory([]), [])


class TestRecordedDividends:
    def test_one_paid_some_days_after_the_ex_date_is_the_same(self):
        dividends = [_dividend("2025-04-29"), _dividend("2025-10-30")]

        assert recorded_dividends(dividends, [_day("2025-05-02")]) == {
            _day("2025-04-29")
        }

    def test_one_recorded_long_after_is_another(self):
        assert recorded_dividends([_dividend("2025-04-29")], [_day("2025-09-01")]) == (
            set()
        )

    def test_some_take_long_to_be_paid(self):
        quarterly = [
            _dividend("2025-05-08"),
            _dividend("2025-08-07"),
            _dividend("2025-11-06"),
        ]

        assert recorded_dividends(
            quarterly, [_day("2025-06-20"), _day("2025-12-18")]
        ) == {_day("2025-05-08"), _day("2025-11-06")}
        assert recorded_dividends([_dividend("2025-03-28")], [_day("2025-06-27")]) == {
            _day("2025-03-28")
        }

    def test_one_noted_down_early_is_not_the_one_before(self):
        quarterly = [_dividend("2025-02-13"), _dividend("2025-05-15")]

        assert recorded_dividends(quarterly, [_day("2025-05-13")]) == {
            _day("2025-05-15")
        }

    def test_a_known_pay_date_reaches_further(self):
        late = _dividend("2025-04-29", pay_date="2025-07-01")

        assert recorded_dividends([late], [_day("2025-07-02")]) == {_day("2025-04-29")}

    def test_monthly_payments_go_to_the_month_they_are_of(self):
        monthly = [
            _dividend("2025-06-12"),
            _dividend("2025-07-10"),
            _dividend("2025-08-14"),
        ]

        # paid two days before the next ex-date
        assert recorded_dividends(monthly, [_day("2025-07-08")]) == {_day("2025-06-12")}
        assert recorded_dividends(
            monthly, [_day("2025-07-08"), _day("2025-08-05"), _day("2025-09-09")]
        ) == {dividend.ex_date for dividend in monthly}

    def test_a_missing_month_stays_missing(self):
        monthly = [
            _dividend("2025-01-31"),
            _dividend("2025-02-28"),
            _dividend("2025-03-31"),
        ]

        assert recorded_dividends(
            monthly, [_day("2025-02-14"), _day("2025-04-15")]
        ) == {
            _day("2025-01-31"),
            _day("2025-03-31"),
        }

    def test_two_lines_of_the_same_payment_are_one(self):
        monthly = [_dividend("2025-06-12"), _dividend("2025-07-10")]

        assert recorded_dividends(
            monthly, [_day("2025-07-11"), _day("2025-07-11")]
        ) == {_day("2025-07-10")}

    def test_a_source_can_move_an_ex_date(self):
        ordinary, special = _dividend("2025-04-29"), _dividend("2025-04-30")

        assert dividends_dated([ordinary], [_day("2025-04-28")]) == {ordinary.ex_date}
        assert dividends_dated([ordinary], [_day("2025-04-24")]) == set()
        # the one next to a dividend that is still there is another
        assert dividends_dated([ordinary, special], [ordinary.ex_date]) == {
            ordinary.ex_date
        }

    def test_the_ex_date_is_kept_in_the_reference(self):
        ref = dividend_tx_ref(_day("2025-04-29"), "abc")

        assert ex_date_of_ref(ref) == _day("2025-04-29")
        assert ex_date_of_ref("manual-trade-abc") is None
        assert ex_date_of_ref("manual-dividend-whatever") is None
        assert ex_date_of_ref(None) is None


class TestRetentionRate:
    @pytest.mark.parametrize(
        "amount, retentions, rate",
        [
            # 1.05 / 5.52 is 19.02 %, only because of the cents
            ("5.52", "1.05", "19"),
            ("100", "26.375", "26.375"),
            ("200", "31", "15.5"),
            ("10", "0", "0"),
            ("10", "-1", None),
            ("0", "1", None),
        ],
    )
    def test_is_told_without_the_noise_of_the_cents(self, amount, retentions, rate):
        result = retention_rate(D(amount), D(retentions), "EUR")

        assert result == (D(rate) if rate else None)

    def test_not_knowing_it_is_not_zero(self):
        assert retention_rate(D(10), None, "EUR") is None


class TestProviderSplits:
    @pytest.mark.parametrize("ratio", ["10", "2", "1.5", "0.8", "0.8888888888", "0.01"])
    def test_splits_change_the_share_count(self, ratio):
        assert changes_share_count(D(ratio))

    @pytest.mark.parametrize(
        "ratio",
        # spin-offs and rights of SAN, O, IBM, MMM, GE, T, PFE and MRK
        ["1.0435", "1.032", "1.046", "1.196", "1.04", "1.281", "1.253", "1.324"]
        + ["1.054", "1.048", "1", "0"],
    )
    def test_price_adjustments_do_not(self, ratio):
        assert not changes_share_count(D(ratio))

    def test_old_dividends_go_back_to_what_was_paid(self):
        splits = [
            InstrumentSplit(date=_day("2020-08-31"), ratio=D(4)),
            InstrumentSplit(date=_day("2021-11-04"), ratio=D("1.046")),
        ]

        paid = dividends_as_paid(
            [
                _dividend("2020-08-07", "0.196"),
                _dividend("2021-08-10", "1.567878"),
                _dividend("2022-02-10", "1.64"),
            ],
            splits,
        )

        assert [dividend.amount for dividend in paid] == [
            D("0.820064"),
            D("1.64"),
            D("1.64"),
        ]


class TestRepeatedDividends:
    def test_one_listed_again_days_later_is_left_out(self):
        listed = [
            _dividend("2025-02-06", "0.10"),
            _dividend("2025-05-01", "0.11"),
            _dividend("2025-05-08", "0.1101"),
            _dividend("2025-08-07", "0.12"),
        ]

        assert [dividend.ex_date for dividend in without_repeated(listed)] == [
            _day("2025-02-06"),
            _day("2025-05-01"),
            _day("2025-08-07"),
        ]

    def test_weekly_payments_of_the_same_amount_stay(self):
        weekly = [_dividend(f"2025-05-{day:02}", "0.1") for day in (1, 8, 15, 22)]

        assert without_repeated(weekly) == weekly

    def test_a_special_one_near_the_ordinary_stays(self):
        listed = [
            _dividend("2025-02-06", "0.10"),
            _dividend("2025-05-01", "0.10"),
            _dividend("2025-05-08", "0.50"),
        ]

        assert without_repeated(listed) == listed
