from collections.abc import Collection
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from application.ports.alternative_valuation_port import AlternativeValuationPort
from application.ports.networth_timeline_port import NetworthTimelinePort
from dateutil.tz import tzlocal
from domain.alternative_valuation import apply_valuations, valuation_at, value_from
from domain.dezimal import Dezimal
from domain.global_position import (
    AlternativeInvestments,
    AlternativeSnapshot,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
)


class AlternativeValuationLedger:
    """Keeps the saved positions in step with what is told later of an alternative
    investment: its valuations, and the sales, payments and endings whose day is
    before the last time it was saved."""

    def __init__(
        self,
        valuation_port: AlternativeValuationPort,
        networth_timeline_port: NetworthTimelinePort,
    ):
        self._valuation_port = valuation_port
        self._networth_timeline_port = networth_timeline_port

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
        await self._refresh_after(valuation)

    async def discard(self, valuation: AlternativeValuation) -> None:
        await self._valuation_port.delete(valuation.id)
        await self._refresh_after(valuation)

    async def recover(
        self, entity_id: UUID, asset_key: str, day: date, amount: Dezimal
    ) -> None:
        """Capital that came back on a day, already taken from the last save."""
        snapshots = await self._valuation_port.get_snapshots(entity_id, None, asset_key)
        for snapshot in snapshots[:-1]:
            if snapshot.date >= day:
                snapshot.pending_amount = max(
                    snapshot.pending_amount - amount, Dezimal(0)
                )
        await self._refresh(entity_id, None, asset_key, day, snapshots)

    async def close(self, entity_id: UUID, asset_key: str, day: date) -> None:
        """Nothing is held since the day it ended, whenever that is told."""
        await self._valuation_port.remove_manual_snapshots(entity_id, asset_key, day)
        await self._recount_networth([day])

    async def reopen(
        self,
        entity_id: UUID,
        asset_key: str,
        day: date,
        paid: Dezimal,
        recovered: Collection[tuple[date, Dezimal]],
    ) -> None:
        """It was held all along since the day it was thought to have ended."""
        await self._valuation_port.restore_manual_snapshots(entity_id, asset_key, day)
        snapshots = await self._valuation_port.get_snapshots(entity_id, None, asset_key)
        since, pending = date.min, paid
        for snapshot in snapshots[:-1]:
            if snapshot.date < day:
                since, pending = snapshot.date, snapshot.pending_amount
                continue
            back = sum(
                (
                    amount
                    for paid_on, amount in recovered
                    if since < paid_on <= snapshot.date
                ),
                Dezimal(0),
            )
            snapshot.pending_amount = max(pending - back, Dezimal(0))
        await self._refresh(entity_id, None, asset_key, day, snapshots)

    async def _refresh_after(self, changed: AlternativeValuation) -> None:
        snapshots = await self._valuation_port.get_snapshots(
            changed.entity_id, changed.entity_account_id, changed.asset_key
        )
        await self._refresh(
            changed.entity_id,
            changed.entity_account_id,
            changed.asset_key,
            changed.date,
            snapshots,
        )

    async def _refresh(
        self,
        entity_id: UUID,
        entity_account_id: Optional[UUID],
        asset_key: str,
        since: date,
        snapshots: list[AlternativeSnapshot],
    ) -> None:
        by_key = await self._valuation_port.get_by_entity(entity_id, entity_account_id)
        valuations = by_key.get(asset_key, [])
        # the last one is what is shown today, whenever it was saved
        days: list[Optional[date]] = [snapshot.date for snapshot in snapshots[:-1]]
        days.append(None)
        updated = []
        for snapshot, day in zip(snapshots, days):
            if day is not None and day < since:
                continue
            valuation = (
                valuation_at(valuations, day)
                if snapshot.structure == AlternativeStructure.EQUITY
                else None
            )
            snapshot.market_value = value_from(valuation, snapshot.pending_amount)
            snapshot.value_source = (
                AlternativeValueSource.VALUATION
                if valuation
                else AlternativeValueSource.COST
            )
            snapshot.value_date = valuation.date if valuation else None
            updated.append(snapshot)
        await self._valuation_port.update_snapshots(updated)
        await self._recount_networth([snapshot.date for snapshot in updated])

    async def _recount_networth(self, changed: list[date]) -> None:
        # the days that are over are only worked out once
        if min(changed, default=date.max) < datetime.now(tzlocal()).date():
            await self._networth_timeline_port.invalidate()
