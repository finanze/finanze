from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE discarded_suggestions
      (
          id           CHAR(36)    NOT NULL PRIMARY KEY,
          kind         VARCHAR(32) NOT NULL,
          entity_id    CHAR(36)    NOT NULL
              REFERENCES entities (id) ON DELETE CASCADE ON UPDATE CASCADE,
          product_type VARCHAR(32) NOT NULL,
          asset_key    TEXT        NOT NULL,
          day          DATE        NOT NULL,
          created_at   DATETIME    NOT NULL,
          UNIQUE (kind, entity_id, product_type, asset_key, day)
      );

      INSERT INTO discarded_suggestions (id, kind, entity_id, product_type,
                                         asset_key, day, created_at)
      SELECT id, 'DIVIDEND', entity_id, product_type, asset_key, ex_date, created_at
      FROM discarded_dividends;

      DROP TABLE discarded_dividends;
      """


class V01304DiscardedSuggestions(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:4_discarded_suggestions"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
