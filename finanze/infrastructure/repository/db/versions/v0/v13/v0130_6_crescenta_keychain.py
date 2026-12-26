from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

# bundled keys count as outdated, so the published ones are fetched on the first login
SQL = """
      INSERT OR IGNORE INTO public_keychain (key, value, algo, version, updated_at)
      VALUES ('ef096d54fedf1d03', '2KjhoOmC7pePu-iVkJ7hsdjduTag7F4', 1, 1, '1970-01-01T00:00:00+00:00');

      UPDATE public_keychain
      SET updated_at = '1970-01-01T00:00:00+00:00';
      """


class V01306CrescentaKeychain(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:6_crescenta_keychain"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(SQL):
            await cursor.execute(statement)
