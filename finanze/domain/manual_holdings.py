"""Stocks, ETFs, funds and coins kept by hand, and the transactions that
explain them.

The gains timeline reconciles the buys, sells and rewards of a hand-kept holding
with the saves that recorded it: trades dated before the holding was first recorded
are replayed up to that save, later ones wait for a save that shows the change.
The rules here keep new transactions within what it can reconcile, so they are
never counted twice nor left waiting forever.
"""

import datetime as dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional
from uuid import UUID

from pydantic.dataclasses import dataclass as pydantic_dataclass

from domain.crypto import normalize_contract_address
from domain.dezimal import Dezimal
from domain.global_position import ManualTransactionChanges, ProductType
from domain.manual_entry_options import ManualPurchase
from domain.manual_lots import LotTrade, SplitFactor, no_splits
from domain.trade_matching import (
    SHARE_DUST,
    SHARE_SLACK,
    PendingLeg,
    match_legs,
    quantity_tolerance,
)
from domain.transactions import TxType

HOLDING_PRODUCT_TYPES = (ProductType.STOCK_ETF, ProductType.FUND, ProductType.CRYPTO)
TRADE_TX_REF_PREFIX = "manual-trade-"
ZERO = Dezimal(0)


class SuggestionKind(str, Enum):
    """What is found about a holding for its owner to confirm."""

    DIVIDEND = "DIVIDEND"
    SPLIT = "SPLIT"


def holding_asset_key(
    product_type: ProductType,
    isin: Optional[str],
    ticker: Optional[str],
    name: Optional[str],
) -> str:
    """The key the gains timeline follows the asset by."""
    isin = (isin or "").strip()
    if isin:
        return isin
    if product_type == ProductType.STOCK_ETF:
        ticker = (ticker or "").strip()
        if ticker:
            return ticker
    return name or ""


def crypto_asset_key(
    contract_address: Optional[str], symbol: Optional[str], name: Optional[str]
) -> str:
    """The key the gains timeline follows a coin by: its contract, then its
    symbol. Letter case is told apart the way the queries do, which only change
    the case of ASCII letters."""
    contract = normalize_contract_address(contract_address)
    if contract:
        return contract
    if symbol:
        return "".join(char.upper() if char.isascii() else char for char in symbol)
    return name or ""


@dataclass(frozen=True)
class HoldingRecord:
    """Shares a save of the hand-kept position showed (zero when absent)."""

    day: dt.date
    shares: Dezimal


@dataclass(frozen=True)
class HoldingHistory:
    # saves since the holding was last added, oldest first
    records: list[HoldingRecord]
    # last save before those that did not hold it
    absent_since: Optional[dt.date] = None
    # last save that held it, in this run or an earlier one
    last_held: Optional[dt.date] = None

    @property
    def first_recorded(self) -> Optional[dt.date]:
        return self.records[0].day if self.records else None

    @property
    def last_recorded(self) -> Optional[dt.date]:
        return self.records[-1].day if self.records else None

    def changes(self, before: Optional[dt.date] = None) -> list[HoldingRecord]:
        """The saves where the share count changed (the first save included),
        optionally only those before a day."""
        changes: list[HoldingRecord] = []
        for record in self.records:
            if before is not None and record.day >= before:
                break
            if not changes or record.shares != changes[-1].shares:
                changes.append(record)
        return changes

    def trades_after(self, today: dt.date) -> Optional[dt.date]:
        """Trades changing the holding now have to be dated after its first
        save: one dated earlier would be replayed into what that save showed.
        A holding first saved today has its save replaced by the one recording
        the trade, so it takes any earlier purchase."""
        first = self.first_recorded
        return first if first is not None and first < today else None

    @classmethod
    def from_records(cls, records: Iterable[HoldingRecord]) -> "HoldingHistory":
        """Keeps the run of saves that ends with the holding held."""
        by_day: dict[dt.date, Dezimal] = {}
        for record in records:
            by_day[record.day] = record.shares
        ordered = [HoldingRecord(day, shares) for day, shares in sorted(by_day.items())]
        run: list[HoldingRecord] = []
        absent_since = None
        last_held = None
        for record in ordered:
            if record.shares > 0:
                run.append(record)
                last_held = record.day
            else:
                absent_since = record.day
                run = []
        return cls(records=run, absent_since=absent_since, last_held=last_held)


@dataclass(frozen=True)
class PurchaseWindow:
    """Days purchases of an existing holding can be dated on, and how many
    shares (today's units) they can explain there."""

    # purchases have to be dated after this day (None: no limit)
    after: Optional[dt.date]
    # and on or before this one
    until: dt.date
    shares: Dezimal

    def contains(self, day: dt.date) -> bool:
        return (self.after is None or day > self.after) and day <= self.until


class InvalidManualTradeReason(str, Enum):
    NOT_POSITIVE = "NOT_POSITIVE"
    IN_FUTURE = "IN_FUTURE"
    # trades changing an existing holding are dated after its first save
    BEFORE_FIRST_RECORD = "BEFORE_FIRST_RECORD"
    # more capital cannot be put in an investment before it was made
    BEFORE_PURCHASE = "BEFORE_PURCHASE"
    # an investment cannot end before the last thing told about it
    BEFORE_LAST_MOVEMENT = "BEFORE_LAST_MOVEMENT"
    # a sale cannot predate the first save of the holding
    SALE_BEFORE_FIRST_RECORD = "SALE_BEFORE_FIRST_RECORD"
    # no save of the holding would ever show the trade, so it would wait forever
    UNCONFIRMED = "UNCONFIRMED"
    # the asset was held by this entity before, purchases go after that
    BEFORE_EARLIER_HOLDING = "BEFORE_EARLIER_HOLDING"
    MORE_THAN_HELD = "MORE_THAN_HELD"
    # purchases add up to more shares than the holding has
    PURCHASES_EXCEED_SHARES = "PURCHASES_EXCEED_SHARES"
    # no save of the holding can show a purchase on that day
    OUTSIDE_HISTORY = "OUTSIDE_HISTORY"
    # more shares than the saves of the holding leave room for
    EXCEEDS_HISTORY = "EXCEEDS_HISTORY"
    NOT_HELD = "NOT_HELD"
    # only coins are received without paying for them
    REWARD_NOT_ALLOWED = "REWARD_NOT_ALLOWED"
    # nothing says which currency the holding's money is in
    MISSING_CURRENCY = "MISSING_CURRENCY"
    # no exchange rate to bring the transactions to the holding's currency
    RATE_UNAVAILABLE = "RATE_UNAVAILABLE"


class InvalidManualTrade(Exception):
    def __init__(
        self,
        reason: InvalidManualTradeReason,
        day: Optional[dt.date] = None,
        limit: Optional[Dezimal] = None,
    ):
        super().__init__(reason.value)
        self.reason = reason
        self.day = day
        self.limit = limit


def check_trade_day(
    history: HoldingHistory, kind: TxType, day: dt.date, today: dt.date
) -> None:
    """A buy or sale that changes an existing holding now can be dated on any
    day after the holding was first saved; saves in between that do not show
    it leave it waiting until the one recording it does."""
    if day > today:
        raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today)
    after = history.trades_after(today)
    if after is not None:
        if day <= after:
            raise InvalidManualTrade(
                InvalidManualTradeReason.BEFORE_FIRST_RECORD, after
            )
        return
    first = history.first_recorded
    if kind == TxType.SELL and first is not None and day < first:
        raise InvalidManualTrade(
            InvalidManualTradeReason.SALE_BEFORE_FIRST_RECORD, first
        )


def _held(record: HoldingRecord, split_factor: SplitFactor) -> Dezimal:
    return record.shares * split_factor(record.day)


def unconfirmed_trades(
    history: HoldingHistory,
    trades: Iterable[LotTrade],
    split_factor: SplitFactor = no_splits,
    today: Optional[dt.date] = None,
    held_now: Optional[Dezimal] = None,
    slack: Dezimal = SHARE_SLACK,
) -> list[LotTrade]:
    """Trades no save of the holding would ever book, replaying them against
    its saves the way the gains timeline does: those up to the first save
    explain what it showed, later ones wait for a save whose move they add up
    to. With ``held_now``, today's save shows that many shares. ``slack`` is
    the room for rounding the asset's units leave (see ``quantity_slack``)."""
    records = list(history.records)
    if held_now is not None and today is not None:
        records = [record for record in records if record.day < today]
        records.append(HoldingRecord(today, held_now))
    trades = sorted(trades, key=lambda trade: trade.day)
    if not records:
        return trades
    first = records[0]
    later = [trade for trade in trades if trade.day > first.day]
    pending: list[LotTrade] = []
    anchor = _held(first, split_factor)
    previous = anchor
    position = 0
    for record in records[1:]:
        while position < len(later) and later[position].day <= record.day:
            if not pending:
                anchor = previous
            pending.append(later[position])
            position += 1
        held = _held(record, split_factor)
        if pending and held != previous:
            legs = [
                PendingLeg(
                    quantity=_signed(trade, split_factor),
                    day=trade.day,
                    kind=trade.kind,
                    cash=trade.cash if trade.incoming else -trade.cash,
                )
                for trade in pending
            ]
            remaining = held - anchor
            total = sum((leg.quantity for leg in legs), ZERO)
            if abs(total - remaining) <= quantity_tolerance(total, slack):
                chosen = set(range(len(legs)))
            else:
                chosen, _ = match_legs(legs, remaining, slack=slack)
            anchor += sum((legs[index].quantity for index in chosen), ZERO)
            pending = [
                trade for index, trade in enumerate(pending) if index not in chosen
            ]
        previous = held
    left = pending + later[position:]
    # a buy and a sale cancelling out settle without moving the holding
    if left and abs(
        sum((_signed(trade, split_factor) for trade in left), ZERO)
    ) <= quantity_tolerance(ZERO, slack):
        return []
    return left


def check_reconciles(
    history: HoldingHistory,
    trades: list[LotTrade],
    split_factor: SplitFactor = no_splits,
    today: Optional[dt.date] = None,
    held_now: Optional[Dezimal] = None,
    slack: Dezimal = SHARE_SLACK,
) -> None:
    """Refuses trades that would leave the gains timeline counting shares
    twice or waiting forever for a save that never shows them."""
    records = history.records
    if held_now is not None and today is not None:
        records = [record for record in records if record.day < today] + [
            HoldingRecord(today, held_now)
        ]
    if records:
        first = records[0]
        opening = sum(
            (
                _signed(trade, split_factor)
                for trade in trades
                if trade.day <= first.day
                and (history.absent_since is None or trade.day > history.absent_since)
            ),
            ZERO,
        )
        if opening > _held(first, split_factor) + quantity_tolerance(ZERO, slack):
            raise InvalidManualTrade(
                InvalidManualTradeReason.EXCEEDS_HISTORY,
                first.day,
                limit=_held(first, split_factor),
            )
    left = unconfirmed_trades(history, trades, split_factor, today, held_now, slack)
    if left:
        raise InvalidManualTrade(InvalidManualTradeReason.UNCONFIRMED, left[0].day)


def reconciles(
    history: HoldingHistory,
    trades: list[LotTrade],
    split_factor: SplitFactor = no_splits,
    today: Optional[dt.date] = None,
    held_now: Optional[Dezimal] = None,
    slack: Dezimal = SHARE_SLACK,
) -> bool:
    try:
        check_reconciles(history, trades, split_factor, today, held_now, slack)
    except InvalidManualTrade:
        return False
    return True


def check_new_holding_purchases(
    purchases: list[ManualPurchase],
    shares: Dezimal,
    history: HoldingHistory,
    today: dt.date,
    dust: Dezimal = SHARE_DUST,
) -> None:
    """Purchases of a holding being added: up to its shares, not in the
    future, and after any earlier time the entity held the asset. ``dust`` is
    what adding up typed amounts can be off by."""
    total = ZERO
    for purchase in purchases:
        if purchase.shares <= 0 or purchase.price < 0 or purchase.fees < 0:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        if purchase.date > today:
            raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today)
        # an earlier time the entity held the asset is reconciled already
        earlier = history.last_held
        if earlier is not None and earlier < today and purchase.date <= earlier:
            raise InvalidManualTrade(
                InvalidManualTradeReason.BEFORE_EARLIER_HOLDING, earlier
            )
        total += purchase.shares
    if total > shares + dust:
        raise InvalidManualTrade(
            InvalidManualTradeReason.PURCHASES_EXCEED_SHARES, limit=shares
        )


def _signed(trade: LotTrade, split_factor: SplitFactor) -> Dezimal:
    shares = trade.shares * split_factor(trade.day)
    return shares if trade.incoming else -shares


def purchase_windows(
    history: HoldingHistory,
    trades: Iterable[LotTrade],
    split_factor: SplitFactor = no_splits,
    dust: Dezimal = SHARE_DUST,
) -> list[PurchaseWindow]:
    """Where purchases completing the history of an existing holding fit: up
    to its first save, for the shares it showed, or after one change of the
    share count up to the next, for the increase no trade explains yet."""
    changes = history.changes()
    if not changes:
        return []
    trades = list(trades)

    def explained(after: Optional[dt.date], until: dt.date) -> Dezimal:
        return sum(
            (
                _signed(trade, split_factor)
                for trade in trades
                if (after is None or trade.day > after) and trade.day <= until
            ),
            ZERO,
        )

    def held(record: HoldingRecord) -> Dezimal:
        return record.shares * split_factor(record.day)

    windows: list[PurchaseWindow] = []
    first = changes[0]
    opening = held(first) - explained(history.absent_since, first.day)
    if opening > dust:
        windows.append(PurchaseWindow(history.absent_since, first.day, opening))
    for previous, change in zip(changes, changes[1:]):
        room = held(change) - held(previous) - explained(previous.day, change.day)
        if room > dust:
            windows.append(PurchaseWindow(previous.day, change.day, room))
    return windows


def check_history_purchases(
    purchases: list[ManualPurchase],
    windows: list[PurchaseWindow],
    today: dt.date,
    split_factor: SplitFactor = no_splits,
    dust: Dezimal = SHARE_DUST,
) -> None:
    room = {id(window): window.shares for window in windows}
    for purchase in purchases:
        if purchase.shares <= 0 or purchase.price < 0 or purchase.fees < 0:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        if purchase.date > today:
            raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today)
        window = next((w for w in windows if w.contains(purchase.date)), None)
        if window is None:
            raise InvalidManualTrade(
                InvalidManualTradeReason.OUTSIDE_HISTORY, purchase.date
            )
        room[id(window)] -= purchase.shares * split_factor(purchase.date)
        if room[id(window)] < -dust:
            raise InvalidManualTrade(
                InvalidManualTradeReason.EXCEEDS_HISTORY,
                window.until,
                limit=window.shares,
            )


@pydantic_dataclass
class TradeManualPositionRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    kind: TxType
    date: dt.date
    shares: Dezimal
    price: Dezimal
    fees: Dezimal = ZERO
    # work out the result without saving anything
    preview: bool = False
    # what was paid or received, when it was typed rather than shares times
    # price: it is kept as it is and the shares follow it
    amount: Optional[Dezimal] = None


@dataclass
class ManualTradeResult:
    kind: TxType
    shares: Dezimal
    # None when what the holding cost is not known
    initial_investment: Optional[Dezimal]
    average_buy_price: Optional[Dezimal]
    # None when there is no price for it
    market_value: Optional[Dezimal]
    closes_position: bool
    realized_gain: Optional[Dezimal] = None
    cost_sold: Optional[Dezimal] = None
    proceeds: Optional[Dezimal] = None
    # the entry after the save, None for a preview or a closed holding
    entry_id: Optional[UUID] = None
    transactions: ManualTransactionChanges = field(
        default_factory=ManualTransactionChanges.empty
    )


@pydantic_dataclass
class ManualHoldingRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID


@dataclass(frozen=True)
class HoldingLot:
    day: Optional[dt.date]
    shares: Dezimal
    # None for shares nothing says the cost of
    cost: Optional[Dezimal]
    tx_id: Optional[UUID] = None
    # received without paying for it
    received: bool = False


@dataclass(frozen=True)
class HoldingSale:
    day: dt.date
    shares: Dezimal
    proceeds: Dezimal
    cost: Optional[Dezimal]
    tx_id: Optional[UUID] = None


@dataclass
class ManualHoldingLots:
    shares: Dezimal
    # None when what the holding cost is not known
    cost: Optional[Dezimal]
    explained_shares: Dezimal
    unexplained_shares: Dezimal
    unexplained_unit_cost: Optional[Dezimal]
    unexplained_cost_estimated: bool
    excess_shares: Dezimal
    cost_mismatch: bool
    lots: list[HoldingLot]
    sales: list[HoldingSale]
    transaction_ids: list[UUID]
    first_recorded: Optional[dt.date]
    # trades changing the holding now have to be dated after this day
    trades_after: Optional[dt.date]
    purchase_windows: list[PurchaseWindow]


@pydantic_dataclass
class CompleteManualHistoryRequest:
    entity_id: UUID
    product_type: ProductType
    entry_id: UUID
    purchases: list[ManualPurchase]
    # when the purchases explain every share, take their cost for the holding
    update_cost: bool = False
    # work out the result without saving anything
    preview: bool = False


@dataclass
class CompleteManualHistoryResult:
    # the purchases (with the trades already recorded) explain every share
    explains_everything: bool
    # what those trades say the holding cost, and what it says now
    cost: Optional[Dezimal]
    current_cost: Optional[Dezimal]
    transactions: ManualTransactionChanges = field(
        default_factory=ManualTransactionChanges.empty
    )
    # the holding's id once saved, which changes when its cost is updated
    entry_id: Optional[UUID] = None
    # the id that save gave each entry of the product
    entry_ids: dict[UUID, UUID] = field(default_factory=dict)

    @property
    def can_update_cost(self) -> bool:
        if not self.explains_everything or self.cost is None:
            return False
        return self.current_cost is None or abs(
            self.cost - self.current_cost
        ) > Dezimal("0.005")


@dataclass
class ManualHoldingTransactionsSummary:
    entity_id: UUID
    entry_id: UUID
    product_type: ProductType
    transaction_ids: list[UUID]
    # whether some of its history can still be filled in with purchases
    can_complete_history: bool = False
