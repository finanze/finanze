from datetime import datetime
from uuid import UUID, uuid4

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.alternative_valuation_port import AlternativeValuationPort
from application.ports.position_port import PositionPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.manual_historic_common import load_manual_position
from application.use_cases.manual_position_snapshot import ManualPositionSnapshotWriter
from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AlternativeInvestmentNotFound,
    InvalidAlternativeValuation,
)
from domain.fetch_record import DataSource
from domain.global_position import (
    AlternativeInvestments,
    AlternativeStructure,
    AlternativeValuation,
    ProductType,
    SaveAlternativeValuationRequest,
)
from domain.use_cases.save_alternative_valuation import SaveAlternativeValuation


class SaveAlternativeValuationImpl(SaveAlternativeValuation, AtomicUCMixin):
    def __init__(
        self,
        valuation_port: AlternativeValuationPort,
        valuation_ledger: AlternativeValuationLedger,
        position_port: PositionPort,
        virtual_import_registry: VirtualImportRegistry,
        snapshot_writer: ManualPositionSnapshotWriter,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._valuation_port = valuation_port
        self._valuation_ledger = valuation_ledger
        self._position_port = position_port
        self._virtual_import_registry = virtual_import_registry
        self._snapshot_writer = snapshot_writer

    async def execute(
        self, request: SaveAlternativeValuationRequest
    ) -> AlternativeValuation:
        now = datetime.now(tzlocal())
        if request.date > now.date():
            raise InvalidAlternativeValuation("the date is in the future")
        if request.value < Dezimal(0):
            raise InvalidAlternativeValuation("the value is negative")

        snapshots = [
            snapshot
            for snapshot in await self._valuation_port.get_snapshots(
                request.entity_id, request.entity_account_id, request.key
            )
            if snapshot.structure == AlternativeStructure.EQUITY
        ]
        if not snapshots:
            raise AlternativeInvestmentNotFound(request.key)
        held = [s for s in snapshots if s.date <= request.date] or snapshots[:1]

        valuation = AlternativeValuation(
            id=uuid4(),
            entity_id=request.entity_id,
            entity_account_id=request.entity_account_id,
            asset_key=request.key,
            date=request.date,
            value=request.value,
            pending_amount=held[-1].pending_amount,
            note=request.note,
        )
        await self._start_manual_snapshot(request.entity_id, request.key, now)
        await self._valuation_ledger.record(valuation)
        return valuation

    async def _start_manual_snapshot(self, entity_id: UUID, key: str, now: datetime):
        """Positions kept by hand only get a snapshot when they change, so one
        is saved for today and the last one stays as it was."""
        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, entity_id
        )
        if position is None or position.date.date() >= now.date():
            return
        alternatives = position.products.get(ProductType.ALTERNATIVE)
        if not isinstance(alternatives, AlternativeInvestments) or not any(
            entry.key == key for entry in alternatives.entries
        ):
            return
        position.id = uuid4()
        position.date = now
        position.source = DataSource.MANUAL
        await self._snapshot_writer.write(
            position.entity, position, compute_loan_refs=False
        )
