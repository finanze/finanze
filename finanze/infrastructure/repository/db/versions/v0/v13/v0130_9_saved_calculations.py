from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBCursor
from infrastructure.repository.db.query_mixin import QueryMixin
from infrastructure.repository.db.upgrader import DBVersionMigration

DDL = """
      CREATE TABLE saved_calculations
      (
          id         CHAR(36)    NOT NULL PRIMARY KEY,
          type       VARCHAR(16) NOT NULL,
          name       TEXT        NOT NULL,
          data       JSON        NOT NULL,
          created_at DATETIME    NOT NULL,
          updated_at DATETIME    NOT NULL
      );
      """


class V01309SavedCalculations(DBVersionMigration, QueryMixin):
    @property
    def name(self):
        return "v0.13.0:9_saved_calculations"

    async def upgrade(self, cursor: DBCursor, context: DatasourceInitContext):
        for statement in self.parse_block(DDL):
            await cursor.execute(statement)
