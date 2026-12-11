"""How a trade, or a change to one, moves a hand-kept stock or fund."""

from dataclasses import dataclass, replace
from datetime import date
from typing import Iterable, Optional
from uuid import UUID

from application.use_cases.manual_holdings_common import (
    HoldingState,
    ManualHolding,
    ManualHoldingLedger,
)
from domain.dezimal import Dezimal
from domain.global_position import UpdatePositionRequest, UpdatePositionResult
from domain.manual_holdings import (
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualTradeResult,
)
from domain.manual_lots import LotTrade, replay_lots
from domain.transactions import TxType
from domain.use_cases.update_position import UpdatePosition

# below this many shares a holding is sold out
SOLD_OUT = Dezimal("0.000001")


def trade_outcome(
    holding: ManualHolding,
    state: HoldingState,
    kind: TxType,
    day: date,
    shares: Dezimal,
    price: Dezimal,
    fees: Dezimal,
) -> ManualTradeResult:
    """The holding after buying or selling ``shares`` at ``price`` on ``day``,
    worked out the same way for a preview and for the save."""
    entry = holding.entry
    held_cost = entry.initial_investment or Dezimal(0)
    # the trade's shares in today's units
    traded = shares * state.split_factor(day)
    amount = shares * price
    realized = cost_sold = proceeds = None
    if kind == TxType.SELL:
        if traded > entry.shares + SOLD_OUT:
            raise InvalidManualTrade(
                InvalidManualTradeReason.MORE_THAN_HELD, limit=entry.shares
            )
        sale = state.book.preview_sale(min(traded, entry.shares), amount, fees)
        new_shares = entry.shares - traded
        if new_shares <= SOLD_OUT:
            new_shares = Dezimal(0)
        cost_sold = sale.cost
        proceeds = sale.proceeds
        realized = sale.gain
        new_cost = held_cost - cost_sold if new_shares > 0 else Dezimal(0)
    elif kind == TxType.BUY:
        new_shares = entry.shares + traded
        new_cost = held_cost + amount + fees
    else:
        raise ValueError(f"Only buys and sales, not {kind.value}")
    return ManualTradeResult(
        kind=kind,
        shares=new_shares,
        initial_investment=new_cost,
        average_buy_price=new_cost / new_shares if new_shares > 0 else None,
        market_value=ManualHoldingLedger.market_value_after(
            entry, new_shares, price, day
        ),
        closes_position=new_shares == 0,
        realized_gain=realized,
        cost_sold=cost_sold,
        proceeds=proceeds,
    )


@dataclass(frozen=True)
class HoldingFigures:
    shares: Dezimal
    cost: Dezimal
    market_value: Dezimal

    @property
    def closes(self) -> bool:
        return self.shares <= SOLD_OUT


def revalued(
    holding: ManualHolding,
    state: HoldingState,
    trades: Iterable[LotTrade],
    keep_shares: bool,
) -> HoldingFigures:
    """The holding once its trades become ``trades``. The shares no purchase
    explains keep their cost, so only the difference the trades make moves
    the holding; with ``keep_shares`` its share count stays as it is."""
    entry = holding.entry
    book = state.book
    before = replay_lots(
        book.unexplained_shares,
        book.unexplained_unit_cost,
        state.trades,
        state.split_factor,
    )
    after = replay_lots(
        book.unexplained_shares,
        book.unexplained_unit_cost,
        trades,
        state.split_factor,
    )
    held_cost = entry.initial_investment or Dezimal(0)
    if keep_shares:
        if after.shares != before.shares:
            # the share count stays, so the cost only follows the same shares
            return HoldingFigures(entry.shares, held_cost, entry.market_value)
        cost = held_cost + after.cost - before.cost
        return HoldingFigures(entry.shares, cost, entry.market_value)
    shares = entry.shares + after.shares - before.shares
    if shares < -SOLD_OUT:
        raise InvalidManualTrade(
            InvalidManualTradeReason.MORE_THAN_HELD, limit=entry.shares
        )
    if shares <= SOLD_OUT:
        return HoldingFigures(Dezimal(0), Dezimal(0), Dezimal(0))
    cost = held_cost + after.cost - before.cost
    unit_price = (
        entry.market_value / entry.shares if entry.shares and entry.shares > 0 else None
    )
    market_value = shares * unit_price if unit_price is not None else cost
    return HoldingFigures(shares, cost, market_value)


async def save_holding(
    update_position: UpdatePosition,
    holding: ManualHolding,
    shares: Dezimal,
    cost: Dezimal,
    market_value: Dezimal,
) -> tuple[UpdatePositionResult, Optional[UUID]]:
    """Saves the holding with new figures, or without it once sold out.
    Returns the save and the entry's new id."""
    entries = list(holding.entries)
    closes = shares <= SOLD_OUT
    if closes:
        del entries[holding.index]
    else:
        entries[holding.index] = replace(
            holding.entry,
            shares=shares,
            initial_investment=cost,
            average_buy_price=cost / shares,
            market_value=market_value,
        )
    container = type(holding.position.products[holding.product_type])(entries=entries)
    saved = await update_position.execute(
        UpdatePositionRequest(
            products={holding.product_type: container},
            entity_id=holding.entity.id,
        )
    )
    return saved, None if closes else container.entries[holding.index].id
