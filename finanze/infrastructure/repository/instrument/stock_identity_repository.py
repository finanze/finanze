from uuid import UUID

from application.ports.stock_identity_port import StockIdentityPort
from domain.global_position import EquityType
from domain.stock_identity import StockCorrection, StockIdentity
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.instrument.queries import StockIdentityQueries


class StockIdentityRepository(StockIdentityPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_by_entity(self, entity_id: UUID) -> list[StockIdentity]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                StockIdentityQueries.GET_BY_ENTITY, {"entity_id": str(entity_id)}
            )
            return [
                StockIdentity(
                    ticker=row["ticker"],
                    isin=row["isin"],
                    type=EquityType(row["type"]) if row["type"] else None,
                )
                for row in await cursor.fetchall()
            ]

    async def correct(self, entity_id: UUID, corrections: list[StockCorrection]):
        async with self._db_client.tx() as cursor:
            for correction in corrections:
                saved, right = correction.saved, correction.right
                values = {
                    "entity_id": str(entity_id),
                    "ticker": saved.ticker,
                    "isin": saved.isin,
                    "type": saved.type.value if saved.type else None,
                    "right_isin": right.isin,
                    "right_type": right.type.value if right.type else None,
                }
                await cursor.execute(StockIdentityQueries.CORRECT_POSITIONS, values)
                await cursor.execute(StockIdentityQueries.CORRECT_TRANSACTIONS, values)
                if right.isin != saved.isin:
                    moved = {"ticker": saved.ticker, "right_isin": right.isin}
                    await cursor.execute(StockIdentityQueries.MOVE_GOAL, moved)
                    await cursor.execute(StockIdentityQueries.MOVE_INSTRUMENT, moved)
