"""Dividends that stocks, ETFs and funds kept by hand paid while they were held.

Whoever held a share the day before the ex-date is paid for it. How many there
were that day is told by the saves of the holding and, before the first of them,
by its dated purchases. When neither says it, nothing is made up.
"""

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional
from uuid import UUID

from pydantic import Field
from pydantic.dataclasses import dataclass as pydantic_dataclass

from domain.dezimal import Dezimal
from domain.dividend_withholding import WithholdingEstimate
from domain.global_position import ManualTransactionChanges, ProductType
from domain.instrument_history import InstrumentDividend
from domain.manual_holdings import HoldingHistory, ManualHoldingRequest
from domain.manual_lots import LotTrade, SplitFactor, no_splits
from domain.money import round_money, round_shares
from domain.trade_matching import (
    SHARE_DUST,
    SHARE_SLACK,
    PendingLeg,
    match_legs,
    quantity_tolerance,
)

DIVIDEND_PRODUCT_TYPES = (ProductType.STOCK_ETF, ProductType.FUND)
DIVIDEND_TX_REF_PREFIX = "manual-dividend-"
# how far before its first save the dividends of a holding are looked for, when
# no purchase says since when it was held
UNKNOWN_HISTORY_YEARS = 5
# how long after the ex-date a dividend is usually paid at most
USUAL_PAYMENT_DAYS = 35
# and the slowest ones, British or Japanese, when nothing says their pay date
MAX_PAYMENT_DAYS = 95
# a payment can be booked this long after the day it was announced for
PAYMENT_DELAY_DAYS = 10
# and be noted down slightly before the ex-date
EARLY_RECORD_DAYS = 3
# two sources can date the same ex-date this far apart
SAME_EX_DATE_DAYS = 2
# share of the first save that can go unexplained by purchases, for rounding
_OPENING_TOLERANCE = Dezimal("0.001")
ZERO = Dezimal(0)


class SharesCertainty(str, Enum):
    KNOWN = "KNOWN"
    # some of the shares have no purchase date, so there may have been more
    PARTIAL_HISTORY = "PARTIAL_HISTORY"
    # the count changed between two saves around that day, no trade says when
    CHANGED_BETWEEN_SAVES = "CHANGED_BETWEEN_SAVES"


@dataclass(frozen=True)
class SharesHeld:
    shares: Dezimal
    certainty: SharesCertainty


@dataclass(frozen=True)
class _Move:
    day: dt.date
    units: Dezimal
    # for a change no trade explains, the last save before it
    since: Optional[dt.date] = None


class HeldShares:
    """The shares held on any day, worked out from the saves of the holding and
    its trades. They are followed in today's units, as splits leave them."""

    def __init__(
        self,
        history: HoldingHistory,
        trades: Iterable[LotTrade],
        split_factor: SplitFactor = no_splits,
        dust: Dezimal = SHARE_DUST,
        slack: Dezimal = SHARE_SLACK,
    ):
        if not history.records:
            raise ValueError("A holding without saves says nothing of its shares")
        self._split_factor = split_factor
        self._dust = dust
        self._records = history.records
        self._first = history.records[0]
        self._first_units = self._first.shares * split_factor(self._first.day)
        trades = sorted(trades, key=lambda trade: trade.day)
        self._opening = [
            _Move(trade.day, self._units(trade))
            for trade in trades
            if trade.day <= self._first.day
            and (history.absent_since is None or trade.day > history.absent_since)
        ]
        self._later = self._moves_after_first(
            [trade for trade in trades if trade.day > self._first.day], slack
        )
        missing = self._first_units - sum((move.units for move in self._opening), ZERO)
        self._opening_explained = missing <= max(
            dust, self._first_units * _OPENING_TOLERANCE
        )

    @property
    def first_purchase(self) -> Optional[dt.date]:
        return self._opening[0].day if self._opening else None

    def before(self, ex_date: dt.date) -> Optional[SharesHeld]:
        """The shares held when that day began, as they were then. None when
        nothing says it."""
        certainty = SharesCertainty.KNOWN
        if ex_date <= self._first.day:
            units = sum(
                (move.units for move in self._opening if move.day < ex_date), ZERO
            )
            if not self._opening_explained:
                if units <= self._dust:
                    return None
                certainty = SharesCertainty.PARTIAL_HISTORY
        else:
            units = self._first_units + sum(
                (move.units for move in self._later if move.day < ex_date), ZERO
            )
            if any(
                move.since is not None
                and move.since + dt.timedelta(days=1) < ex_date <= move.day
                for move in self._later
            ):
                certainty = SharesCertainty.CHANGED_BETWEEN_SAVES
        if units <= self._dust:
            return SharesHeld(ZERO, certainty)
        return SharesHeld(round_shares(units / self._split_factor(ex_date)), certainty)

    def _units(self, trade: LotTrade) -> Dezimal:
        units = trade.shares * self._split_factor(trade.day)
        return units if trade.incoming else -units

    def _moves_after_first(self, trades: list[LotTrade], slack: Dezimal) -> list[_Move]:
        """What changed the count after the first save: the trades its saves end
        up showing, on their own day, and whatever they leave unexplained."""
        moves: list[_Move] = []
        waiting: list[LotTrade] = []
        position = 0
        for previous, record in zip(self._records, self._records[1:]):
            while position < len(trades) and trades[position].day <= record.day:
                waiting.append(trades[position])
                position += 1
            change = record.shares * self._split_factor(
                record.day
            ) - previous.shares * self._split_factor(previous.day)
            if abs(change) <= self._dust:
                continue
            legs = [
                PendingLeg(
                    quantity=self._units(trade),
                    day=trade.day,
                    kind=trade.kind,
                    cash=trade.cash if trade.incoming else -trade.cash,
                )
                for trade in waiting
            ]
            total = sum((leg.quantity for leg in legs), ZERO)
            if legs and abs(total - change) <= quantity_tolerance(total, slack):
                shown = set(range(len(legs)))
            else:
                shown, _ = match_legs(legs, change, slack=slack)
            explained = sum((legs[index].quantity for index in shown), ZERO)
            moves.extend(
                _Move(legs[index].day, legs[index].quantity) for index in shown
            )
            waiting = [
                trade for index, trade in enumerate(waiting) if index not in shown
            ]
            unexplained = change - explained
            if abs(unexplained) > quantity_tolerance(explained, slack) or not shown:
                moves.append(_Move(record.day, unexplained, since=previous.day))
        return moves


def dividend_tx_ref(ex_date: dt.date, unique: str) -> str:
    return f"{DIVIDEND_TX_REF_PREFIX}{ex_date.isoformat()}-{unique}"


def ex_date_of_ref(ref: Optional[str]) -> Optional[dt.date]:
    """The ex-date of a dividend recorded from a suggestion."""
    if not ref or not ref.startswith(DIVIDEND_TX_REF_PREFIX):
        return None
    try:
        return dt.date.fromisoformat(ref[len(DIVIDEND_TX_REF_PREFIX) :][:10])
    except ValueError:
        return None


def dividends_dated(
    dividends: Iterable[InstrumentDividend], ex_dates: Iterable[dt.date]
) -> set[dt.date]:
    """The ex-dates of the dividends that were told by those ones, which another
    source may have dated a little apart."""
    ex_dates = set(ex_dates)
    known = {dividend.ex_date for dividend in dividends}
    moved = ex_dates - known
    return {
        ex_date
        for ex_date in known
        if ex_date in ex_dates
        or any(abs((ex_date - day).days) <= SAME_EX_DATE_DAYS for day in moved)
    }


def _latest_payment(
    dividend: InstrumentDividend, following: Optional[InstrumentDividend]
) -> int:
    """How many days after its ex-date a payment can still be of a dividend."""
    if dividend.pay_date is not None:
        latest = (dividend.pay_date - dividend.ex_date).days + PAYMENT_DELAY_DAYS
    elif following is not None:
        latest = min(MAX_PAYMENT_DAYS, (following.ex_date - dividend.ex_date).days)
    else:
        latest = MAX_PAYMENT_DAYS
    return max(USUAL_PAYMENT_DAYS, latest)


def _payment_distance(
    dividend: InstrumentDividend, latest: int, day: dt.date
) -> Optional[int]:
    """How unlikely a payment recorded that day is of this dividend, None when
    it cannot be."""
    after = (day - dividend.ex_date).days
    if not -EARLY_RECORD_DAYS <= after <= latest:
        return None
    if after < 0:
        return USUAL_PAYMENT_DAYS - after
    if dividend.pay_date is not None:
        return min(after, abs((day - dividend.pay_date).days))
    return after


def recorded_dividends(
    dividends: list[InstrumentDividend], recorded: Iterable[dt.date]
) -> set[dt.date]:
    """The ex-dates of the dividends that payments recorded on those days are
    of. Dividends are paid in the order they were announced, so of the ways to
    pair them in that order, the one that pairs most is taken and then the
    closest one."""
    dividends = sorted(dividends, key=lambda dividend: dividend.ex_date)
    days = sorted(set(recorded))
    # (paired, -distance) of the first i dividends with the first j payments
    best = [[(0, 0)] * (len(days) + 1) for _ in range(len(dividends) + 1)]
    for i, dividend in enumerate(dividends, start=1):
        latest = _latest_payment(dividend, dividends[i] if i < len(dividends) else None)
        for j, day in enumerate(days, start=1):
            options = [best[i - 1][j], best[i][j - 1]]
            distance = _payment_distance(dividend, latest, day)
            if distance is not None:
                paired, closeness = best[i - 1][j - 1]
                options.append((paired + 1, closeness - distance))
            best[i][j] = max(options)
    matched: set[dt.date] = set()
    i, j = len(dividends), len(days)
    while i > 0 and j > 0:
        if best[i][j] == best[i - 1][j]:
            i -= 1
        elif best[i][j] == best[i][j - 1]:
            j -= 1
        else:
            matched.add(dividends[i - 1].ex_date)
            i -= 1
            j -= 1
    return matched


def retention_rate(
    amount: Dezimal, retentions: Optional[Dezimal], currency: Optional[str]
) -> Optional[Dezimal]:
    """The percentage withheld from a dividend, with no more decimals than what
    was withheld takes to tell."""
    if retentions is None or retentions < 0 or amount <= 0:
        return None
    exact = retentions / amount * Dezimal(100)
    for decimals in range(3):
        rate = round_shares(exact, decimals)
        if round_money(amount * rate / Dezimal(100), currency) == retentions:
            return rate
    return round_shares(exact, 3)


class DividendSearchStatus(str, Enum):
    DONE = "DONE"
    # it has neither an ISIN nor a ticker, or no provider knows them
    NOT_IDENTIFIED = "NOT_IDENTIFIED"
    # no provider could say, so it says nothing about its dividends
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class DividendSuggestion:
    ex_date: dt.date
    # when it was paid, or the ex-date when that is not known
    date: dt.date
    pay_date_known: bool
    shares: Dezimal
    certainty: SharesCertainty
    # what was announced for each share
    per_share: Dezimal
    per_share_currency: str
    # before anything is withheld, in the currency of the holding when that
    # day's rate is known
    amount: Dezimal
    price: Dezimal
    currency: str
    # said not to have been received, as when it was taken in shares
    discarded: bool = False
    # more than one when only the user can tell which one it was
    withholding: list[WithholdingEstimate] = field(default_factory=list)


@dataclass
class ManualDividends:
    status: DividendSearchStatus
    suggestions: list[DividendSuggestion] = field(default_factory=list)
    already_recorded: int = 0
    # paid before its first save, when nothing says how many shares there were
    unknown_shares: int = 0
    first_recorded: Optional[dt.date] = None
    searched_since: Optional[dt.date] = None
    # withheld from the last one recorded
    retention_rate: Optional[Dezimal] = None
    # that one was as estimated, so the next ones are too
    retention_as_estimated: bool = False
    source: Optional[str] = None
    symbol: Optional[str] = None


@pydantic_dataclass
class FindManualDividendsRequest(ManualHoldingRequest):
    # used until the user confirms theirs, and only to be confirmed with it
    assumed_residence: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2}$")


@pydantic_dataclass
class NewManualDividend:
    ex_date: dt.date
    date: dt.date
    shares: Dezimal
    amount: Dezimal
    currency: str
    # None when it is not known, zero when nothing was withheld
    retentions: Optional[Dezimal] = None
    price: Optional[Dezimal] = None


@pydantic_dataclass
class RecordManualDividendsRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    dividends: list[NewManualDividend]


@dataclass
class RecordManualDividendsResult:
    transactions: ManualTransactionChanges = field(
        default_factory=ManualTransactionChanges.empty
    )


@pydantic_dataclass
class DiscardManualDividendRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    ex_date: dt.date
    # False to have it suggested again
    discarded: bool = True
