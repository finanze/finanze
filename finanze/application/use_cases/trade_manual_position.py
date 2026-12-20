from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.manual_holding_changes import (
    save_holding,
    trade_amount,
    trade_outcome,
)
from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.dezimal import Dezimal
from domain.global_position import ManualTransactionChanges
from domain.manual_holdings import (
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualTradeResult,
    TradeManualPositionRequest,
    check_reconciles,
    check_trade_day,
)
from domain.manual_lots import LotTrade
from domain.trade_matching import quantity_slack
from domain.transactions import HOLDING_TRADE_TX_TYPES
from domain.use_cases.trade_manual_position import TradeManualPosition
from domain.use_cases.update_position import UpdatePosition


class TradeManualPositionImpl(TradeManualPosition, AtomicUCMixin):
    """Buys more of, or sells, a hand-kept stock, fund or coin, or adds units of
    a coin received without paying: the holding and its transaction change in the
    same save."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        update_position: UpdatePosition,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._ledger = holding_ledger
        self._update_position = update_position

    async def execute(self, request: TradeManualPositionRequest) -> ManualTradeResult:
        if request.kind not in HOLDING_TRADE_TX_TYPES:
            raise ValueError(f"Only buys, sales and rewards, not {request.kind.value}")
        if (
            request.shares <= 0
            or request.price < 0
            or request.fees < 0
            or (request.amount is not None and request.amount < 0)
        ):
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)

        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        state = await self._ledger.holding_state(holding)
        check_trade_day(state.history, request.kind, request.date, today())
        result = trade_outcome(
            holding,
            state,
            request.kind,
            request.date,
            request.shares,
            request.price,
            request.fees,
            request.amount,
        )
        check_reconciles(
            state.history,
            state.trades
            + [
                LotTrade(
                    request.kind,
                    request.date,
                    request.shares,
                    trade_amount(
                        request.shares,
                        request.price,
                        request.amount,
                        holding.currency,
                    ),
                    request.fees,
                )
            ],
            state.split_factor,
            today(),
            # the saves show every holding of the asset together
            held_now=result.shares + (holding.shares_elsewhere or Dezimal(0)),
            slack=quantity_slack(holding.product_type),
        )
        if request.preview:
            return result

        saved, entry_id = await save_holding(
            self._update_position,
            holding,
            result.shares,
            result.initial_investment,
            result.market_value,
        )
        created = await self._ledger.save_transactions(
            holding.entity.id,
            [
                self._ledger.trade_tx(
                    holding.entity,
                    holding.product_type,
                    holding.entry,
                    request.kind,
                    request.date,
                    request.shares,
                    request.price,
                    request.fees,
                    request.amount,
                )
            ],
        )
        changes = ManualTransactionChanges.empty()
        changes.extend(saved.transactions)
        changes.created.extend(created)
        result.transactions = changes
        result.entry_id = entry_id
        return result
