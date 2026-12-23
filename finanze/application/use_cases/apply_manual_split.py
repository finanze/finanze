from dataclasses import replace
from datetime import date
from uuid import UUID, uuid4

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.networth_timeline_port import NetworthTimelinePort
from application.ports.position_port import PositionPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_holdings_common import (
    ManualHolding,
    ManualHoldingLedger,
    local_midnight,
    splits_of,
    today,
)
from application.use_cases.manual_split_common import (
    load_holding_saves,
    saves_after_split,
    shown_already,
)
from application.use_cases.position_snapshot_ids import regenerate_snapshot_ids
from domain.global_position import SavedHolding, UpdatePositionRequest
from domain.manual_holding_entries import (
    HoldingEntry,
    container_entries,
    container_with,
    entry_with,
)
from domain.manual_holdings import InvalidManualTrade, InvalidManualTradeReason
from domain.splits import (
    SPLIT_PRODUCT_TYPES,
    ApplyManualSplitRequest,
    ApplyManualSplitResult,
    ShareSplit,
    recorded_split,
)
from domain.use_cases.apply_manual_split import ApplyManualSplit
from domain.use_cases.update_position import UpdatePosition


class ApplyManualSplitImpl(ApplyManualSplit, AtomicUCMixin):
    """Leaves a hand-kept stock or ETF with the shares a confirmed split gave,
    now and in every save since it took place, and records it as a transaction
    unless there is one: everything or nothing. What it cost does not change."""

    def __init__(
        self,
        holding_ledger: ManualHoldingLedger,
        update_position: UpdatePosition,
        position_port: PositionPort,
        virtual_import_registry: VirtualImportRegistry,
        networth_timeline_port: NetworthTimelinePort,
        transaction_handler_port: TransactionHandlerPort,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._ledger = holding_ledger
        self._update_position = update_position
        self._position_port = position_port
        self._virtual_import_registry = virtual_import_registry
        self._networth_timeline_port = networth_timeline_port

    async def execute(self, request: ApplyManualSplitRequest) -> ApplyManualSplitResult:
        if request.product_type not in SPLIT_PRODUCT_TYPES:
            raise ValueError(f"It does not split: {request.product_type.value}")
        if request.new <= 0 or request.old <= 0 or request.new == request.old:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_POSITIVE)
        if request.day > today():
            raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today())
        split = ShareSplit(request.day, request.new, request.old)
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        known = await load_holding_saves(self._ledger, self._position_port, holding)
        if shown_already(known, split):
            # confirming it twice applies it once
            return ApplyManualSplitResult()
        saves = await saves_after_split(self._ledger, holding, known, split)
        if saves is None:
            raise InvalidManualTrade(InvalidManualTradeReason.NOT_HELD, split.day)

        result = ApplyManualSplitResult(
            entry_ids=await self._save_holding(holding, saves)
        )
        await self._correct_earlier_saves(holding, split, saves)
        if not recorded_split(split.day, split.ratio, splits_of(known.transactions)):
            result.transactions.created.extend(
                await self._ledger.save_transactions(
                    holding.entity.id,
                    [self._ledger.split_tx(holding.entity, holding.entry, split)],
                )
            )
        await self._networth_timeline_port.invalidate()
        return result

    async def _save_holding(
        self, holding: ManualHolding, saves: list[SavedHolding]
    ) -> dict[UUID, UUID]:
        entries = self._corrected(holding.entries, saves)
        previous_ids = [entry.id for entry in entries]
        await self._update_position.execute(
            UpdatePositionRequest(
                products={
                    holding.product_type: container_with(
                        holding.position.products[holding.product_type], entries
                    )
                },
                entity_id=holding.entity.id,
            )
        )
        return dict(zip(previous_ids, (entry.id for entry in entries)))

    async def _correct_earlier_saves(
        self, holding: ManualHolding, split: ShareSplit, saves: list[SavedHolding]
    ):
        """The saves between the split and now. Those of days nothing changed
        share the position of an earlier one, which showed the right shares
        until the split, so from then on they get one of their own."""
        by_position: dict[UUID, list[SavedHolding]] = {}
        for save in saves:
            by_position.setdefault(save.position_id, []).append(save)
        days: dict[UUID, list[date]] = {}
        for save in await self._position_port.get_manual_stock_saves(
            holding.entity.id, holding.asset_key
        ):
            days.setdefault(save.position_id, []).append(save.day)
        for position_id, corrected in by_position.items():
            since = [day for day in days.get(position_id, []) if day >= split.day]
            if not since:
                continue
            if len(since) == len(days[position_id]):
                await self._position_port.correct_manual_stock_saves(corrected)
            else:
                await self._branch_off(holding, position_id, min(since), corrected)

    async def _branch_off(
        self,
        holding: ManualHolding,
        position_id: UUID,
        since: date,
        saves: list[SavedHolding],
    ):
        position = await self._position_port.get_by_id(position_id)
        container = position.products[holding.product_type]
        position.products[holding.product_type] = container_with(
            container, self._corrected(container_entries(container), saves)
        )
        position = replace(position, id=uuid4(), date=local_midnight(since))
        regenerate_snapshot_ids(position)
        await self._position_port.save(position)
        await self._virtual_import_registry.replace_position_since(
            position_id, position.id, since
        )

    @staticmethod
    def _corrected(
        entries: list[HoldingEntry], saves: list[SavedHolding]
    ) -> list[HoldingEntry]:
        latest = {save.entry_id: save for save in saves}
        return [
            entry_with(
                entry,
                latest[entry.id].shares,
                entry.initial_investment,
                latest[entry.id].market_value,
            )
            if entry.id in latest
            else entry
            for entry in entries
        ]
