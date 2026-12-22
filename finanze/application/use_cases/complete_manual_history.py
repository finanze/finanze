from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.dezimal import Dezimal
from domain.global_position import ProductType, UpdatePositionRequest
from domain.manual_holding_entries import container_with, entry_with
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
from domain.trade_matching import quantity_dust
from domain.transactions import TxType
from domain.use_cases.complete_manual_history import CompleteManualHistory
from domain.use_cases.update_position import UpdatePosition


class CompleteManualHistoryImpl(CompleteManualHistory, AtomicUCMixin):
    """Records purchases explaining shares a hand-kept stock, fund or coin already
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
        if holding.product_type != ProductType.CRYPTO and any(
            purchase.received for purchase in request.purchases
        ):
            raise InvalidManualTrade(InvalidManualTradeReason.REWARD_NOT_ALLOWED)
        currency = holding.currency
        if not currency:
            raise InvalidManualTrade(InvalidManualTradeReason.MISSING_CURRENCY)
        entry = holding.entry
        state = await self._ledger.holding_state(holding)
        purchase_txs = [
            self._ledger.purchase_tx(
                holding.entity, holding.product_type, entry, purchase
            )
            for purchase in request.purchases
        ]
        # what was bought before a split tells whether the holding shows it
        split_factor = await self._ledger.split_factor(
            holding.product_type,
            holding.asset_key,
            state.transactions + purchase_txs,
            state.history,
        )
        dust = quantity_dust(holding.product_type)
        check_history_purchases(
            request.purchases,
            purchase_windows(state.history, state.trades, split_factor, dust),
            today(),
            split_factor,
            dust,
        )

        current_cost = holding.cost
        completed = build_lot_book(
            holding.shares,
            current_cost or Dezimal(0),
            state.trades
            + [
                LotTrade(
                    TxType.REWARD if purchase.received else TxType.BUY,
                    purchase.date,
                    purchase.shares,
                    purchase.amount_in(currency),
                    purchase.fees,
                )
                for purchase in request.purchases
            ],
            split_factor,
            dust,
        )
        explains_everything = (
            # the trades of an asset kept as several holdings, or of which some
            # have no known cost, do not say what this one cost
            state.lots_known
            and holding.shares_elsewhere is None
            and completed.consistent_within(dust)
            and completed.unexplained_shares <= dust
            and completed.explained_shares > 0
        )
        result = CompleteManualHistoryResult(
            explains_everything=explains_everything,
            cost=(
                round_money(completed.cost, currency)
                if explains_everything
                else current_cost
            ),
            current_cost=current_cost,
        )
        if request.preview:
            return result

        result.entry_id = entry.id
        if request.update_cost and result.can_update_cost:
            entries = holding.entries
            previous_ids = [saved_entry.id for saved_entry in entries]
            entries[holding.index] = entry_with(
                entry, holding.shares, result.cost, entry.market_value
            )
            container = container_with(
                holding.position.products[holding.product_type], entries
            )
            saved = await self._update_position.execute(
                UpdatePositionRequest(
                    products={holding.product_type: container},
                    entity_id=holding.entity.id,
                )
            )
            result.transactions.extend(saved.transactions)
            result.entry_id = entries[holding.index].id
            result.entry_ids = dict(
                zip(previous_ids, (saved_entry.id for saved_entry in entries))
            )

        result.transactions.created.extend(
            await self._ledger.save_transactions(holding.entity.id, purchase_txs)
        )
        return result
