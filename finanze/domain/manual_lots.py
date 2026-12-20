"""First in, first out lots of a manually tracked holding.

The holding itself (shares and invested amount) is the source of truth. Its
buy and sell transactions explain part of it as dated lots; whatever no
purchase explains counts as the oldest lot, at the cost the holding implies
for it. Sales consume lots oldest first, which gives their realised gain and
the cost of what is left. Units received as a reward are a lot that cost
nothing.

Shares are compared in today's units: a trade's shares are multiplied by the
splits that happened after it.
"""

from dataclasses import dataclass, field, replace
from datetime import date
from typing import Callable, Iterable, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.trade_matching import SHARE_DUST
from domain.transactions import (
    HOLDING_INFLOW_TX_TYPES,
    HOLDING_TRADE_TX_TYPES,
    TxType,
)

ZERO = Dezimal(0)

SplitFactor = Callable[[date], Dezimal]


def no_splits(_: date) -> Dezimal:
    return Dezimal(1)


def split_factor_from(splits: dict[date, Dezimal]) -> SplitFactor:
    """Shares held on a day, times this, are the same shares in today's units."""

    def factor(day: date) -> Dezimal:
        ratio = Dezimal(1)
        for split_day, split_ratio in splits.items():
            if day < split_day and split_ratio > 0:
                ratio *= split_ratio
        return ratio

    return factor


@dataclass(frozen=True)
class LotTrade:
    """A buy, sale or reward of the holding."""

    kind: TxType
    day: date
    shares: Dezimal
    amount: Dezimal
    fees: Dezimal = ZERO
    tx_id: Optional[UUID] = None

    def __post_init__(self):
        if self.kind not in HOLDING_TRADE_TX_TYPES:
            raise ValueError(
                f"Lots only follow buys, sales and rewards, not {self.kind}"
            )

    @property
    def incoming(self) -> bool:
        return self.kind in HOLDING_INFLOW_TX_TYPES

    @property
    def cash(self) -> Dezimal:
        """What a buy cost or a sale brought in, fees included. A reward is
        never paid for, whatever it was worth."""
        if self.kind == TxType.REWARD:
            return ZERO
        if self.kind == TxType.BUY:
            return self.amount + self.fees
        return self.amount - self.fees


@dataclass
class Lot:
    # None for the shares no purchase explains
    day: Optional[date]
    shares: Dezimal
    cost: Dezimal
    tx_id: Optional[UUID] = None
    # received without paying for it
    received: bool = False

    @property
    def explained(self) -> bool:
        return self.day is not None

    @property
    def unit_cost(self) -> Optional[Dezimal]:
        return self.cost / self.shares if self.shares > 0 else None


@dataclass(frozen=True)
class LotSale:
    day: date
    shares: Dezimal
    proceeds: Dezimal
    cost: Dezimal
    tx_id: Optional[UUID] = None

    @property
    def gain(self) -> Dezimal:
        return self.proceeds - self.cost


@dataclass(frozen=True)
class SaleOutcome:
    shares: Dezimal
    proceeds: Dezimal
    cost: Dezimal
    shares_left: Dezimal
    cost_left: Dezimal

    @property
    def gain(self) -> Dezimal:
        return self.proceeds - self.cost


@dataclass(frozen=True)
class PurchaseOutcome:
    shares: Dezimal
    cost: Dezimal

    @property
    def average_price(self) -> Optional[Dezimal]:
        return self.cost / self.shares if self.shares > 0 else None


@dataclass
class LotBook:
    # lots still held, oldest first
    lots: list[Lot]
    sales: list[LotSale] = field(default_factory=list)
    # shares held before any recorded trade that no purchase explains
    unexplained_shares: Dezimal = ZERO
    unexplained_unit_cost: Dezimal = ZERO
    # no shares of that lot are left to tell its cost, so it is the average
    unexplained_cost_estimated: bool = False
    # the transactions add up to more shares than are held
    excess_shares: Dezimal = ZERO
    # sales of shares the book did not have at that point
    oversold_shares: Dezimal = ZERO
    # the explained lots cost more than the holding says it cost
    cost_mismatch: bool = False
    # below this many shares a lot is spent
    dust: Dezimal = SHARE_DUST

    @property
    def shares(self) -> Dezimal:
        return sum((lot.shares for lot in self.lots), ZERO)

    @property
    def cost(self) -> Dezimal:
        return sum((lot.cost for lot in self.lots), ZERO)

    @property
    def average_price(self) -> Optional[Dezimal]:
        shares = self.shares
        return self.cost / shares if shares > 0 else None

    @property
    def explained_shares(self) -> Dezimal:
        return sum((lot.shares for lot in self.lots if lot.explained), ZERO)

    @property
    def consistent(self) -> bool:
        return self.excess_shares == 0 and self.oversold_shares == 0

    def consistent_within(self, dust: Dezimal) -> bool:
        return self.excess_shares <= dust and self.oversold_shares <= dust

    def preview_sale(
        self, shares: Dezimal, amount: Dezimal, fees: Dezimal = ZERO
    ) -> SaleOutcome:
        """Selling ``shares`` (today's units) for ``amount`` before ``fees``."""
        if shares <= 0:
            raise ValueError("A sale needs a positive number of shares")
        if shares > self.shares + self.dust:
            raise ValueError("Cannot sell more shares than are held")
        lots = [replace(lot) for lot in self.lots]
        cost, missing = _consume(lots, shares, self.dust)
        return SaleOutcome(
            shares=shares,
            proceeds=amount - fees,
            cost=cost,
            shares_left=sum((lot.shares for lot in lots), ZERO),
            cost_left=sum((lot.cost for lot in lots), ZERO),
        )

    def preview_purchase(
        self, shares: Dezimal, amount: Dezimal, fees: Dezimal = ZERO
    ) -> PurchaseOutcome:
        if shares <= 0:
            raise ValueError("A purchase needs a positive number of shares")
        return PurchaseOutcome(
            shares=self.shares + shares, cost=self.cost + amount + fees
        )


def _consume(
    lots: list[Lot], shares: Dezimal, dust: Dezimal = SHARE_DUST
) -> tuple[Dezimal, Dezimal]:
    """Takes ``shares`` from the oldest lots. Returns their cost and the shares
    there were no lots for."""
    remaining = shares
    cost = ZERO
    for lot in lots:
        if remaining <= 0:
            break
        if lot.shares <= 0:
            continue
        taken = min(lot.shares, remaining)
        taken_cost = lot.cost * taken / lot.shares
        lot.shares -= taken
        lot.cost -= taken_cost
        if lot.shares <= dust:
            lot.shares = ZERO
            lot.cost = ZERO
        cost += taken_cost
        remaining -= taken
    lots[:] = [lot for lot in lots if lot.shares > 0]
    return cost, max(remaining, ZERO)


def _ordered(trades: Iterable[LotTrade]) -> list[LotTrade]:
    # stable: trades of the same day keep the order they were given in
    return sorted(trades, key=lambda trade: trade.day)


def replay_lots(
    unexplained_shares: Dezimal,
    unexplained_unit_cost: Dezimal,
    trades: Iterable[LotTrade],
    split_factor: SplitFactor = no_splits,
    dust: Dezimal = SHARE_DUST,
) -> LotBook:
    """Lots left after ``trades``, starting from the unexplained lot."""
    lots: list[Lot] = []
    if unexplained_shares > 0:
        lots.append(
            Lot(
                day=None,
                shares=unexplained_shares,
                cost=unexplained_shares * unexplained_unit_cost,
            )
        )
    sales: list[LotSale] = []
    oversold = ZERO
    for trade in _ordered(trades):
        shares = trade.shares * split_factor(trade.day)
        if shares <= 0:
            continue
        if trade.incoming:
            lots.append(
                Lot(
                    day=trade.day,
                    shares=shares,
                    cost=trade.cash,
                    tx_id=trade.tx_id,
                    received=trade.kind == TxType.REWARD,
                )
            )
            continue
        cost, missing = _consume(lots, shares, dust)
        oversold += missing
        sales.append(
            LotSale(
                day=trade.day,
                shares=shares,
                proceeds=trade.cash,
                cost=cost,
                tx_id=trade.tx_id,
            )
        )
    return LotBook(
        lots=lots,
        sales=sales,
        unexplained_shares=max(unexplained_shares, ZERO),
        unexplained_unit_cost=unexplained_unit_cost,
        oversold_shares=oversold,
        dust=dust,
    )


def build_lot_book(
    held_shares: Dezimal,
    held_cost: Dezimal,
    trades: Iterable[LotTrade],
    split_factor: SplitFactor = no_splits,
    dust: Dezimal = SHARE_DUST,
) -> LotBook:
    """Lots of a holding of ``held_shares`` that cost ``held_cost``, as its
    ``trades`` explain them."""
    trades = _ordered(trades)
    net = sum(
        (
            trade.shares * split_factor(trade.day) * (1 if trade.incoming else -1)
            for trade in trades
        ),
        ZERO,
    )
    unexplained = held_shares - net
    excess = max(-unexplained, ZERO)
    unexplained = max(unexplained, ZERO)

    # the unexplained lot goes first, so its cost only moves what is left of it
    book = replay_lots(unexplained, ZERO, trades, split_factor, dust)
    if excess > 0:
        _consume(book.lots, excess, dust)
    left_unexplained = sum((lot.shares for lot in book.lots if not lot.explained), ZERO)
    explained_cost = sum((lot.cost for lot in book.lots if lot.explained), ZERO)

    estimated = False
    mismatch = False
    if left_unexplained > 0:
        unit_cost = (held_cost - explained_cost) / left_unexplained
        if unit_cost < 0:
            unit_cost = ZERO
            mismatch = True
    else:
        estimated = unexplained > 0
        unit_cost = held_cost / held_shares if held_shares > 0 else ZERO
        # every share is explained, so the holding should cost what they did
        mismatch = held_shares > 0 and abs(explained_cost - held_cost) > Dezimal("0.01")

    book = replay_lots(unexplained, unit_cost, trades, split_factor, dust)
    if excess > 0:
        _consume(book.lots, excess, dust)
    book.excess_shares = excess
    book.unexplained_cost_estimated = estimated
    book.cost_mismatch = mismatch
    return book
