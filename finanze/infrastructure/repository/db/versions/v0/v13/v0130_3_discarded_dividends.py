from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE IF NOT EXISTS discarded_dividends
      (
          id           CHAR(36)    NOT NULL PRIMARY KEY,
          entity_id    CHAR(36)    NOT NULL
              REFERENCES entities (id) ON DELETE CASCADE ON UPDATE CASCADE,
          product_type VARCHAR(32) NOT NULL,
          asset_key    TEXT        NOT NULL,
          ex_date      DATE        NOT NULL,
          created_at   DATETIME    NOT NULL,
          UNIQUE (entity_id, product_type, asset_key, ex_date)
      );
      """


class V01303DiscardedDividends(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:3_discarded_dividends"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
