from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE IF NOT EXISTS investment_goals
      (
          id            CHAR(36)    NOT NULL PRIMARY KEY,
          product_type  VARCHAR(32) NOT NULL,
          asset_key     TEXT,
          asset_name    TEXT,
          metric        VARCHAR(16) NOT NULL,
          target_amount TEXT        NOT NULL,
          currency      CHAR(3)     NOT NULL,
          start_date    DATE,
          target_date   DATE,
          created_at    DATETIME    NOT NULL
      );

      CREATE UNIQUE INDEX IF NOT EXISTS idx_investment_goals_scope
          ON investment_goals (product_type, UPPER(COALESCE(asset_key, '')));
      """


class V01301InvestmentGoals(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:1_investment_goals"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
