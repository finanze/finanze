import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions

# A row with a fixed id may already be there when its migration runs: public
# keys are downloaded by older versions, and B100's one left the app unable to
# start. Earlier migrations are released and their other rows have no such source.
FIRST_CHECKED = "v0.13.0:0_anthropic_integration"
NAMES = [v.name for v in versions]
CHECKED = ["v0.9.0:5_b100", *NAMES[NAMES.index(FIRST_CHECKED) :]]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


async def _upgrade(conn, name: str, including: bool) -> None:
    registry = versions[: NAMES.index(name) + including]
    await DatabaseUpgrader(
        DBClient(conn), registry, DatasourceInitContext(config=None)
    ).upgrade()


def _columns(conn, table: str) -> list[sqlite3.Row]:
    return conn.execute(f'PRAGMA table_info("{table}")').fetchall()


def _rows(conn) -> dict[tuple, dict]:
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name NOT IN ('migrations', 'sys_config')"
    ).fetchall()
    rows = {}
    for (table,) in tables:
        key = [c["name"] for c in _columns(conn, table) if c["pk"]]
        for row in conn.execute(f'SELECT * FROM "{table}"'):
            rows[(table, *(row[k] for k in key))] = dict(row)
    return rows


async def _rows_added_by(name: str) -> dict[tuple, dict]:
    conn = _connect()
    await _upgrade(conn, name, including=False)
    before = _rows(conn)
    await _upgrade(conn, name, including=True)
    added = {k: row for k, row in _rows(conn).items() if k not in before}
    conn.close()
    return added


@pytest.mark.asyncio
@pytest.mark.parametrize("name", CHECKED)
async def test_runs_when_its_rows_are_already_there(name):
    # rows with a random id differ between two runs and cannot collide
    again = await _rows_added_by(name)
    fixed = {k: r for k, r in (await _rows_added_by(name)).items() if k in again}

    conn = _connect()
    await _upgrade(conn, name, including=False)
    for (table, *_), row in fixed.items():
        row = {
            c["name"]: row[c["name"]] for c in _columns(conn, table) if c["name"] in row
        }
        if row:
            columns = ", ".join(f'"{column}"' for column in row)
            marks = ", ".join("?" * len(row))
            conn.execute(
                f'INSERT INTO "{table}" ({columns}) VALUES ({marks})',
                tuple(row.values()),
            )

    await _upgrade(conn, name, including=True)

    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()
