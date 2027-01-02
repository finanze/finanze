from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.upgrader import DBVersionMigration


class V013013ReloadDegiroTrades(DBVersionMigration):
    @property
    def name(self):
        return "v0.13.0:13_reload_degiro_trades"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        # Their amounts and the shares of the sales were stored wrong. The next update
        # brings them all again
        await cursor.execute(
            """
            DELETE
            FROM investment_transactions
            WHERE source = 'REAL'
              AND entity_id = 'e0000000-0000-0000-0000-000000000012'
            """
        )
