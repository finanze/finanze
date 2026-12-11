from dataclasses import replace

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.global_position import ManualTransactionChanges, UpdatePositionRequest
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    InvalidManualTradeReason,
    check_history_purchases,
    purchase_windows,
)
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
    ) -> ManualTransactionChanges:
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

        changes = ManualTransactionChanges.empty()
        entry = holding.entry
        if request.update_cost:
            completed = build_lot_book(
                entry.shares,
                entry.initial_investment,
                state.trades
                + [
                    LotTrade(
                        TxType.BUY,
                        purchase.date,
                        purchase.shares,
                        purchase.amount,
                        purchase.fees,
                    )
                    for purchase in request.purchases
                ],
                state.split_factor,
            )
            if (
                completed.consistent
                and completed.explained_shares == entry.shares
                and completed.cost != entry.initial_investment
            ):
                entries = list(holding.entries)
                entries[holding.index] = replace(
                    entry,
                    initial_investment=completed.cost,
                    average_buy_price=completed.cost / entry.shares,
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
                changes.extend(saved.transactions)

        changes.created.extend(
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
                    )
                    for purchase in request.purchases
                ],
            )
        )
        return changes
