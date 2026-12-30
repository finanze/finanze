from datetime import date

from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.trade_matching import (
    dated_legs,
    PendingLeg,
    exact_legs,
    match_legs,
    quantity_slack,
    quantity_tolerance,
)
from domain.transactions import TxType

D = Dezimal


def leg(quantity, day, cash=None, kind=TxType.BUY):
    return PendingLeg(D(quantity), date(2025, 3, day), kind, D(cash) if cash else None)


class TestExactLegs:
    def test_a_later_trade_explains_the_move_and_leaves_the_older_waiting(self):
        legs = [leg("10", 14, "500"), leg("20", 19, "1100")]

        assert match_legs(legs, D(20)) == ({1}, D(0))

    def test_of_two_equal_trades_the_older_is_the_one_shown(self):
        legs = [leg("20", 19, "1100"), leg("20", 14, "1000")]

        assert exact_legs(legs, D(20)) == {1}

    def test_finds_a_combination_the_quick_choice_misses(self):
        legs = [leg("20", 1, "1"), leg("15", 2, "2"), leg("15", 3, "3")]

        assert match_legs(legs, D(30))[0] == {1, 2}

    def test_the_fewest_legs_win(self):
        legs = [leg("10", 1, "1"), leg("10", 2, "2"), leg("20", 9, "3")]

        assert exact_legs(legs, D(20)) == {2}

    def test_signs_count(self):
        legs = [leg("-10", 14, "600", TxType.SELL), leg("20", 19, "1100")]

        assert match_legs(legs, D(20)) == ({1}, D(0))
        assert match_legs(legs, D(10)) == ({0, 1}, D(0))

    def test_a_move_of_nothing_is_not_searched(self):
        assert exact_legs([leg("10", 1), leg("-10", 2)], D(0)) is None


class TestQuickChoice:
    def test_equal_trades_that_cannot_both_fit_wait_without_the_search(self):
        legs = [leg("5", 1, "500"), leg("5", 2, "520")]

        assert match_legs(legs, D(5), exact=False) == (set(), D(5))

    def test_takes_the_largest_legs_that_fit(self):
        legs = [leg("20", 1, "1"), leg("15", 2, "2"), leg("15", 3, "3")]

        assert match_legs(legs, D(30), exact=False) == ({0}, D(10))


class TestRoomForRounding:
    def test_shares_keep_a_fixed_room_and_coins_do_not(self):
        shares = quantity_slack(ProductType.STOCK_ETF)
        coins = quantity_slack(ProductType.CRYPTO)

        assert quantity_tolerance(D("0.01"), shares) > D("0.02")
        # 0.02 of a bitcoin is worth hundreds
        assert quantity_tolerance(D("0.01"), coins) < D("0.00021")

    def test_a_small_purchase_of_a_coin_is_not_taken_for_twice_as_much(self):
        coins = quantity_slack(ProductType.CRYPTO)
        legs = [leg("0.01", 1, "400"), leg("0.01", 2, "400")]

        assert exact_legs(legs, D("0.01"), coins) == {0}
        assert exact_legs(legs, D("0.02"), coins) == {0, 1}
        assert exact_legs(legs, D("0.015"), coins) is None

    def test_the_last_decimals_of_a_coin_do_not_matter(self):
        coins = quantity_slack(ProductType.CRYPTO)

        assert exact_legs([leg("0.01", 1)], D("0.00999999"), coins) == {0}


class TestDatedLegs:
    @staticmethod
    def _dated(quantities, late, move):
        return [Dezimal(q) for q in quantities][
            dated_legs([Dezimal(q) for q in quantities], late, Dezimal(move))
        ]

    def test_trades_that_add_up_to_the_move_are_told(self):
        assert self._dated(["10", "-4"], 0, "6") == [Dezimal(10), Dezimal(-4)]

    def test_trades_that_do_not_add_up_are_not(self):
        assert self._dated(["10"], 0, "9") == []
        assert self._dated(["10"], 0, "-10") == []

    def test_a_holding_that_did_not_move_tells_nothing(self):
        assert self._dated(["10", "-10"], 0, "0") == []

    def test_a_trade_the_later_save_does_not_show_is_left_out(self):
        assert self._dated(["10", "3"], 0, "10") == [Dezimal(10)]

    def test_a_trade_made_by_the_earlier_save_counts_only_if_missing_from_it(self):
        assert self._dated(["5", "10"], 1, "10") == [Dezimal(10)]
        assert self._dated(["5", "10"], 1, "15") == [Dezimal(5), Dezimal(10)]

    def test_only_the_latest_of_the_ones_made_by_the_earlier_save_are_added(self):
        assert self._dated(["7", "5", "10"], 2, "15") == [Dezimal(5), Dezimal(10)]

    def test_there_is_only_room_for_rounding(self):
        assert self._dated(["100"], 0, "100.05") == [Dezimal(100)]
        assert self._dated(["100"], 0, "101") == []
