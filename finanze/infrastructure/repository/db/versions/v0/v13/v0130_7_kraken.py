from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.upgrader import DBVersionMigration


class V01307Kraken(DBVersionMigration):
    @property
    def name(self):
        return "v0.13.0:7_kraken"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        await cursor.execute(
            """
            INSERT OR IGNORE INTO entities (id, name, natural_id, type, origin)
            VALUES ('ce000000-0000-0000-0000-000000000002', 'Kraken', NULL, 'CRYPTO_EXCHANGE', 'NATIVE');
            """
        )
