from datetime import date
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.global_position import SavedHolding
from domain.manual_holdings import HoldingRecord
from domain.manual_lots import split_factor_from
from domain.splits import (
    REPORT_DAYS,
    ShareCounts,
    ShareMove,
    ShareSplit,
    followed_splits,
    pending_splits,
    records_once_split,
    shows_split,
    split_saves,
    splits_in_purchases,
    with_splits,
)

D = Dezimal
SPLIT_DAY = date(2024, 6, 10)


def _day(text):
    return date.fromisoformat(text)


def _counts(records, moves=(), delay_days=0):
    return ShareCounts(
        records=[HoldingRecord(_day(day), D(shares)) for day, shares in records],
        moves=[ShareMove(_day(day), D(shares)) for day, shares in moves],
        delay_days=delay_days,
    )


def _shown(counts, ratio="10", recorded=None, others=None):
    return shows_split(SPLIT_DAY, D(ratio), counts, recorded or {}, others or {})


class TestSameSplit:
    def test_two_sources_can_date_it_some_days_apart(self):
        recorded = {_day("2024-06-07"): D(10)}

        assert with_splits(recorded, {SPLIT_DAY: D("10.0004")}) == recorded

    @pytest.mark.parametrize(
        ("day", "ratio"), [("2024-06-07", "4"), ("2023-06-10", "10")]
    )
    def test_another_ratio_or_time_is_another_split(self, day, ratio):
        recorded = {_day(day): D(ratio)}

        assert with_splits(recorded, {SPLIT_DAY: D(10)}) == {
            _day(day): D(ratio),
            SPLIT_DAY: D(10),
        }

    def test_the_recorded_ratio_wins_that_day(self):
        assert with_splits({SPLIT_DAY: D(9)}, {SPLIT_DAY: D(10)}) == {SPLIT_DAY: D(9)}


class TestWhatTheSavesShow:
    @pytest.mark.parametrize(
        ("records", "moves", "shown"),
        [
            # the count before and after
            ([("2024-01-05", 10), ("2024-06-12", 100)], [], True),
            ([("2024-01-05", 10), ("2024-06-12", 10)], [], False),
            # written down some time later
            (
                [("2024-01-05", 10), ("2024-06-12", 10), ("2024-09-01", 100)],
                [],
                True,
            ),
            # with trades on both sides of it, each as it was that day
            (
                [("2024-01-05", 10), ("2024-06-30", 127)],
                [("2024-03-01", 2), ("2024-06-20", 7)],
                True,
            ),
            (
                [("2024-01-05", 10), ("2024-06-30", 19)],
                [("2024-03-01", 2), ("2024-06-20", 7)],
                False,
            ),
            # what is bought that day is already split
            ([("2024-01-05", 10), ("2024-06-12", 105)], [("2024-06-10", 5)], True),
            # neither
            ([("2024-01-05", 10), ("2024-06-12", 35)], [], None),
            # nothing after it
            ([("2024-01-05", 10)], [], None),
        ],
    )
    def test_with_a_save_before_it(self, records, moves, shown):
        assert _shown(_counts(records, moves)) is shown

    @pytest.mark.parametrize(
        ("bought", "held", "shown"),
        [(10, 100, True), (10, 10, False), (10, 25, None)],
    )
    def test_without_one_goes_by_the_trades_before_it(self, bought, held, shown):
        counts = _counts([("2024-09-01", held)], [("2024-02-01", bought)])

        assert _shown(counts) is shown

    def test_without_either_says_nothing(self):
        assert _shown(_counts([("2024-09-01", 10)])) is None
        assert _shown(_counts([("2024-09-01", 10)], [("2024-08-01", 10)])) is None

    def test_a_fraction_paid_in_cash_does_not_hide_it(self):
        counts = _counts([("2024-01-05", 105), ("2024-06-12", 10)])

        assert _shown(counts, ratio="0.1") is True

    def test_entities_take_some_days_to_show_it(self):
        late = [("2024-06-07", 10), ("2024-06-10", 10)]

        assert _shown(_counts(late, delay_days=REPORT_DAYS)) is None
        assert _shown(_counts(late)) is False
        assert (
            _shown(_counts([*late, ("2024-06-15", 10)], delay_days=REPORT_DAYS))
            is False
        )
        assert (
            _shown(_counts([*late, ("2024-06-12", 100)], delay_days=REPORT_DAYS))
            is True
        )

    @pytest.mark.parametrize(
        ("held", "first", "second"),
        [(400, True, True), (10, False, False), (40, True, False), (100, False, True)],
    )
    def test_several_between_two_saves(self, held, first, second):
        counts = _counts([("2020-01-05", 10), ("2024-06-12", held)])
        splits = {_day("2021-07-20"): D(4), SPLIT_DAY: D(10)}

        shown = [
            shows_split(day, ratio, counts, {}, splits) for day, ratio in splits.items()
        ]

        assert shown == [first, second]

    def test_a_small_ratio_needs_the_exact_count(self):
        for held, shown in ((1020, True), (1000, False), (1010, None)):
            counts = _counts([("2024-01-05", 1000), ("2024-06-12", held)])
            assert _shown(counts, ratio="1.02") is shown


class TestFollowed:
    def test_the_ratio_decides_when_no_holding_tells(self):
        reported = {SPLIT_DAY: D(10), _day("2021-11-04"): D("1.046")}

        assert followed_splits({}, reported, []) == {SPLIT_DAY: D(10)}

    def test_a_holding_that_shows_it_wins_over_the_ratio(self):
        scrip, split = D("1.0435"), D(10)
        got_shares = _counts([("2024-01-05", 1000), ("2024-06-20", "1043.5")])
        unchanged = _counts([("2024-01-05", 1000), ("2024-06-20", 1000)])

        assert followed_splits({}, {SPLIT_DAY: scrip}, [got_shares]) == {
            SPLIT_DAY: scrip
        }
        assert followed_splits({}, {SPLIT_DAY: scrip}, [unchanged]) == {}
        assert followed_splits({}, {SPLIT_DAY: split}, [unchanged]) == {}
        # one that shows it is enough: the others are not up to date
        assert followed_splits({}, {SPLIT_DAY: scrip}, [unchanged, got_shares]) == {
            SPLIT_DAY: scrip
        }

    def test_the_recorded_ones_always_count(self):
        unchanged = _counts([("2024-01-05", 10), ("2024-06-20", 10)])

        assert followed_splits(
            {SPLIT_DAY: D(10)}, {_day("2024-06-11"): D(10)}, [unchanged]
        ) == {SPLIT_DAY: D(10)}


class TestSharesOfEachDay:
    @staticmethod
    def _shares(counts, splits=None):
        records = records_once_split(counts, splits or {SPLIT_DAY: D(10)})
        return [record.shares for record in records]

    def test_a_split_shown_late_took_place_on_its_day(self):
        counts = _counts(
            [("2024-06-09", 10), ("2024-06-10", 10), ("2024-06-14", 10)]
            + [("2024-06-20", 100), ("2024-06-21", 100)]
        )

        assert self._shares(counts) == [10, 100, 100, 100, 100]

    def test_what_was_bought_since_is_not_split(self):
        counts = _counts(
            [("2024-06-07", 10), ("2024-06-14", 15), ("2024-06-20", 105)],
            [("2024-06-12", 5)],
        )

        assert self._shares(counts) == [10, 105, 105]

    def test_without_a_save_that_shows_it_they_stay(self):
        counts = _counts([("2024-06-07", 10), ("2024-06-14", 10)])

        assert self._shares(counts) == [10, 10]

    def test_one_after_another(self):
        counts = _counts(
            [("2024-06-07", 10), ("2024-06-11", 10), ("2024-06-12", 100)]
            + [("2024-09-03", 100), ("2024-09-05", 200)]
        )
        splits = {SPLIT_DAY: D(10), _day("2024-09-02"): D(2)}

        assert self._shares(counts, splits) == [10, 100, 100, 200, 200]


class TestInPurchases:
    REPORTED = {SPLIT_DAY: D(10), _day("2024-08-01"): D("1.0435")}

    def test_those_before_the_first_save_that_nothing_shows(self):
        counts = _counts([("2024-09-01", 100)], [("2024-02-01", 100)])

        assert splits_in_purchases(self.REPORTED, {}, counts) == {SPLIT_DAY: D(10)}

    def test_not_the_ones_it_went_through(self):
        counts = _counts([("2024-09-01", 100)], [("2024-02-01", 10)])
        followed = {_day("2024-06-07"): D(10)}

        assert splits_in_purchases(self.REPORTED, followed, counts) == {}

    def test_a_save_before_it_shows_what_there_was(self):
        counts = _counts([("2024-01-05", 100), ("2024-09-01", 100)])

        assert splits_in_purchases(self.REPORTED, {}, counts) == {}
        assert splits_in_purchases(self.REPORTED, {}, _counts([])) == {}


class TestPending:
    def test_those_the_saves_do_not_show(self):
        counts = _counts([("2020-01-05", 10), ("2024-06-12", 10)])
        reported = {
            SPLIT_DAY: D(10),
            _day("2021-07-20"): D(4),
            # a spin-off
            _day("2022-02-01"): D("1.046"),
            # before it was held
            _day("2018-02-01"): D(2),
        }

        assert pending_splits({}, reported, counts) == [
            ShareSplit(_day("2021-07-20"), 4, 1),
            ShareSplit(SPLIT_DAY, 10, 1),
        ]

    def test_not_the_ones_shown(self):
        shown = _counts([("2020-01-05", 10), ("2024-06-12", 100)])

        assert pending_splits({}, {SPLIT_DAY: D(10)}, shown) == []

    def test_a_transaction_does_not_change_the_shares_by_itself(self):
        behind = _counts([("2020-01-05", 10), ("2024-06-12", 10)])
        recorded = {_day("2024-06-07"): D(10)}

        assert pending_splits(recorded, {SPLIT_DAY: D(10)}, behind) == [
            ShareSplit(_day("2024-06-07"), 10, 1)
        ]


@pytest.mark.parametrize(
    ("ratio", "new", "old"),
    [
        ("10", 10, 1),
        ("1.5", 3, 2),
        ("0.125", 1, 8),
        ("0.333333", 1, 3),
        ("0.04", 1, 25),
        ("1.05", 21, 20),
    ],
)
def test_the_terms_of_a_ratio(ratio, new, old):
    split = ShareSplit.of(SPLIT_DAY, D(ratio))

    assert (split.new, split.old) == (new, old)


def _save(day, shares, value, entry_id=None, position_id=None):
    return SavedHolding(
        entry_id=entry_id or uuid4(),
        position_id=position_id or uuid4(),
        day=_day(day),
        shares=D(shares),
        cost=D(1000),
        market_value=D(value),
        currency="EUR",
    )


def _figures(saves):
    return [(save.day.isoformat(), save.shares, save.market_value) for save in saves]


class TestSavesAfterASplit:
    split = ShareSplit(SPLIT_DAY, 10, 1)

    def test_a_value_worked_out_with_the_new_price_grows_with_the_shares(self):
        saves = [
            _save("2024-06-07", 10, 12000),
            _save("2024-06-10", 10, 1210),
            _save("2024-07-10", 10, 1300),
        ]

        assert _figures(split_saves(saves, self.split, D(10))) == [
            ("2024-06-10", D(100), D(12100)),
            ("2024-07-10", D(100), D(13000)),
        ]

    def test_a_value_typed_by_hand_stays(self):
        saves = [_save("2024-06-07", 10, 12000), _save("2024-07-10", 10, 12500)]

        assert _figures(split_saves(saves, self.split, D(10), tracked=True)) == [
            ("2024-07-10", D(100), D(12500))
        ]

    def test_a_price_followed_from_some_day_on(self):
        saves = [
            _save("2024-06-07", 10, 12000),
            _save("2024-06-20", 10, 12000),
            _save("2024-08-20", 10, 1250),
        ]

        assert _figures(split_saves(saves, self.split, D(10))) == [
            ("2024-06-20", D(100), D(12000)),
            ("2024-08-20", D(100), D(12500)),
        ]

    @pytest.mark.parametrize(("tracked", "value"), [(True, 12000), (False, 1200)])
    def test_without_an_earlier_save_goes_by_whether_its_price_is_followed(
        self, tracked, value
    ):
        saves = [_save("2024-07-10", 10, 1200)]

        assert _figures(split_saves(saves, self.split, D(10), tracked=tracked)) == [
            ("2024-07-10", D(100), D(value))
        ]

    def test_shares_bought_after_it_are_split_already(self):
        saves = [_save("2024-06-07", 10, 12000), _save("2024-07-10", 30, 3600)]

        assert _figures(split_saves(saves, self.split, D(10))) == [
            ("2024-07-10", D(120), D(14400))
        ]

    def test_a_later_split_already_there_multiplies_what_it_adds(self):
        later = split_factor_from({_day("2025-01-15"): D(2)})
        saves = [
            _save("2024-06-07", 10, 12000),
            _save("2024-07-10", 10, 12000),
            _save("2025-02-01", 20, 12000),
        ]

        assert _figures(split_saves(saves, self.split, D(10), later)) == [
            ("2024-07-10", D(100), D(12000)),
            ("2025-02-01", D(200), D(12000)),
        ]

    def test_reverse_splits_leave_fewer(self):
        saves = [_save("2024-06-07", 90, 90), _save("2024-07-10", 90, 270)]

        split = ShareSplit(SPLIT_DAY, 1, 3)

        assert _figures(split_saves(saves, split, D(90))) == [
            ("2024-07-10", D(30), D(90))
        ]

    def test_each_entry_of_the_asset_keeps_its_part(self):
        one, other = uuid4(), uuid4()
        saves = [
            _save("2024-06-07", 10, 12000, one),
            _save("2024-06-07", 30, 36000, other),
            _save("2024-07-10", 10, 12000, one),
            _save("2024-07-10", 30, 36000, other),
        ]

        after = split_saves(saves, self.split, D(40))

        assert {save.entry_id: save.shares for save in after} == {
            one: D(100),
            other: D(300),
        }
