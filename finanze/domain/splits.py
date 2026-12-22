"""Splits providers report, and which of them the holdings went through.

Providers list as a split whatever they adjust old prices by: real ones, but
also spin-offs and shares given instead of a dividend, which not every holder
took. What the saves of a holding show wins over what the ratio suggests.
"""

import datetime as dt
from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import groupby
from typing import Iterable, Optional
from uuid import UUID

from pydantic.dataclasses import dataclass as pydantic_dataclass

from domain.dezimal import Dezimal
from domain.global_position import (
    ManualTransactionChanges,
    ProductType,
    SavedHolding,
)
from domain.instrument_history import MAX_SPLIT_TERM, changes_share_count
from domain.manual_holdings import HoldingRecord
from domain.manual_lots import SplitFactor, no_splits
from domain.money import round_money, round_shares
from domain.trade_matching import SHARE_DUST, quantity_tolerance

SPLIT_PRODUCT_TYPES = (ProductType.STOCK_ETF,)
SPLIT_TX_REF_PREFIX = "manual-split-"
# two sources can date the same split this far apart
SAME_SPLIT_DAYS = 10
_SAME_RATIO_TOLERANCE = Dezimal("0.01")
# how long an entity can take to show a split
REPORT_DAYS = 5
# below this ratio, up or down, the price of a share does not tell a split
# from an ordinary move
_TELLING_RATIO = Dezimal("1.5")
ZERO = Dezimal(0)
ONE = Dezimal(1)


@dataclass(frozen=True)
class ShareMove:
    """Shares a trade added, or took when negative, as they were that day."""

    day: dt.date
    shares: Dezimal


@dataclass(frozen=True)
class ShareCounts:
    """The shares the saves of a holding show and the trades that moved them."""

    # oldest first
    records: list[HoldingRecord]
    moves: list[ShareMove]
    # how long after a split its saves can still show the shares before it
    delay_days: int = 0


def recorded_split(
    day: dt.date, ratio: Dezimal, recorded: dict[dt.date, Dezimal]
) -> bool:
    """Whether that split is one of ``recorded``, maybe dated some days apart."""
    return any(
        abs((day - other_day).days) <= SAME_SPLIT_DAYS
        and abs(other_ratio - ratio) <= ratio * _SAME_RATIO_TOLERANCE
        for other_day, other_ratio in recorded.items()
    )


def with_splits(
    recorded: dict[dt.date, Dezimal], reported: dict[dt.date, Dezimal]
) -> dict[dt.date, Dezimal]:
    """``recorded`` with the splits of ``reported`` it lacks."""
    splits = dict(recorded)
    for day, ratio in reported.items():
        if ratio > 0 and day not in splits and not recorded_split(day, ratio, splits):
            splits[day] = ratio
    return splits


def _count_after(
    start: Dezimal,
    moves: Iterable[ShareMove],
    splits: dict[dt.date, Dezimal],
    until: dt.date,
) -> Dezimal:
    """The shares there are on ``until`` after those moves and splits. What
    trades on the day of a split is already split."""
    events = [(day, 0, ratio) for day, ratio in splits.items() if day <= until]
    events += [(move.day, 1, move.shares) for move in moves if move.day <= until]
    count = start
    for _, is_move, value in sorted(events, key=lambda event: event[:2]):
        count = count + value if is_move else count * value
    return count


def _tells_split(
    record: HoldingRecord, whole: Dezimal, split: Dezimal
) -> Optional[bool]:
    """Whether a save shows the shares a split leaves (True) or the ones there
    would be without it (False), None when it shows neither."""
    apart = abs(split - whole)
    if apart <= SHARE_DUST:
        return None
    # a fraction of a share is often paid in cash
    slack = min(max(quantity_tolerance(split), ONE), apart / Dezimal(4))
    if abs(record.shares - split) <= slack:
        return True
    return False if abs(record.shares - whole) <= slack else None


def _known_before(
    day: dt.date, records: list[HoldingRecord]
) -> tuple[dt.date, Dezimal]:
    """The last save before a day, or no shares ever when there is none."""
    return next(
        (
            (record.day, record.shares)
            for record in reversed(records)
            if record.day < day
        ),
        (dt.date.min, ZERO),
    )


def shows_split(
    day: dt.date,
    ratio: Dezimal,
    counts: ShareCounts,
    recorded: dict[dt.date, Dezimal],
    others: dict[dt.date, Dezimal],
) -> Optional[bool]:
    """Whether the saves of a holding show the shares a split leaves (True), the
    ones there were (False), or say nothing of it (None). ``recorded`` splits
    did take place and ``others`` may have."""
    since, start = _known_before(day, counts.records)
    if since == dt.date.min and not any(move.day < day for move in counts.moves):
        return None
    moves = [move for move in counts.moves if move.day > since]
    settled = day + dt.timedelta(days=counts.delay_days)
    unchanged = False
    for record in counts.records:
        if record.day < day:
            continue
        sure, maybe = (
            {
                other_day: other_ratio
                for other_day, other_ratio in splits.items()
                if since < other_day <= record.day and other_day != day
            }
            for splits in (recorded, others)
        )
        for rest in (sure, {**maybe, **sure}) if maybe else (sure,):
            shown = _tells_split(
                record,
                _count_after(start, moves, rest, record.day),
                _count_after(start, moves, {**rest, day: ratio}, record.day),
            )
            if shown:
                return True
            if shown is False and record.day >= settled:
                unchanged = True
    return False if unchanged else None


def records_once_split(
    counts: ShareCounts, splits: dict[dt.date, Dezimal]
) -> list[HoldingRecord]:
    """The saves of a holding with the shares there were each day: the ones that
    still showed those before a split, until a later save showed it, get the
    ones it left."""
    records = list(counts.records)
    for day, ratio in sorted(splits.items()):
        since, start = _known_before(day, records)
        moves = [move for move in counts.moves if move.day > since]
        late: dict[int, HoldingRecord] = {}
        for index, record in enumerate(records):
            if record.day < day:
                continue
            rest = {
                other_day: other_ratio
                for other_day, other_ratio in splits.items()
                if since < other_day <= record.day and other_day != day
            }
            whole = _count_after(start, moves, rest, record.day)
            split = _count_after(start, moves, {**rest, day: ratio}, record.day)
            shown = _tells_split(record, whole, split)
            if shown:
                for late_index, corrected in late.items():
                    records[late_index] = corrected
                break
            if shown is False:
                late[index] = replace(record, shares=record.shares + split - whole)
    return records


def splits_in_purchases(
    reported: dict[dt.date, Dezimal],
    followed: dict[dt.date, Dezimal],
    counts: ShareCounts,
) -> dict[dt.date, Dezimal]:
    """The splits before the first save of a holding that its purchases already
    include: brokers list old purchases with the shares they are now."""
    if not counts.records:
        return {}
    return {
        day: ratio
        for day, ratio in reported.items()
        if day <= counts.records[0].day
        and changes_share_count(ratio)
        and not recorded_split(day, ratio, followed)
    }


def followed_splits(
    recorded: dict[dt.date, Dezimal],
    reported: dict[dt.date, Dezimal],
    holdings: Iterable[ShareCounts],
) -> dict[dt.date, Dezimal]:
    """The splits that changed how many shares there are of an asset: the
    recorded ones and, of the ones a provider reports, those its holdings show
    or, when they do not tell, those with the ratio of a split."""
    holdings = list(holdings)
    splits = dict(recorded)
    candidates = {
        day: ratio
        for day, ratio in with_splits(recorded, reported).items()
        if day not in recorded
    }
    for day, ratio in candidates.items():
        shown = [
            shows_split(day, ratio, counts, recorded, candidates) for counts in holdings
        ]
        if True in shown or (False not in shown and changes_share_count(ratio)):
            splits[day] = ratio
    return splits


def pending_splits(
    recorded: dict[dt.date, Dezimal],
    reported: dict[dt.date, Dezimal],
    counts: ShareCounts,
) -> list["ShareSplit"]:
    """The splits a holding should show and does not, oldest first, also when a
    transaction of its own tells of them."""
    candidates = {
        day: ratio
        for day, ratio in with_splits(recorded, reported).items()
        if day in recorded or changes_share_count(ratio)
    }
    return [
        ShareSplit.of(day, ratio)
        for day, ratio in sorted(candidates.items())
        if shows_split(day, ratio, counts, recorded, candidates) is False
    ]


@dataclass(frozen=True)
class ShareSplit:
    """``new`` shares for every ``old`` ones held when ``day`` began."""

    day: dt.date
    new: int
    old: int

    @classmethod
    def of(cls, day: dt.date, ratio: Dezimal) -> "ShareSplit":
        exact = Fraction(str(ratio))
        # a reverse split comes with its decimals cut, 1 for 3 as 0.333333
        terms = (
            exact.limit_denominator(MAX_SPLIT_TERM)
            if exact >= 1
            else 1 / (1 / exact).limit_denominator(MAX_SPLIT_TERM)
        )
        return cls(day, terms.numerator, terms.denominator)

    @property
    def ratio(self) -> Dezimal:
        return Dezimal(self.new) / Dezimal(self.old)

    def extra(self, shares: Dezimal) -> Dezimal:
        """What it adds to ``shares``, negative when it leaves fewer."""
        return shares * Dezimal(self.new - self.old) / Dezimal(self.old)


def _tells_new_price(
    unit_value: Dezimal, reference: Optional[Dezimal], ratio: Dezimal, tracked: bool
) -> bool:
    """Whether what each share was worth is already the price after the split,
    going by what it was worth in the save before."""
    if (
        reference is None
        or reference <= 0
        or unit_value <= 0
        or ONE / _TELLING_RATIO < ratio < _TELLING_RATIO
    ):
        return tracked
    # closer to the split price than to the one before it
    product = unit_value * unit_value * ratio
    limit = reference * reference
    return product < limit if ratio > 1 else product > limit


def split_saves(
    saves: Iterable[SavedHolding],
    split: ShareSplit,
    held: Dezimal,
    split_factor: SplitFactor = no_splits,
    tracked: bool = False,
) -> list[SavedHolding]:
    """The saves of an asset from the day of a split on, with the shares it left
    there. ``held`` is how many there were when it took place, ``split_factor``
    has the other splits and ``tracked`` tells that its price is kept up to
    date. What it cost stays, and so does its value unless it was already
    worked out with the new price."""
    extra = split.extra(held)
    factor_then = split_factor(split.day)
    reference: Optional[Dezimal] = None
    changed: list[SavedHolding] = []
    by_day = sorted(saves, key=lambda save: save.day)
    for day, same_day in groupby(by_day, key=lambda save: save.day):
        entries = list(same_day)
        shares = sum((entry.shares for entry in entries), ZERO)
        if shares <= 0:
            continue
        value = sum((entry.market_value for entry in entries), ZERO)
        unit_value = value / (shares * split_factor(day))
        if day < split.day:
            reference = unit_value
            continue
        growth = (shares + extra * factor_then / split_factor(day)) / shares
        new_price = _tells_new_price(unit_value, reference, split.ratio, tracked)
        reference = unit_value * split.ratio if new_price else unit_value
        changed.extend(
            replace(
                entry,
                shares=round_shares(entry.shares * growth),
                market_value=(
                    round_money(entry.market_value * growth, entry.currency)
                    if new_price
                    else entry.market_value
                ),
            )
            for entry in entries
        )
    return changed


def split_tx_ref(day: dt.date, unique: str) -> str:
    return f"{SPLIT_TX_REF_PREFIX}{day.isoformat()}-{unique}"


@dataclass(frozen=True)
class SplitSuggestion:
    """A split a holding does not show, and how it would leave it."""

    split: ShareSplit
    shares: Dezimal
    shares_after: Dezimal
    market_value: Dezimal
    market_value_after: Dezimal
    currency: str
    # said not to concern the holding
    discarded: bool = False


@dataclass
class ManualSplits:
    suggestions: list[SplitSuggestion] = field(default_factory=list)


@pydantic_dataclass
class ApplyManualSplitRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    day: dt.date
    new: int
    old: int


@dataclass
class ApplyManualSplitResult:
    # the id the save gave each entry of the product, none when the shares
    # showed the split already
    entry_ids: dict[UUID, UUID] = field(default_factory=dict)
    transactions: ManualTransactionChanges = field(
        default_factory=ManualTransactionChanges.empty
    )


@pydantic_dataclass
class DiscardManualSplitRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    day: dt.date
    # False to have it suggested again
    discarded: bool = True
