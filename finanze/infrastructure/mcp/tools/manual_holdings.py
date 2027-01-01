from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    ManualHoldingRequest,
    TradeManualPositionRequest,
)
from domain.transactions import TxType
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from infrastructure.controller.mappers.manual_holding_mapper import (
    map_history_result,
    map_lots,
    map_trade_result,
)
from infrastructure.mcp.registry import ToolRegistry
from infrastructure.mcp.use_cases import McpUseCases

EntityId = Annotated[UUID, Field(description="Entity of the holding.")]
EntryId = Annotated[
    UUID,
    Field(
        description="Stock, fund or crypto entry ID, from get_positions with real=false."
    ),
]
HoldingType = Literal["STOCK_ETF", "FUND", "CRYPTO"]

_REASONS = {
    "NOT_POSITIVE": "Shares must be positive and price and fees not negative.",
    "IN_FUTURE": "The date cannot be in the future.",
    "BEFORE_FIRST_RECORD": "Trades changing the holding must be dated after {date}, when it was first saved. Use complete_manual_history for older purchases.",
    "BEFORE_PURCHASE": "The date cannot be before {date}, when the investment was made.",
    "BEFORE_LAST_MOVEMENT": "The investment cannot end before its last movement, on {date}.",
    "SALE_BEFORE_FIRST_RECORD": "A sale cannot be dated before {date}, when the holding was first saved.",
    "UNCONFIRMED": "No saved position shows the trade of {date}, so the gains would never count it. Let it change the holding (trade_manual_position, or update_position on), or date it where the share count changed.",
    "BEFORE_EARLIER_HOLDING": "The entity held this asset until {date}; purchases must be dated after that.",
    "MORE_THAN_HELD": "Cannot sell more than the {limit} shares held.",
    "PURCHASES_EXCEED_SHARES": "The purchases add up to more than the {limit} shares held.",
    "OUTSIDE_HISTORY": "No save of the holding can show a purchase on {date}. Check purchase_windows in get_manual_holding_lots.",
    "EXCEEDS_HISTORY": "Purchases up to {date} can explain at most {limit} shares.",
    "NOT_HELD": "The holding is not held.",
    "REWARD_NOT_ALLOWED": "Only more units of a CRYPTO holding can be received without paying for them.",
    "MISSING_CURRENCY": "The holding has no currency yet. Set its investment_currency and what it cost first.",
    "RATE_UNAVAILABLE": "There is no exchange rate to bring every transaction of the holding to its currency. Try again later, or record them in the same currency.",
}


def trade_error(error: InvalidManualTrade) -> ToolError:
    message = _REASONS.get(error.reason.value, error.reason.value)
    return ToolError(
        message.format(
            date=error.day.isoformat() if error.day else "",
            limit=error.limit if error.limit is not None else "",
        )
    )


class PurchaseInput(BaseModel):
    date: date
    shares: Decimal = Field(gt=0)
    price: Decimal = Field(ge=0, description="Price per share.")
    fees: Decimal = Field(default=Decimal(0), ge=0)
    amount: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="What was paid, when known exactly; kept as it is.",
    )
    received: bool = Field(
        default=False,
        description="CRYPTO only: received without paying for it (staking, airdrop). Recorded as a REWARD that cost nothing; price is then what a unit was worth that day, or 0.",
    )

    def to_domain(self) -> ManualPurchase:
        return ManualPurchase(
            date=self.date,
            shares=Dezimal(self.shares),
            price=Dezimal(self.price),
            fees=Dezimal(self.fees),
            amount=Dezimal(self.amount) if self.amount is not None else None,
            received=self.received,
        )


def register(registry: ToolRegistry, ucs: McpUseCases):
    @registry.read("Get manual holding lots", category="positions")
    async def get_manual_holding_lots(
        entity_id: EntityId, product_type: HoldingType, entry_id: EntryId
    ):
        """First in, first out lots of a manually tracked stock, ETF, fund or coin: which shares its purchases explain (shares without history come first, at the cost the holding implies), past sales with their realised gain, its transactions, the day after which new trades must be dated (trades_after) and where purchases completing its history fit (purchase_windows)."""
        lots = await ucs.get_manual_holding_lots.execute(
            ManualHoldingRequest(
                entity_id=entity_id,
                product_type=ProductType(product_type),
                entry_id=entry_id,
            )
        )
        return map_lots(lots)

    @registry.write("Trade manual holding", category="positions")
    async def trade_manual_position(
        entity_id: EntityId,
        product_type: HoldingType,
        entry_id: EntryId,
        kind: Annotated[
            Literal["BUY", "SELL", "REWARD"],
            Field(
                description="Buy more, sell, or (CRYPTO only) add units received without paying for them, as staking or an airdrop."
            ),
        ],
        shares: Annotated[Decimal, Field(gt=0)],
        price: Annotated[
            Decimal,
            Field(
                ge=0,
                description="Price per share. For a REWARD, what a unit was worth that day, or 0 when not known.",
            ),
        ],
        trade_date: Annotated[
            date,
            Field(
                description="Trade day, not in the future and after trades_after from get_manual_holding_lots."
            ),
        ],
        fees: Annotated[Decimal, Field(ge=0)] = Decimal(0),
        preview: Annotated[
            bool, Field(description="Only work out the result, save nothing.")
        ] = False,
    ):
        """Buy more of, or sell, a manually tracked stock, ETF, fund or coin. Updates its shares, invested amount (sales take the oldest lots first) and market value, and records the BUY, SELL or REWARD transaction in the same save. Selling every share closes the holding. Entry IDs change after every save."""
        try:
            result = await ucs.trade_manual_position.execute(
                TradeManualPositionRequest(
                    entity_id=entity_id,
                    product_type=ProductType(product_type),
                    entry_id=entry_id,
                    kind=TxType(kind),
                    date=trade_date,
                    shares=Dezimal(shares),
                    price=Dezimal(price),
                    fees=Dezimal(fees),
                    preview=preview,
                )
            )
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return map_trade_result(result)

    @registry.write("Complete manual holding history", category="positions")
    async def complete_manual_history(
        entity_id: EntityId,
        product_type: HoldingType,
        entry_id: EntryId,
        purchases: Annotated[list[PurchaseInput], Field(min_length=1, max_length=50)],
        update_cost: Annotated[
            bool,
            Field(
                description="When the purchases explain every share, also set the holding's invested amount to what they cost."
            ),
        ] = False,
        preview: Annotated[
            bool,
            Field(
                description="Only check the purchases and work out the cost they give the holding (cost, current_cost, can_update_cost), save nothing."
            ),
        ] = False,
    ):
        """Record purchases that explain shares a manually tracked stock, ETF, fund or coin already holds, so its gains count from when it was bought. They must fit the purchase_windows from get_manual_holding_lots: dated up to its first save for what it held then, or between two saves where the share count grew. The holding itself does not change unless update_cost."""
        try:
            result = await ucs.complete_manual_history.execute(
                CompleteManualHistoryRequest(
                    entity_id=entity_id,
                    product_type=ProductType(product_type),
                    entry_id=entry_id,
                    purchases=[purchase.to_domain() for purchase in purchases],
                    update_cost=update_cost,
                    preview=preview,
                )
            )
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return map_history_result(result)
