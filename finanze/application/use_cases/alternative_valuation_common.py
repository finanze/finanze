from datetime import date
from typing import Optional
from uuid import UUID

from application.ports.alternative_valuation_port import AlternativeValuationPort
from domain.alternative_valuation import apply_valuations, valuation_at, value_from
from domain.global_position import (
    AlternativeInvestments,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
)


class AlternativeValuationLedger:
    """Keeps the valuations of the stakes and the saved positions that show what
    they are worth in step."""

    def __init__(self, valuation_port: AlternativeValuationPort):
        self._valuation_port = valuation_port

    async def apply(
        self,
        entity_id: UUID,
        entity_account_id: Optional[UUID],
        alternatives: Optional[AlternativeInvestments],
    ) -> None:
        stakes = [
            entry
            for entry in (alternatives.entries if alternatives else [])
            if entry.structure == AlternativeStructure.EQUITY and entry.key
        ]
        if not stakes:
            return
        by_key = await self._valuation_port.get_by_entity(entity_id, entity_account_id)
        for stake in stakes:
            apply_valuations(stake, by_key.get(stake.key, []))

    async def record(self, valuation: AlternativeValuation) -> None:
        await self._valuation_port.save(valuation)
        await self._refresh_snapshots(valuation)

    async def discard(self, valuation: AlternativeValuation) -> None:
        await self._valuation_port.delete(valuation.id)
        await self._refresh_snapshots(valuation)

    async def _refresh_snapshots(self, changed: AlternativeValuation) -> None:
        by_key = await self._valuation_port.get_by_entity(
            changed.entity_id, changed.entity_account_id
        )
        valuations = by_key.get(changed.asset_key, [])
        snapshots = await self._valuation_port.get_snapshots(
            changed.entity_id, changed.entity_account_id, changed.asset_key
        )
        # the last one is what is shown today, whenever it was saved
        days: list[Optional[date]] = [snapshot.date for snapshot in snapshots[:-1]]
        days.append(None)
        updated = []
        for snapshot, day in zip(snapshots, days):
            if day is not None and day < changed.date:
                continue
            if snapshot.structure != AlternativeStructure.EQUITY:
                continue
            valuation = valuation_at(valuations, day)
            snapshot.market_value = value_from(valuation, snapshot.pending_amount)
            snapshot.value_source = (
                AlternativeValueSource.VALUATION
                if valuation
                else AlternativeValueSource.COST
            )
            snapshot.value_date = valuation.date if valuation else None
            updated.append(snapshot)
        await self._valuation_port.update_snapshot_values(updated)
