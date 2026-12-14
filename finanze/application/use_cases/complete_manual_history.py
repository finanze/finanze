from dataclasses import replace

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.dezimal import Dezimal
from domain.global_position import UpdatePositionRequest
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    CompleteManualHistoryResult,
    InvalidManualTrade,
    InvalidManualTradeReason,
    check_history_purchases,
    purchase_windows,
)
from domain.money import round_money
from domain.manual_lots import LotTrade, build_lot_book
from domain.transactions import TxType
from domain.use_cases.complete_manual_history import CompleteManualHistory
from domain.use_cases.update_position import UpdatePosition


class CompleteManualHistoryImpl(CompleteManualHistory, AtomicUCMixin):
    """Records purchases explaining shares a hand-kept stock or fund already
    holds, where its saves leave room for them. The holding stays as it is,
    unless asked to take the cost of purchases that explain all of it."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        update_position: UpdatePosition,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._ledger = holding_ledger
        self._update_position = update_position

    async def execute(
        self, request: CompleteManualHistoryRequest
    ) -> CompleteManualHistoryResult:
        if not request.purchases:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        state = await self._ledger.holding_state(holding)
        check_history_purchases(
            request.purchases,
            purchase_windows(state.history, state.trades, state.split_factor),
            today(),
            state.split_factor,
        )

        entry = holding.entry
        current_cost = entry.initial_investment or Dezimal(0)
        completed = build_lot_book(
            entry.shares,
            current_cost,
            state.trades
            + [
                LotTrade(
                    TxType.BUY,
                    purchase.date,
                    purchase.shares,
                    purchase.amount_in(entry.currency),
                    purchase.fees,
                )
                for purchase in request.purchases
            ],
            state.split_factor,
        )
        explains_everything = (
            completed.consistent
            and completed.unexplained_shares == 0
            and completed.explained_shares > 0
        )
        result = CompleteManualHistoryResult(
            explains_everything=explains_everything,
            cost=(
                round_money(completed.cost, entry.currency)
                if explains_everything
                else current_cost
            ),
            current_cost=current_cost,
        )
        if request.preview:
            return result

        result.entry_id = entry.id
        if request.update_cost and result.can_update_cost:
            entries = list(holding.entries)
            entries[holding.index] = replace(
                entry,
                initial_investment=result.cost,
                average_buy_price=result.cost / entry.shares,
            )
            container = type(holding.position.products[holding.product_type])(
                entries=entries
            )
            saved = await self._update_position.execute(
                UpdatePositionRequest(
                    products={holding.product_type: container},
                    entity_id=holding.entity.id,
                )
            )
            result.transactions.extend(saved.transactions)
            result.entry_id = container.entries[holding.index].id

        result.transactions.created.extend(
            await self._ledger.save_transactions(
                holding.entity.id,
                [
                    self._ledger.trade_tx(
                        holding.entity,
                        holding.product_type,
                        entry,
                        TxType.BUY,
                        purchase.date,
                        purchase.shares,
                        purchase.price,
                        purchase.fees,
                        purchase.amount,
                    )
                    for purchase in request.purchases
                ],
            )
        )
        return result
