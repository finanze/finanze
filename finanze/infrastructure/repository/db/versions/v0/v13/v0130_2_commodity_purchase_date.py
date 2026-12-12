from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.upgrader import DBVersionMigration


class V01302CommodityPurchaseDate(DBVersionMigration):
    @property
    def name(self):
        return "v0.13.0:2_commodity_purchase_date"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        await cursor.execute("PRAGMA table_info(commodity_positions)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "purchase_date" not in columns:
            await cursor.execute(
                "ALTER TABLE commodity_positions ADD COLUMN purchase_date DATE"
            )
        # the piece a row continues; rows from before it have none and stand
        # for themselves by their own id
        if "piece_key" not in columns:
            await cursor.execute(
                "ALTER TABLE commodity_positions ADD COLUMN piece_key CHAR(36)"
            )
