from datetime import datetime
from uuid import uuid4

from dateutil.tz import tzlocal

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.entity_port import EntityPort
from application.ports.position_port import PositionPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_deposit_common import (
    ManualDepositLedger,
    local_day,
    local_midnight,
    manual_deposits,
)
from application.use_cases.manual_historic_common import (
    find_investment_entry,
    load_manual_position,
)
from application.use_cases.manual_position_snapshot import ManualPositionSnapshotWriter
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    EntityNotFound,
    InvalidDepositSettlement,
    ManualInvestmentNotFound,
)
from domain.fetch_record import DataSource
from domain.global_position import ManualTransactionChanges, ProductType
from domain.manual_deposit import SettleManualDepositRequest
from domain.transactions import Transactions, TxType
from domain.use_cases.settle_manual_deposit import SettleManualDeposit


class SettleManualDepositImpl(SettleManualDeposit, AtomicUCMixin):
    """Closes a hand-entered deposit: books the principal back and its interest
    on the payout day, which may come after maturity, and drops it from the
    manual position."""

    def __init__(
        self,
        entity_port: EntityPort,
        position_port: PositionPort,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        snapshot_writer: ManualPositionSnapshotWriter,
        transaction_handler_port: TransactionHandlerPort,
        deposit_ledger: ManualDepositLedger,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._entity_port = entity_port
        self._position_port = position_port
        self._transaction_port = transaction_port
        self._virtual_import_registry = virtual_import_registry
        self._snapshot_writer = snapshot_writer
        self._deposit_ledger = deposit_ledger

    async def execute(
        self, request: SettleManualDepositRequest
    ) -> ManualTransactionChanges:
        entity = await self._entity_port.get_by_id(request.entity_id)
        if entity is None:
            raise EntityNotFound(request.entity_id)

        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, request.entity_id
        )
        deposit = (
            find_investment_entry(position, ProductType.DEPOSIT, request.entry_id)
            if position is not None
            else None
        )
        if deposit is None:
            raise ManualInvestmentNotFound(request.entry_id)

        now = datetime.now(tzlocal())
        if request.payout_date < local_day(deposit.creation):
            raise InvalidDepositSettlement("PAYOUT_BEFORE_CREATION")
        if request.payout_date > now.date():
            raise InvalidDepositSettlement("PAYOUT_IN_FUTURE")
        if request.interests < 0 or request.retentions < 0:
            raise InvalidDepositSettlement("NEGATIVE_AMOUNT")
        if request.retentions > request.interests:
            raise InvalidDepositSettlement("RETENTIONS_ABOVE_INTEREST")

        transactions = await self._deposit_ledger.deposit_transactions(entity.id)
        linked = ManualDepositLedger.linked_transactions(
            deposit, manual_deposits(position), transactions
        )
        settled = []
        if request.create_investment_tx and not any(
            tx.type == TxType.INVESTMENT for tx in linked
        ):
            settled.append(
                ManualDepositLedger.deposit_tx(
                    entity,
                    deposit,
                    TxType.INVESTMENT,
                    deposit.amount,
                    local_midnight(local_day(deposit.creation)),
                )
            )
        payout = local_midnight(request.payout_date)
        settled.append(
            ManualDepositLedger.deposit_tx(
                entity, deposit, TxType.REPAYMENT, deposit.amount, payout
            )
        )
        if request.interests > Dezimal(0):
            settled.append(
                ManualDepositLedger.deposit_tx(
                    entity,
                    deposit,
                    TxType.INTEREST,
                    request.interests,
                    payout,
                    retentions=request.retentions,
                )
            )

        container = position.products[ProductType.DEPOSIT]
        container.entries = [
            entry for entry in container.entries if entry.id != request.entry_id
        ]
        position.id = uuid4()
        position.date = now
        position.source = DataSource.MANUAL

        await self._transaction_port.save(Transactions(investment=settled))
        await self._snapshot_writer.write(entity, position, compute_loan_refs=False)
        await self._deposit_ledger.refresh_imports(entity.id)
        return ManualTransactionChanges(
            created=[tx.id for tx in settled], updated=[], deleted=[]
        )
