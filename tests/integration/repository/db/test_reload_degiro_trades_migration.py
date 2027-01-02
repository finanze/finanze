import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from domain.native_entities import DEGIRO, MY_INVESTOR
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_13_reload_degiro_trades import (
    V013013ReloadDegiroTrades,
)


@pytest.mark.asyncio
async def test_deletes_only_the_trades_read_from_degiro():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE sys_config (key TEXT PRIMARY KEY, value TEXT)")
    connection.execute("CREATE TABLE investment_transactions (id, entity_id, source)")
    connection.executemany(
        "INSERT INTO investment_transactions VALUES (?, ?, ?)",
        [
            ("degiro", str(DEGIRO.id), "REAL"),
            ("degiro-manual", str(DEGIRO.id), "MANUAL"),
            ("myinvestor", str(MY_INVESTOR.id), "REAL"),
        ],
    )
    connection.commit()

    async with DBClient(connection).tx() as cursor:
        await V013013ReloadDegiroTrades().upgrade(
            cursor, DatasourceInitContext(config=None)
        )

    rows = connection.execute("SELECT id FROM investment_transactions").fetchall()
    connection.close()
    assert [row[0] for row in rows] == ["degiro-manual", "myinvestor"]
