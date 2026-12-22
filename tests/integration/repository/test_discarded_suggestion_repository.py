import sqlite3
from datetime import date
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio

from domain.data_init import DatasourceInitContext
from domain.global_position import ProductType
from domain.manual_holdings import SuggestionKind
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.suggestion.discarded_suggestion_repository import (
    DiscardedSuggestionRepository,
)

DAY = date(2025, 4, 10)
STOCK, FUND = ProductType.STOCK_ETF, ProductType.FUND
DIVIDEND, SPLIT = SuggestionKind.DIVIDEND, SuggestionKind.SPLIT


@pytest_asyncio.fixture
async def database():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    yield connection, DiscardedSuggestionRepository(client)
    connection.close()


def _entities(connection) -> list[UUID]:
    rows = connection.execute("SELECT id FROM entities LIMIT 2").fetchall()
    return [UUID(row["id"]) for row in rows]


@pytest.mark.asyncio
async def test_keeps_them_by_entity_and_asset(database):
    connection, repository = database
    entity_id, other_id = _entities(connection)

    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", DAY)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", DAY)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", date(2025, 10, 9))

    assert await repository.get_days(DIVIDEND, entity_id, STOCK, "ES01") == {
        DAY,
        date(2025, 10, 9),
    }
    for elsewhere in (
        (DIVIDEND, other_id, STOCK, "ES01"),
        (DIVIDEND, entity_id, STOCK, "ES02"),
        (DIVIDEND, entity_id, FUND, "ES01"),
        (DIVIDEND, uuid4(), STOCK, "ES01"),
        (SPLIT, entity_id, STOCK, "ES01"),
    ):
        assert await repository.get_days(*elsewhere) == set()


@pytest.mark.asyncio
async def test_removing_one_leaves_the_others(database):
    connection, repository = database
    entity_id, _ = _entities(connection)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", DAY)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", date(2025, 10, 9))

    await repository.remove(DIVIDEND, entity_id, STOCK, "ES01", DAY)
    await repository.remove(DIVIDEND, entity_id, STOCK, "ES01", DAY)

    assert await repository.get_days(DIVIDEND, entity_id, STOCK, "ES01") == {
        date(2025, 10, 9)
    }


@pytest.mark.asyncio
async def test_a_split_and_a_dividend_of_the_same_day_are_apart(database):
    connection, repository = database
    entity_id, _ = _entities(connection)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", DAY)
    await repository.add(SPLIT, entity_id, STOCK, "ES01", DAY)

    await repository.remove(DIVIDEND, entity_id, STOCK, "ES01", DAY)

    assert await repository.get_days(DIVIDEND, entity_id, STOCK, "ES01") == set()
    assert await repository.get_days(SPLIT, entity_id, STOCK, "ES01") == {DAY}


@pytest.mark.asyncio
async def test_they_go_with_their_entity(database):
    connection, repository = database
    entity_id, _ = _entities(connection)
    await repository.add(DIVIDEND, entity_id, STOCK, "ES01", DAY)

    connection.execute("DELETE FROM entities WHERE id = ?", (str(entity_id),))

    assert await repository.get_days(DIVIDEND, entity_id, STOCK, "ES01") == set()
