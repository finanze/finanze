from typing import Optional
from uuid import UUID, uuid4

from application.ports.entity_port import EntityPort
from application.ports.historic_port import HistoricPort
from application.ports.label_port import LabelPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_label_port import TransactionLabelPort
from application.ports.transaction_labeler import TransactionLabeler
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_account_balance import ManualAccountBalanceUpdater
from application.use_cases.manual_holding_changes import save_holding, trade_outcome
from application.use_cases.manual_holdings_common import (
    ManualHoldingLedger,
    today,
    trade_of,
)
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.exception.exceptions import EntityNotFound, LabelNotFound
from domain.global_position import ProductType
from domain.labeling import LabelingTrigger
from domain.settlement import settlement_window
from domain.transactions import (
    AccountTx,
    AccountTxSelection,
    AddManualTransactionRequest,
    BaseInvestmentTx,
    BaseTx,
    Transactions,
    account_balance_delta,
)
from domain.manual_holding_entries import HOLDING_TX_CLASSES, tx_asset_key
from domain.manual_holdings import check_reconciles, check_trade_day, reconciles
from domain.trade_matching import quantity_slack
from domain.use_cases.add_manual_transaction import AddManualTransaction
from domain.use_cases.update_position import UpdatePosition


class AddManualTransactionImpl(AddManualTransaction):
    def __init__(
        self,
        entity_port: EntityPort,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        transaction_handler_port: TransactionHandlerPort,
        historic_port: HistoricPort,
        label_port: LabelPort,
        transaction_label_port: TransactionLabelPort,
        transaction_labeler: TransactionLabeler,
        balance_updater: ManualAccountBalanceUpdater,
        holding_ledger: Optional[ManualHoldingLedger] = None,
        update_position: Optional[UpdatePosition] = None,
    ):
        self._holding_ledger = holding_ledger
        self._update_position = update_position
        self._entity_port = entity_port
        self._transaction_port = transaction_port
        self._transaction_handler_port = transaction_handler_port
        self._historic_port = historic_port
        self._label_port = label_port
        self._transaction_label_port = transaction_label_port
        self._transaction_labeler = transaction_labeler
        self._balance_updater = balance_updater
        self._helper = ManualTransactionVirtualImportHelper(virtual_import_registry)

    async def execute(self, request: AddManualTransactionRequest) -> UUID:
        txs = request.txs
        if not txs:
            raise ValueError("At least one transaction is required")

        resolved: list[BaseTx] = []
        for item in txs:
            existing_entity = await self._entity_port.get_by_id(item.entity.id)
            if existing_entity is None:
                raise EntityNotFound(item.entity.id)

            item.entity = existing_entity
            item.id = uuid4()
            resolved.append(self._helper.update_derived_fields(item))

        account_txs: list[AccountTx] = []
        investment_txs: list[BaseInvestmentTx] = []
        for item in resolved:
            if item.product_type == ProductType.ACCOUNT:
                if not isinstance(item, AccountTx):
                    raise ValueError(
                        "ACCOUNT product_type requires AccountTx data structure"
                    )
                account_txs.append(item)
            else:
                if not isinstance(item, BaseInvestmentTx):
                    raise ValueError(
                        "Investment product_type requires investment tx structure"
                    )
                investment_txs.append(item)

        await self._validate_labels(account_txs)

        balance_update = None
        if request.balance_account_id is not None:
            if len(resolved) != 1:
                raise ValueError("Balance update requires a single transaction")
            tx = resolved[0]
            if not isinstance(tx, AccountTx):
                raise ValueError(
                    "Balance update is only supported for ACCOUNT transactions"
                )
            if tx.amount <= 0:
                raise ValueError(
                    "Balance update requires a positive transaction amount"
                )
            balance_update = await self._balance_updater.prepare(
                account_id=request.balance_account_id,
                amount=account_balance_delta(tx),
                currency=tx.currency,
                entity_id=tx.entity.id,
            )

        async with self._transaction_handler_port.start():
            if len(investment_txs) == 1:
                await self._apply_to_holding(
                    investment_txs[0], bool(request.update_position)
                )
            if account_txs:
                await self._transaction_port.save(Transactions(account=account_txs))
                for tx in account_txs:
                    if tx.labels:
                        await self._transaction_label_port.add(tx.id, tx.labels)
            if investment_txs:
                await self._transaction_port.save(
                    Transactions(investment=investment_txs)
                )

            if request.historic_entry_id is not None:
                await self._historic_port.link_txs(
                    request.historic_entry_id, [item.id for item in resolved]
                )

            if account_txs:
                await self._transaction_labeler.classify(
                    AccountTxSelection(ids=[tx.id for tx in account_txs])
                )
            if investment_txs:
                await self._transaction_labeler.link_settlements(
                    settlement_window(investment_txs)
                )

            if balance_update is not None:
                await self._balance_updater.write(balance_update)

            for entity_id in {item.entity.id for item in resolved}:
                await self._helper.refresh(entity_id, has_transactions=True)

        if account_txs and request.external_labeling is not False:
            await self._transaction_labeler.classify_external(
                AccountTxSelection(ids=[tx.id for tx in account_txs]),
                LabelingTrigger.MANUAL
                if request.external_labeling
                else LabelingTrigger.AUTO,
            )

        return resolved[0].id

    async def _apply_to_holding(self, tx: BaseInvestmentTx, update_position: bool):
        """A trade of a stock, fund or coin the entity keeps by hand changes
        the holding as the buy and sell actions do. Without changing it, the
        trade has to fit what its saves already show."""
        if (
            self._holding_ledger is None
            or self._update_position is None
            or not isinstance(tx, HOLDING_TX_CLASSES)
            or trade_of(tx) is None
        ):
            return
        holding = await self._holding_ledger.match(
            tx.entity.id, tx.product_type, tx_asset_key(tx)
        )
        if holding is None:
            return
        state = await self._holding_ledger.holding_state(holding)
        slack = quantity_slack(holding.product_type)
        if not update_position:
            # trades that no save showed already say nothing about this one
            if reconciles(
                state.history, state.trades, state.split_factor, today(), slack=slack
            ):
                check_reconciles(
                    state.history,
                    state.trades + [trade_of(tx)],
                    await self._holding_ledger.split_factor(
                        holding.product_type,
                        holding.asset_key,
                        state.transactions + [tx],
                        state.history,
                    ),
                    today(),
                    slack=slack,
                )
            return
        trade = await self._holding_ledger.trade_in(holding, tx)
        trades = state.trades + [trade]
        check_trade_day(state.history, tx.type, trade.day, today())
        outcome = trade_outcome(
            holding,
            state,
            trade.kind,
            trade.day,
            trade.shares,
            tx.price
            if tx.currency == holding.currency
            else trade.amount / trade.shares,
            trade.fees,
            trade.amount,
        )
        check_reconciles(
            state.history,
            trades,
            state.split_factor,
            today(),
            held_now=outcome.shares,
            slack=slack,
        )
        await save_holding(
            self._update_position,
            holding,
            outcome.shares,
            outcome.initial_investment,
            outcome.market_value,
        )

    async def _validate_labels(self, account_txs: list[AccountTx]):
        requested = {
            label.label_id for tx in account_txs for label in (tx.labels or [])
        }
        if not requested:
            return
        known = {label.id for label in await self._label_port.get_all()}
        if not requested.issubset(known):
            raise LabelNotFound()
