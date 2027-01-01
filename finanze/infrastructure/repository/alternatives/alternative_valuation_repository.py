from datetime import date, datetime
from typing import Optional
from uuid import UUID, uuid4

from application.ports.alternative_valuation_port import AlternativeValuationPort
from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.global_position import (
    AlternativeSnapshot,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
)
from infrastructure.repository.alternatives.queries import AlternativeValuationQueries
from infrastructure.repository.db.client import DBClient


def _account_key(entity_account_id: Optional[UUID]) -> str:
    return str(entity_account_id) if entity_account_id else ""


def map_valuation_row(row) -> AlternativeValuation:
    return AlternativeValuation(
        id=UUID(row["id"]),
        entity_id=UUID(row["entity_id"]),
        entity_account_id=UUID(row["entity_account_id"])
        if row["entity_account_id"]
        else None,
        asset_key=row["asset_key"],
        date=date.fromisoformat(row["date"]),
        value=Dezimal(row["value"]),
        pending_amount=Dezimal(row["pending_amount"]),
        note=row["note"],
    )


class AlternativeValuationRepository(AlternativeValuationPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_by_entity(
        self, entity_id: UUID, entity_account_id: Optional[UUID] = None
    ) -> dict[str, list[AlternativeValuation]]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.GET_BY_ENTITY,
                (str(entity_id), _account_key(entity_account_id)),
            )
            by_key: dict[str, list[AlternativeValuation]] = {}
            for row in await cursor.fetchall():
                by_key.setdefault(row["asset_key"], []).append(map_valuation_row(row))
            return by_key

    async def get_by_id(self, valuation_id: UUID) -> Optional[AlternativeValuation]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.GET_BY_ID, (str(valuation_id),)
            )
            row = await cursor.fetchone()
            return map_valuation_row(row) if row else None

    async def save(self, valuation: AlternativeValuation):
        account_key = _account_key(valuation.entity_account_id)
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.DELETE_SAME_DAY,
                (
                    str(valuation.entity_id),
                    account_key,
                    valuation.asset_key,
                    valuation.date.isoformat(),
                ),
            )
            await cursor.execute(
                AlternativeValuationQueries.INSERT,
                (
                    str(valuation.id),
                    str(valuation.entity_id),
                    account_key or None,
                    valuation.asset_key,
                    valuation.date.isoformat(),
                    str(valuation.value),
                    str(valuation.pending_amount),
                    valuation.note,
                    datetime.now(tzlocal()).isoformat(),
                ),
            )

    async def delete(self, valuation_id: UUID):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.DELETE, (str(valuation_id),)
            )

    async def get_snapshots(
        self, entity_id: UUID, entity_account_id: Optional[UUID], asset_key: str
    ) -> list[AlternativeSnapshot]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.GET_SNAPSHOTS,
                (asset_key, str(entity_id), _account_key(entity_account_id)),
            )
            return [
                AlternativeSnapshot(
                    entry_id=UUID(row["id"]),
                    date=datetime.fromisoformat(row["date"]).date(),
                    structure=AlternativeStructure(row["structure"]),
                    currency=row["currency"],
                    amount=Dezimal(row["amount"]),
                    pending_amount=Dezimal(row["pending_amount"]),
                    market_value=Dezimal(row["market_value"]),
                    value_source=AlternativeValueSource(row["value_source"]),
                    value_date=date.fromisoformat(row["value_date"])
                    if row["value_date"]
                    else None,
                )
                for row in await cursor.fetchall()
            ]

    async def update_snapshots(self, snapshots: list[AlternativeSnapshot]):
        async with self._db_client.tx() as cursor:
            for snapshot in snapshots:
                await cursor.execute(
                    AlternativeValuationQueries.UPDATE_SNAPSHOT,
                    (
                        snapshot.currency,
                        str(snapshot.amount),
                        str(snapshot.pending_amount),
                        str(snapshot.market_value),
                        snapshot.value_source.value,
                        snapshot.value_date.isoformat()
                        if snapshot.value_date
                        else None,
                        str(snapshot.entry_id),
                    ),
                )

    async def remove_manual_snapshots(
        self,
        entity_id: UUID,
        asset_key: str,
        from_date: date = date.min,
        before: date = date.max,
    ):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.REMOVE_MANUAL_SNAPSHOTS,
                (
                    asset_key,
                    str(entity_id),
                    from_date.isoformat(),
                    before.isoformat(),
                ),
            )

    async def restore_manual_snapshots(
        self, entity_id: UUID, asset_key: str, from_date: date
    ):
        snapshots = await self.get_snapshots(entity_id, None, asset_key)
        if not snapshots:
            return
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                AlternativeValuationQueries.GET_MANUAL_POSITIONS_WITHOUT,
                (str(entity_id), from_date.isoformat(), asset_key),
            )
            for row in await cursor.fetchall():
                await cursor.execute(
                    AlternativeValuationQueries.COPY_SNAPSHOT,
                    (str(uuid4()), row["id"], str(snapshots[-1].entry_id)),
                )
