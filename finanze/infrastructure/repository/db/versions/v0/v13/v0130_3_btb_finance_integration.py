from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

SQL = """
      INSERT OR IGNORE INTO external_integrations (id, name, type, status)
      VALUES ('BTB_FINANCE', 'BTB Finance', 'CRYPTO_PROVIDER', 'OFF');

      INSERT OR IGNORE INTO entities (id, name, natural_id, type, origin)
      VALUES ('c0000000-0000-0000-0000-000000000007', 'BTB Finance', NULL, 'CRYPTO_WALLET', 'NATIVE');
      """


class V01303BtbFinanceIntegration(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:3_btb_finance_integration"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(SQL):
            await cursor.execute(statement)
