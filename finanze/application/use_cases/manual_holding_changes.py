"""How a trade, or a change to one, moves a hand-kept stock, fund or coin."""

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional
from uuid import UUID

from application.use_cases.manual_holdings_common import (
    HoldingState,
    ManualHolding,
    ManualHoldingLedger,
)
from domain.dezimal import Dezimal
from domain.global_position import (
    CryptoCurrencyPosition,
    ProductType,
    UpdatePositionRequest,
    UpdatePositionResult,
)
from domain.manual_holding_entries import container_with, entry_with
from domain.manual_holdings import (
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualTradeResult,
)
from domain.manual_lots import LotTrade, replay_lots
from domain.money import round_money
from domain.trade_matching import quantity_dust
from domain.transactions import TxType
from domain.use_cases.update_position import UpdatePosition


def trade_amount(
    shares: Dezimal,
    price: Dezimal,
    amount: Optional[Dezimal],
    currency: Optional[str],
) -> Dezimal:
    """What a trade moves: the amount typed as it is, or shares times price,
    in the currency's precision."""
    return round_money(amount if amount is not None else shares * price, currency)


def trade_outcome(
    holding: ManualHolding,
    state: HoldingState,
    kind: TxType,
    day: date,
    shares: Dezimal,
    price: Dezimal,
    fees: Dezimal,
    amount: Optional[Dezimal] = None,
) -> ManualTradeResult:
    """The holding after buying or selling ``shares`` at ``price`` on ``day``,
    worked out the same way for a preview and for the save. Money comes out
    in the currency's precision. What a holding of unknown cost costs stays
    unknown: a purchase only says what its own shares did."""
    held = holding.shares
    held_cost = holding.cost
    currency = holding.currency
    if not currency:
        raise InvalidManualTrade(InvalidManualTradeReason.MISSING_CURRENCY)
    sold_out = quantity_dust(holding.product_type)
    # the trade's shares in today's units
    traded = shares * state.split_factor(day)
    amount = trade_amount(shares, price, amount, currency)
    realized = cost_sold = proceeds = None
    if kind == TxType.SELL:
        if traded > held + sold_out:
            raise InvalidManualTrade(
                InvalidManualTradeReason.MORE_THAN_HELD, limit=held
            )
        new_shares = held - traded
        if new_shares <= sold_out:
            new_shares = Dezimal(0)
        sale = state.book.preview_sale(min(traded, held), amount, fees)
        proceeds = round_money(sale.proceeds, currency)
        new_cost = Dezimal(0) if new_shares == 0 else None
        if held_cost is not None:
            if not state.lots_known:
                raise InvalidManualTrade(InvalidManualTradeReason.RATE_UNAVAILABLE)
            cost_sold = round_money(sale.cost, currency)
            realized = proceeds - cost_sold
            if new_shares > 0:
                new_cost = round_money(held_cost - cost_sold, currency)
    elif kind == TxType.BUY:
        new_shares = held + traded
        new_cost = (
            round_money(held_cost + amount + fees, currency)
            if held_cost is not None
            else None
        )
    elif kind == TxType.REWARD:
        if holding.product_type != ProductType.CRYPTO:
            raise InvalidManualTrade(InvalidManualTradeReason.REWARD_NOT_ALLOWED)
        new_shares = held + traded
        new_cost = held_cost
    else:
        raise ValueError(f"Only buys, sales and rewards, not {kind.value}")
    return ManualTradeResult(
        kind=kind,
        shares=new_shares,
        initial_investment=new_cost,
        average_buy_price=(
            new_cost / new_shares if new_cost is not None and new_shares > 0 else None
        ),
        market_value=_rounded_value(
            holding,
            ManualHoldingLedger.market_value_after(
                holding.entry, new_shares, price, day
            ),
        ),
        closes_position=new_shares == 0,
        realized_gain=realized,
        cost_sold=cost_sold,
        proceeds=proceeds,
    )


def _rounded_value(
    holding: ManualHolding, value: Optional[Dezimal]
) -> Optional[Dezimal]:
    """The holding's value in the precision of the currency it is valued in."""
    if value is None:
        return None
    return round_money(value, holding.entry.currency or holding.currency)


@dataclass(frozen=True)
class HoldingFigures:
    shares: Dezimal
    cost: Optional[Dezimal]
    market_value: Optional[Dezimal]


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
    held, held_cost = holding.shares, holding.cost
    market_value = entry.market_value
    dust = quantity_dust(holding.product_type)
    book = state.book
    before, after = (
        replay_lots(
            book.unexplained_shares,
            book.unexplained_unit_cost,
            these,
            state.split_factor,
            dust,
        )
        for these in (state.trades, trades)
    )

    def moved_cost(left: Dezimal) -> Optional[Dezimal]:
        if held_cost is None or held <= 0:
            return held_cost
        if not state.lots_known:
            return round_money(held_cost * left / held, holding.currency)
        # trades edited after others were corrected by hand can be worth more
        # than the holding says it cost, which is never less than nothing
        return max(
            round_money(held_cost + after.cost - before.cost, holding.currency),
            Dezimal(0),
        )

    if keep_shares:
        if after.shares != before.shares:
            # the share count stays, so the cost only follows the same shares
            return HoldingFigures(held, held_cost, market_value)
        return HoldingFigures(held, moved_cost(held), market_value)
    shares = held + after.shares - before.shares
    if shares < -dust:
        raise InvalidManualTrade(InvalidManualTradeReason.MORE_THAN_HELD, limit=held)
    if shares <= dust:
        return HoldingFigures(Dezimal(0), Dezimal(0), Dezimal(0))
    cost = moved_cost(shares)
    if market_value is not None and held > 0:
        market_value = _rounded_value(holding, shares * market_value / held)
    elif not isinstance(entry, CryptoCurrencyPosition):
        market_value = cost
    return HoldingFigures(shares, cost, market_value)


async def save_holding(
    update_position: UpdatePosition,
    holding: ManualHolding,
    shares: Dezimal,
    cost: Optional[Dezimal],
    market_value: Optional[Dezimal],
) -> tuple[UpdatePositionResult, Optional[UUID]]:
    """Saves the holding with new figures, or without it once sold out.
    Returns the save and the entry's new id."""
    entries = holding.entries
    closes = shares <= quantity_dust(holding.product_type)
    if closes:
        del entries[holding.index]
        saved_entry = None
    else:
        saved_entry = entry_with(holding.entry, shares, cost, market_value)
        entries[holding.index] = saved_entry
    container = container_with(holding.position.products[holding.product_type], entries)
    saved = await update_position.execute(
        UpdatePositionRequest(
            products={holding.product_type: container},
            entity_id=holding.entity.id,
        )
    )
    # the save gives every entry a new id
    return saved, saved_entry.id if saved_entry is not None else None
