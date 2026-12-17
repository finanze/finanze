from typing import Optional
from uuid import UUID

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_holding_changes import revalued, save_holding
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.exception.exceptions import TransactionNotFound
from domain.fetch_record import DataSource
from domain.manual_holding_entries import HOLDING_TX_CLASSES, tx_asset_key
from domain.transactions import HOLDING_TRADE_TX_TYPES
from domain.use_cases.delete_manual_transaction import DeleteManualTransaction
from domain.use_cases.update_position import UpdatePosition


class DeleteManualTransactionImpl(DeleteManualTransaction, AtomicUCMixin):
    def __init__(
        self,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        transaction_handler_port: TransactionHandlerPort,
        holding_ledger: Optional[ManualHoldingLedger] = None,
        update_position: Optional[UpdatePosition] = None,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._transaction_port = transaction_port
        self._helper = ManualTransactionVirtualImportHelper(virtual_import_registry)
        self._holding_ledger = holding_ledger
        self._update_position = update_position

    async def execute(self, tx_id: UUID, adjust_position: Optional[bool] = None):
        existing = await self._transaction_port.get_by_id(tx_id)
        if existing is None:
            raise TransactionNotFound(tx_id)

        if existing.source != DataSource.MANUAL:
            raise TransactionNotFound(tx_id)

        entity_id = existing.entity.id

        if adjust_position:
            await self._take_off_holding(existing)

        await self._transaction_port.delete_by_id(tx_id)

        manual_remaining = await self._transaction_port.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )

        has_transactions = bool(manual_remaining.account + manual_remaining.investment)

        await self._helper.refresh(entity_id, has_transactions=has_transactions)

    async def _take_off_holding(self, tx):
        """A trade deleted along with its effect on the holding."""
        if (
            self._holding_ledger is None
            or self._update_position is None
            or not isinstance(tx, HOLDING_TX_CLASSES)
            or tx.type not in HOLDING_TRADE_TX_TYPES
        ):
            return
        holding = await self._holding_ledger.match(
            tx.entity.id, tx.product_type, tx_asset_key(tx)
        )
        if holding is None:
            return
        state = await self._holding_ledger.holding_state(holding)
        figures = revalued(
            holding,
            state,
            [trade for trade in state.trades if trade.tx_id != tx.id],
            keep_shares=False,
        )
        await save_holding(
            self._update_position,
            holding,
            figures.shares,
            figures.cost,
            figures.market_value,
        )
