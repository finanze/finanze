import json
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from application.ports.saved_calculation_port import SavedCalculationPort
from dateutil.tz import tzlocal
from domain.saved_calculation import SavedCalculation, SavedCalculationType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.saved_calculations.queries import (
    SavedCalculationQueries,
)


def _map_row(row) -> SavedCalculation:
    return SavedCalculation(
        id=UUID(row["id"]),
        type=SavedCalculationType(row["type"]),
        name=row["name"],
        data=json.loads(row["data"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


class SavedCalculationRepository(SavedCalculationPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_all(self) -> list[SavedCalculation]:
        async with self._db_client.read() as cursor:
            await cursor.execute(SavedCalculationQueries.GET_ALL)
            return [_map_row(row) for row in await cursor.fetchall()]

    async def get_by_id(self, calculation_id: UUID) -> Optional[SavedCalculation]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                SavedCalculationQueries.GET_BY_ID, (str(calculation_id),)
            )
            row = await cursor.fetchone()
            return _map_row(row) if row else None

    async def save(self, calculation: SavedCalculation) -> SavedCalculation:
        if calculation.id is None:
            calculation.id = uuid4()
        now = datetime.now(tzlocal())
        calculation.created_at = now
        calculation.updated_at = now
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                SavedCalculationQueries.INSERT,
                (
                    str(calculation.id),
                    calculation.type.value,
                    calculation.name,
                    json.dumps(calculation.data),
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
        return calculation

    async def update(self, calculation: SavedCalculation) -> SavedCalculation:
        calculation.updated_at = datetime.now(tzlocal())
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                SavedCalculationQueries.UPDATE,
                (
                    calculation.name,
                    json.dumps(calculation.data),
                    calculation.updated_at.isoformat(),
                    str(calculation.id),
                ),
            )
        return calculation

    async def delete(self, calculation_id: UUID):
        async with self._db_client.tx() as cursor:
            await cursor.execute(SavedCalculationQueries.DELETE, (str(calculation_id),))
