from datetime import date

import pytest

from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    HoldingHistory,
    HoldingRecord,
    InvalidManualTrade,
    InvalidManualTradeReason,
    PurchaseWindow,
    check_history_purchases,
    check_new_holding_purchases,
    check_reconciles,
    check_trade_day,
    holding_asset_key,
    purchase_windows,
    unconfirmed_trades,
)
from domain.manual_lots import LotTrade, split_factor_from
from domain.transactions import TxType

D = Dezimal
TODAY = date(2025, 6, 1)


def history(*records):
    return HoldingHistory.from_records(
        HoldingRecord(date.fromisoformat(day), D(shares)) for day, shares in records
    )


def purchase(day, shares, price="10"):
    return ManualPurchase(
        date=date.fromisoformat(day), shares=D(shares), price=D(price)
    )


def reason(call):
    with pytest.raises(InvalidManualTrade) as error:
        call()
    return error.value.reason, error.value.day


class TestAssetKey:
    def test_stocks_follow_isin_then_ticker_then_name(self):
        assert holding_asset_key(ProductType.STOCK_ETF, "IE00X", "X", "N") == "IE00X"
        assert holding_asset_key(ProductType.STOCK_ETF, " ", "MSFT", "N") == "MSFT"
        assert holding_asset_key(ProductType.STOCK_ETF, "", "", "Name") == "Name"

    def test_funds_ignore_the_ticker(self):
        assert holding_asset_key(ProductType.FUND, "", "T", "Fund") == "Fund"


class TestHistory:
    def test_keeps_the_saves_since_the_holding_was_last_added(self):
        held = history(
            ("2025-01-01", "10"),
            ("2025-02-01", "0"),
            ("2025-03-01", "5"),
            ("2025-03-01", "8"),
            ("2025-04-01", "8"),
        )

        assert [r.day for r in held.records] == [date(2025, 3, 1), date(2025, 4, 1)]
        assert held.records[0].shares == D(8)
        assert held.absent_since == date(2025, 2, 1)
        assert held.last_held == date(2025, 4, 1)
        assert held.first_recorded == date(2025, 3, 1)

    def test_changes_skip_saves_that_kept_the_count(self):
        held = history(
            ("2025-01-01", "10"),
            ("2025-02-01", "10"),
            ("2025-03-01", "12"),
            ("2025-04-01", "12"),
        )

        assert [r.day for r in held.changes()] == [
            date(2025, 1, 1),
            date(2025, 3, 1),
        ]
        assert held.trades_after(TODAY) == date(2025, 1, 1)
        assert history(("2025-06-01", "10")).trades_after(TODAY) is None


class TestTradeDay:
    held = history(("2025-01-01", "10"), ("2025-03-01", "12"), ("2025-05-01", "12"))

    def test_any_day_after_the_first_save_is_fine(self):
        check_trade_day(self.held, TxType.BUY, date(2025, 1, 2), TODAY)
        check_trade_day(self.held, TxType.BUY, date(2025, 3, 1), TODAY)
        check_trade_day(self.held, TxType.SELL, TODAY, TODAY)

    def test_on_or_before_the_first_save_is_rejected(self):
        assert reason(
            lambda: check_trade_day(self.held, TxType.BUY, date(2025, 1, 1), TODAY)
        ) == (InvalidManualTradeReason.BEFORE_FIRST_RECORD, date(2025, 1, 1))

    def test_never_in_the_future(self):
        assert (
            reason(
                lambda: check_trade_day(self.held, TxType.BUY, date(2025, 6, 2), TODAY)
            )[0]
            == InvalidManualTradeReason.IN_FUTURE
        )

    def test_a_holding_first_saved_today_takes_earlier_buys_but_not_sales(self):
        today_only = history(("2025-06-01", "10"))

        check_trade_day(today_only, TxType.BUY, date(2025, 1, 1), TODAY)
        assert reason(
            lambda: check_trade_day(today_only, TxType.SELL, date(2025, 5, 31), TODAY)
        ) == (InvalidManualTradeReason.SALE_BEFORE_FIRST_RECORD, TODAY)


def trade(kind, day, shares, cash="0"):
    return LotTrade(kind, date.fromisoformat(day), D(shares), D(cash))


class TestReconciles:
    held = history(("2025-03-01", "100"), ("2025-03-20", "120"))

    def test_a_trade_remembered_later_waits_for_the_save_showing_it(self):
        trades = [
            trade(TxType.BUY, "2025-03-19", "20", "1100"),
            trade(TxType.BUY, "2025-03-14", "10", "500"),
        ]

        check_reconciles(self.held, trades, today=TODAY, held_now=D(130))

    def test_a_trade_no_save_shows_is_refused(self):
        trades = [
            trade(TxType.BUY, "2025-03-19", "20", "1100"),
            trade(TxType.BUY, "2025-03-25", "10", "500"),
        ]

        assert unconfirmed_trades(self.held, trades) == [trades[1]]
        assert reason(lambda: check_reconciles(self.held, trades)) == (
            InvalidManualTradeReason.UNCONFIRMED,
            date(2025, 3, 25),
        )

    def test_a_trade_moved_where_the_saves_show_no_move_is_refused(self):
        steady = history(("2025-03-01", "100"), ("2025-04-01", "100"))

        assert reason(
            lambda: check_reconciles(
                steady, [trade(TxType.BUY, "2025-03-10", "10", "500")]
            )
        ) == (InvalidManualTradeReason.UNCONFIRMED, date(2025, 3, 10))

    def test_purchases_before_the_first_save_cannot_exceed_what_it_showed(self):
        assert reason(
            lambda: check_reconciles(
                self.held, [trade(TxType.BUY, "2025-02-01", "110", "5000")]
            )
        ) == (InvalidManualTradeReason.EXCEEDS_HISTORY, date(2025, 3, 1))

    def test_a_round_trip_no_save_shows_settles_by_itself(self):
        check_reconciles(
            self.held,
            [
                trade(TxType.BUY, "2025-03-19", "20", "1100"),
                trade(TxType.BUY, "2025-03-25", "5", "250"),
                trade(TxType.SELL, "2025-03-26", "5", "260"),
            ],
        )

    def test_counts_splits_in_todays_units(self):
        split = split_factor_from({date(2025, 3, 10): D(2)})
        before_split = history(("2025-03-01", "50"), ("2025-03-20", "120"))

        check_reconciles(
            before_split,
            [trade(TxType.BUY, "2025-03-15", "20", "1000")],
            split,
        )


class TestNewHoldingPurchases:
    def test_up_to_the_shares_added(self):
        check_new_holding_purchases(
            [purchase("2025-01-01", "80"), purchase("2025-02-01", "40")],
            D(120),
            history(),
            TODAY,
        )

        assert (
            reason(
                lambda: check_new_holding_purchases(
                    [purchase("2025-01-01", "130")], D(120), history(), TODAY
                )
            )[0]
            == InvalidManualTradeReason.PURCHASES_EXCEED_SHARES
        )

    def test_after_an_earlier_time_the_entity_held_it(self):
        sold_out = history(("2025-01-01", "10"), ("2025-02-01", "0"))

        check_new_holding_purchases(
            [purchase("2025-01-02", "5")], D(5), sold_out, TODAY
        )
        assert reason(
            lambda: check_new_holding_purchases(
                [purchase("2025-01-01", "5")], D(5), sold_out, TODAY
            )
        ) == (InvalidManualTradeReason.BEFORE_EARLIER_HOLDING, date(2025, 1, 1))

    def test_rejects_empty_or_future_purchases(self):
        assert (
            reason(
                lambda: check_new_holding_purchases(
                    [purchase("2025-01-01", "0")], D(5), history(), TODAY
                )
            )[0]
            == InvalidManualTradeReason.NOT_POSITIVE
        )
        assert (
            reason(
                lambda: check_new_holding_purchases(
                    [purchase("2025-07-01", "1")], D(5), history(), TODAY
                )
            )[0]
            == InvalidManualTradeReason.IN_FUTURE
        )


class TestPurchaseWindows:
    def test_before_the_first_save_and_for_later_increases(self):
        held = history(
            ("2025-01-01", "100"),
            ("2025-02-01", "100"),
            ("2025-03-01", "120"),
            ("2025-04-01", "90"),
        )

        windows = purchase_windows(
            held,
            [LotTrade(TxType.BUY, date(2024, 12, 1), D(30), D(300))],
        )

        assert windows == [
            PurchaseWindow(None, date(2025, 1, 1), D(70)),
            PurchaseWindow(date(2025, 1, 1), date(2025, 3, 1), D(20)),
        ]

    def test_opening_starts_after_an_earlier_time_it_was_held(self):
        held = history(("2025-01-01", "5"), ("2025-02-01", "0"), ("2025-03-01", "8"))

        assert purchase_windows(held, []) == [
            PurchaseWindow(date(2025, 2, 1), date(2025, 3, 1), D(8))
        ]

    def test_splits_count_in_todays_units(self):
        held = history(("2025-01-01", "10"))

        windows = purchase_windows(
            held, [], split_factor_from({date(2025, 2, 1): D(2)})
        )

        assert windows == [PurchaseWindow(None, date(2025, 1, 1), D(20))]

    def test_purchases_must_fit_a_window(self):
        windows = [
            PurchaseWindow(None, date(2025, 1, 1), D(70)),
            PurchaseWindow(date(2025, 1, 1), date(2025, 3, 1), D(20)),
        ]

        check_history_purchases(
            [purchase("2024-06-01", "70"), purchase("2025-02-15", "20")],
            windows,
            TODAY,
        )
        assert reason(
            lambda: check_history_purchases(
                [purchase("2025-03-02", "5")], windows, TODAY
            )
        ) == (InvalidManualTradeReason.OUTSIDE_HISTORY, date(2025, 3, 2))
        assert reason(
            lambda: check_history_purchases(
                [purchase("2025-02-01", "15"), purchase("2025-02-02", "10")],
                windows,
                TODAY,
            )
        ) == (InvalidManualTradeReason.EXCEEDS_HISTORY, date(2025, 3, 1))
