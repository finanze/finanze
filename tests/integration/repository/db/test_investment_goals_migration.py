import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_1_investment_goals import (
    V01301InvestmentGoals,
)


async def _migrate(connection):
    async with DBClient(connection).tx(skip_last_update=True) as cursor:
        await V01301InvestmentGoals().upgrade(
            cursor, DatasourceInitContext(config=None)
        )


@pytest.mark.asyncio
async def test_rerunning_keeps_existing_goals():
    connection = sqlite3.connect(":memory:")
    await _migrate(connection)
    connection.execute(
        """
        INSERT INTO investment_goals (id, product_type, metric, target_amount, currency, created_at)
        VALUES ('g1', 'STOCK_ETF', 'VALUE', '1000', 'EUR', '2026-01-01T00:00:00+00:00')
        """
    )
    connection.commit()

    await _migrate(connection)

    rows = connection.execute("SELECT id FROM investment_goals").fetchall()
    assert rows == [("g1",)]
    index = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'idx_investment_goals_scope'"
    ).fetchone()
    assert index is not None
