import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_3_discarded_dividends import (
    V01303DiscardedDividends,
)
from infrastructure.repository.db.versions.v0.v13.v0130_4_discarded_suggestions import (
    V01304DiscardedSuggestions,
)


async def _migrate(connection, migration):
    async with DBClient(connection).tx(skip_last_update=True) as cursor:
        await migration.upgrade(cursor, DatasourceInitContext(config=None))


@pytest.mark.asyncio
async def test_keeps_the_dividends_discarded_so_far():
    connection = sqlite3.connect(":memory:")
    await _migrate(connection, V01303DiscardedDividends())
    connection.execute(
        """
        INSERT INTO discarded_dividends
            (id, entity_id, product_type, asset_key, ex_date, created_at)
        VALUES ('d1', 'e1', 'STOCK_ETF', 'ES01', '2025-04-10', '2026-01-01T00:00:00')
        """
    )
    connection.commit()

    await _migrate(connection, V01304DiscardedSuggestions())

    assert connection.execute("SELECT * FROM discarded_suggestions").fetchall() == [
        (
            "d1",
            "DIVIDEND",
            "e1",
            "STOCK_ETF",
            "ES01",
            "2025-04-10",
            "2026-01-01T00:00:00",
        )
    ]
    assert (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'discarded_dividends'"
        ).fetchone()
        is None
    )
