from datetime import date

import pytest

from domain.dezimal import Dezimal
from domain.manual_lots import (
    LotTrade,
    build_lot_book,
    replay_lots,
    split_factor_from,
)
from domain.transactions import TxType

D = Dezimal


def buy(day, shares, amount, fees="0"):
    return LotTrade(TxType.BUY, day, D(shares), D(amount), D(fees))


def sell(day, shares, amount, fees="0"):
    return LotTrade(TxType.SELL, day, D(shares), D(amount), D(fees))


def lots(book):
    return [(lot.day, lot.shares, lot.cost) for lot in book.lots]


JAN = date(2025, 1, 10)
FEB = date(2025, 2, 10)
MAR = date(2025, 3, 10)


class TestBuildingTheBook:
    def test_purchases_that_explain_every_share(self):
        book = build_lot_book(
            D(120), D(5600), [buy(JAN, 80, 3600), buy(FEB, 40, 1990, fees=10)]
        )

        assert lots(book) == [(JAN, D(80), D(3600)), (FEB, D(40), D(2000))]
        assert book.unexplained_shares == 0
        assert book.explained_shares == D(120)
        assert book.shares == D(120)
        assert book.cost == D(5600)
        assert book.consistent
        assert not book.cost_mismatch

    def test_unexplained_shares_are_the_oldest_lot_at_the_cost_left(self):
        book = build_lot_book(D(120), D(6000), [buy(JAN, 80, 3600)])

        assert lots(book) == [(None, D(40), D(2400)), (JAN, D(80), D(3600))]
        assert book.unexplained_shares == D(40)
        assert book.unexplained_unit_cost == D(60)
        assert book.explained_shares == D(80)
        assert book.cost == D(6000)
        assert not book.unexplained_cost_estimated

    def test_sales_take_the_unexplained_shares_first(self):
        book = build_lot_book(
            D(100), D(5000), [buy(FEB, 50, 2500), sell(MAR, 30, 1800)]
        )

        assert lots(book) == [(None, D(50), D(2500)), (FEB, D(50), D(2500))]
        [sale] = book.sales
        assert sale.shares == D(30)
        assert sale.cost == D(1500)
        assert sale.gain == D(300)
        assert book.cost == D(5000)

    def test_an_unexplained_lot_sold_in_full_takes_the_average_cost(self):
        book = build_lot_book(D(50), D(2500), [sell(JAN, 30, 1800), buy(FEB, 50, 2500)])

        assert lots(book) == [(FEB, D(50), D(2500))]
        assert book.unexplained_shares == D(30)
        assert book.unexplained_cost_estimated
        assert book.sales[0].cost == D(1500)
        assert not book.cost_mismatch

    def test_shares_bought_before_a_split_count_in_todays_units(self):
        book = build_lot_book(
            D(20),
            D(1000),
            [buy(JAN, 10, 1000)],
            split_factor_from({FEB: D(2)}),
        )

        assert lots(book) == [(JAN, D(20), D(1000))]
        assert book.consistent

    def test_trades_adding_up_to_more_than_held_are_flagged(self):
        book = build_lot_book(D(50), D(2250), [buy(JAN, 80, 3600)])

        assert book.excess_shares == D(30)
        assert not book.consistent
        assert lots(book) == [(JAN, D(50), D(2250))]

    def test_a_sale_before_any_shares_is_flagged(self):
        book = build_lot_book(D(0), D(0), [sell(JAN, 10, 500), buy(FEB, 10, 450)])

        assert book.oversold_shares == D(10)
        assert not book.consistent

    def test_purchases_costing_more_than_the_holding_are_flagged(self):
        book = build_lot_book(D(100), D(4000), [buy(JAN, 100, 5000)])

        assert book.cost_mismatch
        assert book.cost == D(5000)

    def test_purchases_costing_less_than_the_holding_are_flagged_too(self):
        book = build_lot_book(D(100), D(5000), [buy(JAN, 100, 4500)])

        assert book.cost_mismatch
        assert book.cost == D(4500)

    def test_trades_of_the_same_day_keep_their_order(self):
        book = build_lot_book(D(0), D(0), [buy(JAN, 10, 500), sell(JAN, 10, 600)])

        assert book.oversold_shares == 0
        assert book.sales[0].gain == D(100)
        assert book.shares == 0


class TestPreviews:
    def test_a_sale_consumes_the_oldest_lots(self):
        book = build_lot_book(D(120), D(6000), [buy(JAN, 80, 3600)])

        outcome = book.preview_sale(D(60), D(3300), D(5))

        assert outcome.cost == D(3300)
        assert outcome.proceeds == D(3295)
        assert outcome.gain == D(-5)
        assert outcome.shares_left == D(60)
        assert outcome.cost_left == D(2700)
        # previews never change the book
        assert book.cost == D(6000)

    def test_selling_everything_leaves_nothing(self):
        book = build_lot_book(D(120), D(6000), [buy(JAN, 80, 3600)])

        outcome = book.preview_sale(D(120), D(7200))

        assert outcome.shares_left == 0
        assert outcome.cost_left == 0
        assert outcome.gain == D(1200)

    def test_cannot_sell_more_than_held(self):
        book = build_lot_book(D(10), D(500), [])

        with pytest.raises(ValueError):
            book.preview_sale(D(11), D(600))

    def test_a_purchase_adds_its_cost_and_fees(self):
        book = build_lot_book(D(100), D(5000), [])

        outcome = book.preview_purchase(D(20), D(1100), D(10))

        assert outcome.shares == D(120)
        assert outcome.cost == D(6110)
        assert outcome.average_price == D(6110) / D(120)


class TestReplay:
    def test_keeps_the_unexplained_lot_while_the_trades_change(self):
        before = build_lot_book(D(120), D(6000), [buy(JAN, 80, 3600)])

        after = replay_lots(
            before.unexplained_shares,
            before.unexplained_unit_cost,
            [buy(JAN, 80, 4000)],
        )

        assert after.shares == D(120)
        assert after.cost == D(6400)


def test_only_buys_and_sells_make_lots():
    with pytest.raises(ValueError):
        LotTrade(TxType.DIVIDEND, JAN, D(1), D(1))
