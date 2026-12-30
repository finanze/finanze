from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE instruments
      (
          id         CHAR(36)     NOT NULL PRIMARY KEY,
          asset_key  VARCHAR(255) NOT NULL UNIQUE,
          kind       VARCHAR(16)  NOT NULL,
          name       TEXT         NOT NULL,
          issuer     TEXT,
          asset_type VARCHAR(16),
          checked_at DATETIME,
          answered   BOOLEAN      NOT NULL DEFAULT FALSE,
          created_at DATETIME     NOT NULL,
          updated_at DATETIME     NOT NULL
      );

      CREATE TABLE instrument_exposures
      (
          instrument_id CHAR(36)    NOT NULL REFERENCES instruments (id) ON DELETE CASCADE,
          dimension     VARCHAR(16) NOT NULL,
          is_manual     BOOLEAN     NOT NULL,
          weights       JSON        NOT NULL,
          source        VARCHAR(32) NOT NULL,
          updated_at    DATETIME    NOT NULL,
          PRIMARY KEY (instrument_id, dimension, is_manual)
      );
      """


class V013010Instruments(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:10_instruments"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
