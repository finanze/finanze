import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_2_commodity_purchase_date import (
    V01302CommodityPurchaseDate,
)


async def _migrate(connection):
    async with DBClient(connection).tx(skip_last_update=True) as cursor:
        await V01302CommodityPurchaseDate().upgrade(
            cursor, DatasourceInitContext(config=None)
        )


def _columns(connection):
    return [
        row[1] for row in connection.execute("PRAGMA table_info(commodity_positions)")
    ]


@pytest.mark.asyncio
async def test_adds_the_column_and_keeps_existing_pieces():
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE commodity_positions (id CHAR(36) PRIMARY KEY, name TEXT)"
    )
    connection.execute("INSERT INTO commodity_positions VALUES ('c1', 'Coin')")
    connection.commit()

    await _migrate(connection)

    assert "purchase_date" in _columns(connection)
    assert "piece_key" in _columns(connection)
    rows = connection.execute(
        "SELECT id, name, purchase_date, piece_key FROM commodity_positions"
    ).fetchall()
    assert rows == [("c1", "Coin", None, None)]


@pytest.mark.asyncio
async def test_rerunning_over_an_existing_column_keeps_the_dates():
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE commodity_positions (id CHAR(36) PRIMARY KEY, name TEXT)"
    )
    await _migrate(connection)
    connection.execute(
        "INSERT INTO commodity_positions VALUES ('c1', 'Coin', '2020-03-02', 'k1')"
    )
    connection.commit()

    await _migrate(connection)

    assert _columns(connection).count("purchase_date") == 1
    assert _columns(connection).count("piece_key") == 1
    assert connection.execute(
        "SELECT purchase_date, piece_key FROM commodity_positions"
    ).fetchall() == [("2020-03-02", "k1")]


@pytest.mark.asyncio
async def test_a_table_with_the_date_already_gets_the_piece_key():
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE commodity_positions "
        "(id CHAR(36) PRIMARY KEY, name TEXT, purchase_date DATE)"
    )
    connection.execute(
        "INSERT INTO commodity_positions VALUES ('c1', 'Coin', '2020-03-02')"
    )
    connection.commit()

    await _migrate(connection)

    assert _columns(connection) == ["id", "name", "purchase_date", "piece_key"]
