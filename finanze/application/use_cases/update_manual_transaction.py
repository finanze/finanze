from typing import Optional

from application.ports.entity_port import EntityPort
from application.ports.label_port import LabelPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_label_port import TransactionLabelPort
from application.ports.transaction_labeler import TransactionLabeler
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_holding_changes import revalued, save_holding
from application.use_cases.manual_holdings_common import (
    ManualHoldingLedger,
    today,
    trade_of,
)
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.exception.exceptions import (
    EntityNotFound,
    LabelNotFound,
    TransactionNotFound,
)
from domain.fetch_record import DataSource
from domain.labeling import LabelingTrigger
from domain.settlement import settlement_window
from domain.transactions import (
    AccountTx,
    AccountTxSelection,
    BaseInvestmentTx,
    BaseTx,
    FundTx,
    HOLDING_TRADE_TX_TYPES,
    StockTx,
    Transactions,
    TxClassification,
    UpdateManualTransactionRequest,
)
from domain.manual_holding_entries import HOLDING_TX_CLASSES, tx_asset_key
from domain.manual_holdings import check_reconciles, reconciles
from domain.trade_matching import quantity_slack
from domain.use_cases.update_manual_transaction import UpdateManualTransaction
from domain.use_cases.update_position import UpdatePosition


class UpdateManualTransactionImpl(UpdateManualTransaction):
    def __init__(
        self,
        entity_port: EntityPort,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        transaction_handler_port: TransactionHandlerPort,
        label_port: LabelPort,
        transaction_label_port: TransactionLabelPort,
        transaction_labeler: TransactionLabeler,
        holding_ledger: Optional[ManualHoldingLedger] = None,
        update_position: Optional[UpdatePosition] = None,
    ):
        self._holding_ledger = holding_ledger
        self._update_position = update_position
        self._entity_port = entity_port
        self._transaction_port = transaction_port
        self._transaction_handler_port = transaction_handler_port
        self._label_port = label_port
        self._transaction_label_port = transaction_label_port
        self._transaction_labeler = transaction_labeler
        self._helper = ManualTransactionVirtualImportHelper(virtual_import_registry)

    async def execute(self, request: UpdateManualTransactionRequest):
        tx = request.tx
        if tx.id is None:
            raise ValueError("Transaction ID required for update")

        existing = await self._transaction_port.get_by_id(tx.id)
        if existing is None:
            raise TransactionNotFound(tx.id)

        if existing.source != DataSource.MANUAL:
            raise TransactionNotFound(tx.id)

        tx.entity.id = existing.entity.id
        tx.product_type = existing.product_type

        real_entity = await self._entity_port.get_by_id(tx.entity.id)
        if real_entity is None:
            raise EntityNotFound(tx.entity.id)
        tx.entity = real_entity

        tx = self._helper.update_derived_fields(tx)
        if isinstance(tx, StockTx) and isinstance(existing, StockTx):
            tx.equity_type = tx.equity_type or existing.equity_type
        elif isinstance(tx, FundTx) and isinstance(existing, FundTx):
            tx.fund_type = tx.fund_type or existing.fund_type

        is_account = tx.product_type == tx.product_type.ACCOUNT
        if is_account:
            if not isinstance(tx, AccountTx):
                raise ValueError(
                    "ACCOUNT product_type requires AccountTx data structure"
                )
            await self._validate_labels(tx)
        elif not isinstance(tx, BaseInvestmentTx):
            raise ValueError("ACCOUNT product_type requires AccountTx data structure")

        async with self._transaction_handler_port.start():
            await self._follow_holding(existing, tx, request.adjust_position)
            await self._transaction_port.delete_by_id(tx.id)

            if is_account:
                await self._transaction_port.save(Transactions(account=[tx]))
                await self._restore_classification(tx, existing)
                await self._transaction_labeler.classify(
                    AccountTxSelection(ids=[tx.id])
                )
            else:
                await self._transaction_port.save(Transactions(investment=[tx]))
                await self._transaction_labeler.link_settlements(
                    settlement_window([tx])
                )

            await self._helper.refresh(tx.entity.id, has_transactions=True)

        if is_account and request.external_labeling is not False:
            await self._transaction_labeler.classify_external(
                AccountTxSelection(ids=[tx.id]),
                LabelingTrigger.MANUAL
                if request.external_labeling
                else LabelingTrigger.AUTO,
            )

    async def _follow_holding(
        self, existing: BaseTx, tx: BaseTx, adjust_position: Optional[bool]
    ):
        """Keeps a hand-kept stock, fund or coin coherent with an edited
        trade: price, fees and date move its cost; a new share count moves its
        shares too when asked to."""
        if (
            self._holding_ledger is None
            or self._update_position is None
            or not isinstance(existing, HOLDING_TX_CLASSES)
            or not isinstance(tx, HOLDING_TX_CLASSES)
            or existing.type not in HOLDING_TRADE_TX_TYPES
            or tx.type not in HOLDING_TRADE_TX_TYPES
            or tx_asset_key(existing) != tx_asset_key(tx)
        ):
            return
        holding = await self._holding_ledger.match(
            existing.entity.id, existing.product_type, tx_asset_key(existing)
        )
        if holding is None:
            return
        state = await self._holding_ledger.holding_state(holding)
        edited = (
            await self._holding_ledger.trade_in(holding, tx)
            if trade_of(tx) is not None
            else None
        )
        trades = [trade for trade in state.trades if trade.tx_id != existing.id] + (
            [edited] if edited is not None else []
        )
        before = trade_of(existing)
        same_shares = (
            before is not None
            and edited is not None
            and before.incoming == edited.incoming
            and before.shares * state.split_factor(before.day)
            == edited.shares * state.split_factor(edited.day)
        )
        moves_holding = not same_shares and bool(adjust_position)
        figures = (
            revalued(holding, state, trades, keep_shares=same_shares)
            if same_shares or moves_holding
            else None
        )
        # an edited date or count must still be something a save shows, unless
        # what was there already was not
        slack = quantity_slack(holding.product_type)
        if reconciles(
            state.history, state.trades, state.split_factor, today(), slack=slack
        ):
            check_reconciles(
                state.history,
                trades,
                state.split_factor
                if moves_holding
                else await self._holding_ledger.split_factor(
                    holding.product_type,
                    holding.asset_key,
                    [other for other in state.transactions if other.id != existing.id]
                    + [tx],
                    state.history,
                ),
                today(),
                held_now=figures.shares if moves_holding else None,
                slack=slack,
            )
        if figures is None:
            return
        if (
            figures.shares == holding.shares
            and figures.cost == holding.cost
            and figures.market_value == holding.entry.market_value
        ):
            return
        await save_holding(
            self._update_position,
            holding,
            figures.shares,
            figures.cost,
            figures.market_value,
        )

    async def _restore_classification(self, tx: AccountTx, existing: BaseTx):
        if tx.labels is not None:
            await self._transaction_label_port.add(tx.id, tx.labels)
            return

        if not isinstance(existing, AccountTx):
            return

        await self._transaction_label_port.restore(
            {
                tx.id: TxClassification(
                    labels=existing.labels or [],
                    locked=existing.labels_locked,
                    linked_tx=existing.linked_tx if existing.labels_locked else None,
                    transfer_pair=existing.transfer_pair
                    if existing.labels_locked
                    else None,
                )
            }
        )

    async def _validate_labels(self, tx: AccountTx):
        requested = {label.label_id for label in tx.labels or []}
        if not requested:
            return
        known = {label.id for label in await self._label_port.get_all()}
        if not requested.issubset(known):
            raise LabelNotFound()
