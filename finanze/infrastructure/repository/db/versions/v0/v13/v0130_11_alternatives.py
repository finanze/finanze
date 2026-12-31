from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE alternative_positions
      (
          id                 CHAR(36)    NOT NULL PRIMARY KEY,
          global_position_id CHAR(36)    NOT NULL REFERENCES global_positions (id) ON DELETE CASCADE ON UPDATE CASCADE,
          asset_key          TEXT,
          name               TEXT        NOT NULL,
          structure          VARCHAR(16) NOT NULL,
          category           VARCHAR(32) NOT NULL,
          state              VARCHAR(32) NOT NULL,
          currency           CHAR(3)     NOT NULL,
          amount             TEXT        NOT NULL,
          pending_amount     TEXT        NOT NULL,
          market_value       TEXT        NOT NULL,
          value_source       VARCHAR(16) NOT NULL,
          value_date         DATE,
          start              DATETIME    NOT NULL,
          last_invest_date   DATETIME    NOT NULL,
          interest_rate      TEXT,
          maturity           DATE,
          info               JSON
      );

      CREATE INDEX idx_altp_global_position_id ON alternative_positions (global_position_id);
      CREATE INDEX idx_altp_asset_key ON alternative_positions (asset_key);

      CREATE TABLE alternative_valuations
      (
          id                CHAR(36) NOT NULL PRIMARY KEY,
          entity_id         CHAR(36) NOT NULL REFERENCES entities (id) ON DELETE CASCADE ON UPDATE CASCADE,
          entity_account_id CHAR(36) REFERENCES entity_accounts (id) ON DELETE CASCADE ON UPDATE CASCADE,
          asset_key         TEXT     NOT NULL,
          date              DATE     NOT NULL,
          value             TEXT     NOT NULL,
          pending_amount    TEXT     NOT NULL,
          note              TEXT,
          created_at        DATETIME NOT NULL
      );

      CREATE INDEX idx_altv_asset ON alternative_valuations (entity_id, asset_key);

      ALTER TABLE investment_historic ADD COLUMN info JSON;
      """


class V013011Alternatives(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:11_alternatives"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
