from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

# Up to now it was worked out in all the interests of the accounts of MyInvestor
# and B100, in Wecity, and in the payouts of Urbanitae kept as a single movement
SQL = """
      ALTER TABLE account_transactions
          ADD COLUMN retentions_estimated BOOLEAN NOT NULL DEFAULT FALSE;

      ALTER TABLE investment_transactions
          ADD COLUMN retentions_estimated BOOLEAN NOT NULL DEFAULT FALSE;

      UPDATE account_transactions
      SET retentions_estimated = TRUE
      WHERE source = 'REAL'
        AND type = 'INTEREST'
        AND CAST(retentions AS REAL) <> 0
        AND entity_id IN ('e0000000-0000-0000-0000-000000000001',
                          'e0000000-0000-0000-0000-000000000014');

      UPDATE investment_transactions
      SET retentions_estimated = TRUE
      WHERE source = 'REAL'
        AND type IN ('INTEREST', 'DIVIDEND')
        AND CAST(retentions AS REAL) <> 0
        AND (entity_id = 'e0000000-0000-0000-0000-000000000005'
          OR (entity_id = 'e0000000-0000-0000-0000-000000000004'
              AND ref NOT LIKE '%-INTEREST'));
      """


class V01308EstimatedRetentions(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:8_estimated_retentions"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(SQL):
            await cursor.execute(statement)
