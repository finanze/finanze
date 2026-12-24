from datetime import date, datetime
from uuid import UUID, uuid4

from application.ports.discarded_suggestion_port import DiscardedSuggestionPort
from dateutil.tz import tzlocal
from domain.global_position import ProductType
from domain.manual_holdings import SuggestionKind
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.suggestion.queries import DiscardedSuggestionQueries


class DiscardedSuggestionRepository(DiscardedSuggestionPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_days(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
    ) -> set[date]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                DiscardedSuggestionQueries.GET_DAYS,
                (kind.value, str(entity_id), product_type.value, asset_key),
            )
            return {date.fromisoformat(row["day"]) for row in await cursor.fetchall()}

    async def add(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
        day: date,
    ) -> None:
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                DiscardedSuggestionQueries.INSERT,
                (
                    str(uuid4()),
                    kind.value,
                    str(entity_id),
                    product_type.value,
                    asset_key,
                    day.isoformat(),
                    datetime.now(tzlocal()).isoformat(),
                ),
            )

    async def remove(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
        day: date,
    ) -> None:
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                DiscardedSuggestionQueries.DELETE,
                (
                    kind.value,
                    str(entity_id),
                    product_type.value,
                    asset_key,
                    day.isoformat(),
                ),
            )
