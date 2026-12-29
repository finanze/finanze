import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from domain.native_entities import B100, ING, MY_INVESTOR, URBANITAE, WECITY
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_8_estimated_retentions import (
    V01308EstimatedRetentions,
)

COLUMNS = "id, entity_id, ref, source, type, amount, retentions"

ACCOUNT = [
    ("myinvestor", MY_INVESTOR, "a", "REAL", "INTEREST", "10", "1.90"),
    ("b100-reversed", B100, "b", "REAL", "INTEREST", "-10", "-1.90"),
    ("b100-none", B100, "c", "REAL", "INTEREST", "10", "0.00"),
    ("b100-transfer", B100, "d", "REAL", "INFLOW", "10", "1.90"),
    ("b100-manual", B100, "e", "MANUAL", "INTEREST", "10", "1.90"),
    ("ing", ING, "f", "REAL", "INTEREST", "10", "1.90"),
]
INVESTMENT = [
    ("wecity", WECITY, "g", "REAL", "INTEREST", "10", "1.90"),
    ("wecity-investment", WECITY, "h", "REAL", "INVESTMENT", "10", "0"),
    ("urbanitae-whole", URBANITAE, "i", "REAL", "INTEREST", "10", "1.90"),
    ("urbanitae-split", URBANITAE, "j-INTEREST", "REAL", "INTEREST", "10", "1.90"),
    ("myinvestor-deposit", MY_INVESTOR, "k_INT", "REAL", "INTEREST", "10", "1.90"),
]


@pytest.mark.asyncio
async def test_marks_what_was_worked_out_and_keeps_the_amounts():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE sys_config (key TEXT PRIMARY KEY, value TEXT)")
    for table, rows in (
        ("account_transactions", ACCOUNT),
        ("investment_transactions", INVESTMENT),
    ):
        connection.execute(f"CREATE TABLE {table} ({COLUMNS})")
        connection.executemany(
            f"INSERT INTO {table} ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(id_, str(entity.id), *rest) for id_, entity, *rest in rows],
        )
    connection.commit()

    async with DBClient(connection).tx() as cursor:
        await V01308EstimatedRetentions().upgrade(
            cursor, DatasourceInitContext(config=None)
        )

    marked = set()
    for table, rows in (
        ("account_transactions", ACCOUNT),
        ("investment_transactions", INVESTMENT),
    ):
        stored = connection.execute(
            f"SELECT id, amount, retentions, retentions_estimated FROM {table}"
        ).fetchall()
        assert [row[:3] for row in stored] == [(row[0], row[5], row[6]) for row in rows]
        marked |= {row[0] for row in stored if row[3]}
    connection.close()
    assert marked == {"myinvestor", "b100-reversed", "wecity", "urbanitae-whole"}
