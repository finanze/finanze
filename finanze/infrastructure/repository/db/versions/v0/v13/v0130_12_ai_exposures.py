from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.upgrader import DBVersionMigration


class V013012AIExposures(DBVersionMigration):
    @property
    def name(self):
        return "v0.13.0:12_ai_exposures"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        await cursor.execute("PRAGMA table_info(instrument_exposures)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "origin" not in columns:
            await cursor.execute(
                "ALTER TABLE instrument_exposures ADD COLUMN origin JSON"
            )
