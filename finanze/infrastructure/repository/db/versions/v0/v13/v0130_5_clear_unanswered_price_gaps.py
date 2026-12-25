from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

# failing to ask Yahoo used to be cached as a definitive absence of prices
SQL = """
      DELETE
      FROM instrument_no_result;

      DELETE
      FROM instrument_price_gap;
      """


class V01305ClearUnansweredPriceGaps(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:5_clear_unanswered_price_gaps"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(SQL):
            await cursor.execute(statement)
