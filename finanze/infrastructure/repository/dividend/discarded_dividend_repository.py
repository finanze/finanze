from datetime import date, datetime
from uuid import UUID, uuid4

from application.ports.discarded_dividend_port import DiscardedDividendPort
from dateutil.tz import tzlocal
from domain.global_position import ProductType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.dividend.queries import DiscardedDividendQueries


class DiscardedDividendRepository(DiscardedDividendPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_ex_dates(
        self, entity_id: UUID, product_type: ProductType, asset_key: str
    ) -> set[date]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                DiscardedDividendQueries.GET_EX_DATES,
                (str(entity_id), product_type.value, asset_key),
            )
            return {
                date.fromisoformat(row["ex_date"]) for row in await cursor.fetchall()
            }

    async def add(
        self, entity_id: UUID, product_type: ProductType, asset_key: str, ex_date: date
    ) -> None:
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                DiscardedDividendQueries.INSERT,
                (
                    str(uuid4()),
                    str(entity_id),
                    product_type.value,
                    asset_key,
                    ex_date.isoformat(),
                    datetime.now(tzlocal()).isoformat(),
                ),
            )

    async def remove(
        self, entity_id: UUID, product_type: ProductType, asset_key: str, ex_date: date
    ) -> None:
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                DiscardedDividendQueries.DELETE,
                (str(entity_id), product_type.value, asset_key, ex_date.isoformat()),
            )
