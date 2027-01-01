from datetime import datetime
from typing import Optional
from uuid import uuid4

from dateutil.tz import tzlocal

from application.ports.entity_port import EntityPort
from application.ports.historic_port import HistoricPort
from application.ports.position_port import PositionPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.manual_historic_common import (
    ManualHistoricWriter,
    entry_state,
    find_investment_entry,
    is_stake,
    load_manual_position,
    make_investment_tx,
)
from application.use_cases.manual_position_snapshot import ManualPositionSnapshotWriter
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.alternative_capital import CapitalHistory, check_movement_day
from domain.alternative_valuation import apply_valuations
from domain.dezimal import Dezimal
from domain.entity import Entity
from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.fetch_record import DataSource
from domain.global_position import (
    AlternativeDetail,
    AlternativeState,
    AlternativeValuation,
)
from domain.historic import PartialAmortizeManualInvestmentRequest
from domain.transactions import Transactions, TxType
from domain.use_cases.partial_amortize_manual_investment import (
    PartialAmortizeManualInvestment,
)


class PartialAmortizeManualInvestmentImpl(PartialAmortizeManualInvestment):
    def __init__(
        self,
        entity_port: EntityPort,
        position_port: PositionPort,
        transaction_port: TransactionPort,
        historic_port: HistoricPort,
        virtual_import_registry: VirtualImportRegistry,
        snapshot_writer: ManualPositionSnapshotWriter,
        transaction_handler_port: TransactionHandlerPort,
        valuation_ledger: AlternativeValuationLedger,
    ):
        self._entity_port = entity_port
        self._position_port = position_port
        self._transaction_port = transaction_port
        self._historic_port = historic_port
        self._virtual_import_registry = virtual_import_registry
        self._snapshot_writer = snapshot_writer
        self._transaction_handler_port = transaction_handler_port
        self._valuation_ledger = valuation_ledger
        self._tx_helper = ManualTransactionVirtualImportHelper(virtual_import_registry)

    async def execute(self, request: PartialAmortizeManualInvestmentRequest):
        entity = await self._entity_port.get_by_id(request.entity_id)
        if entity is None:
            raise EntityNotFound(request.entity_id)

        position = await load_manual_position(
            self._virtual_import_registry, self._position_port, request.entity_id
        )
        if position is None:
            raise ManualInvestmentNotFound(request.entry_id)

        entry = find_investment_entry(position, request.product_type, request.entry_id)
        if entry is None:
            raise ManualInvestmentNotFound(request.entry_id)

        manual_key = ManualHistoricWriter.manual_key_for(entity.id, entry)
        tx_date = request.date or datetime.now(tzlocal())
        amount = request.amount or Dezimal(0)

        existing = await self._historic_port.get_by_manual_key(
            manual_key, fetch_related_txs=True
        )
        existing_id = existing.id if existing else uuid4()
        prior_txs = existing.related_txs if existing else []
        if isinstance(entry, AlternativeDetail):
            today = datetime.now(tzlocal()).date()
            check_movement_day(entry, tx_date.date(), today)

        new_txs = []
        has_investment_tx = any(tx.type == TxType.INVESTMENT for tx in prior_txs)
        if request.create_investment_tx and not has_investment_tx:
            new_txs.append(
                make_investment_tx(
                    entity,
                    entry,
                    request.product_type,
                    TxType.INVESTMENT,
                    entry.amount,
                    Dezimal(0),
                    Dezimal(0),
                    entry.last_invest_date or entry.start,
                )
            )
        if amount > Dezimal(0):
            new_txs.append(
                make_investment_tx(
                    entity,
                    entry,
                    request.product_type,
                    TxType.SELL if is_stake(entry) else TxType.REPAYMENT,
                    amount,
                    request.fees if is_stake(entry) else Dezimal(0),
                    request.retentions if is_stake(entry) else Dezimal(0),
                    tx_date,
                )
            )
        if not is_stake(entry) and request.interests and request.interests > Dezimal(0):
            new_txs.append(
                make_investment_tx(
                    entity,
                    entry,
                    request.product_type,
                    TxType.INTEREST,
                    request.interests,
                    request.fees or Dezimal(0),
                    request.retentions or Dezimal(0),
                    tx_date,
                )
            )

        for tx in new_txs:
            self._tx_helper.update_derived_fields(tx)

        rewrite_snapshot = hasattr(entry, "pending_amount") and amount > Dezimal(0)
        was = CapitalHistory(entry.amount, entry.currency, prior_txs)
        now = CapitalHistory(entry.amount, entry.currency, prior_txs + new_txs)
        if rewrite_snapshot:
            reduced = entry.pending_amount - amount
            if isinstance(entry, AlternativeDetail):
                # more capital may have been put in after that day
                reduced = entry.pending_amount + now.pending_on() - was.pending_on()
            entry.pending_amount = reduced if reduced > Dezimal(0) else Dezimal(0)
            position.id = uuid4()
            position.date = datetime.now(tzlocal())
            position.source = DataSource.MANUAL

        valuation = None
        if rewrite_snapshot and isinstance(entry, AlternativeDetail):
            valuation = self._revalue(entity, entry, request, tx_date)

        related_txs = prior_txs + new_txs

        ongoing = ManualHistoricWriter.build_entry(
            entity,
            entry,
            request.product_type,
            entry_id=existing_id,
            state=entry_state(entry),
            effective_maturity=None,
            related_txs=related_txs,
            manual_key=manual_key,
        )

        existing_manual = await self._transaction_port.get_by_entity_and_source(
            entity.id, DataSource.MANUAL
        )
        has_transactions = bool(new_txs) or bool(
            existing_manual.account + existing_manual.investment
        )

        async with self._transaction_handler_port.start():
            if new_txs:
                await self._transaction_port.save(Transactions(investment=new_txs))
            if rewrite_snapshot:
                await self._snapshot_writer.write(
                    entity, position, compute_loan_refs=False
                )
                if isinstance(entry, AlternativeDetail):
                    await self._valuation_ledger.restate(
                        entity.id,
                        entry.key,
                        entry.currency,
                        entry.pending_amount,
                        was,
                        now,
                    )
            if valuation is not None:
                await self._valuation_ledger.record(valuation)
            await self._historic_port.upsert(ongoing)
            await self._tx_helper.refresh(entity.id, has_transactions=has_transactions)

    @staticmethod
    def _revalue(
        entity: Entity,
        entry: AlternativeDetail,
        request: PartialAmortizeManualInvestmentRequest,
        sold_at: datetime,
    ) -> Optional[AlternativeValuation]:
        """What is left is worth what it was minus what it was sold for, unless
        the user says otherwise."""
        remaining_value = request.remaining_value
        if remaining_value is None:
            remaining_value = max(entry.market_value - request.amount, Dezimal(0))
        apply_valuations(entry, entry.valuations)
        if not is_stake(entry):
            return None
        entry.state = AlternativeState.PARTIALLY_SOLD
        if remaining_value == entry.market_value:
            return None
        valued_since = any(known.date > sold_at.date() for known in entry.valuations)
        valuation = AlternativeValuation(
            id=uuid4(),
            entity_id=entity.id,
            asset_key=entry.key,
            # an older one would not change what it is worth now
            date=datetime.now(tzlocal()).date() if valued_since else sold_at.date(),
            value=remaining_value,
            pending_amount=entry.pending_amount,
        )
        apply_valuations(
            entry,
            [known for known in entry.valuations if known.date != valuation.date]
            + [valuation],
        )
        return valuation
