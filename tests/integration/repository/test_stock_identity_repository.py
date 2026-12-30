import sqlite3
from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.global_position import (
    EquityType,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.instrument_exposure import InstrumentKind, RegisteredInstrument
from domain.native_entities import F24, IBKR
from domain.stock_identity import StockCorrection, StockIdentity, stock_corrections
from domain.transactions import StockTx, Transactions, TxType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.instrument.instrument_repository import (
    InstrumentRepository,
)
from infrastructure.repository.instrument.stock_identity_repository import (
    StockIdentityRepository,
)
from infrastructure.repository.position.position_repository import (
    PositionSQLRepository,
)
from infrastructure.repository.transaction.transaction_repository import (
    TransactionSQLRepository,
)

APPLE, WORLD = "US0378331005", "IE00B4L5Y983"
STOCK, ETF = EquityType.STOCK, EquityType.ETF
REAL, MANUAL = DataSource.REAL, DataSource.MANUAL


@pytest_asyncio.fixture
async def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    yield client, connection
    connection.close()


async def _hold(client, *stocks, entity=IBKR, source=REAL):
    entries = [
        StockDetail(
            id=uuid4(),
            name=ticker,
            ticker=ticker,
            isin=isin,
            shares=Dezimal(1),
            market_value=Dezimal(1),
            currency="EUR",
            type=type,
            initial_investment=Dezimal(1),
            source=source,
        )
        for ticker, isin, type in stocks
    ]
    await PositionSQLRepository(client).save(
        GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.STOCK_ETF: StockInvestments(entries)},
            source=source,
        )
    )


async def _trade(client, *stocks, entity=IBKR, source=REAL):
    await TransactionSQLRepository(client).save(
        Transactions(
            investment=[
                StockTx(
                    id=uuid4(),
                    ref=str(uuid4()),
                    name=ticker,
                    amount=Dezimal(1),
                    currency="EUR",
                    type=TxType.BUY,
                    date=datetime(2025, 6, 1, tzinfo=tzlocal()),
                    entity=entity,
                    source=source,
                    product_type=ProductType.STOCK_ETF,
                    isin=isin,
                    ticker=ticker,
                    shares=Dezimal(1),
                    price=Dezimal(1),
                    fees=Dezimal(0),
                    equity_type=type,
                )
                for ticker, isin, type in stocks
            ]
        )
    )


def _positions(connection):
    return [
        tuple(row)
        for row in connection.execute(
            "SELECT ticker, isin, type FROM stock_positions ORDER BY rowid"
        )
    ]


def _trades(connection):
    return [
        tuple(row)
        for row in connection.execute(
            "SELECT ticker, isin, product_subtype FROM investment_transactions "
            "ORDER BY rowid"
        )
    ]


@pytest.mark.asyncio
async def test_what_was_saved_with_the_ticker_as_isin_gets_the_right_one(db):
    client, connection = db
    repository = StockIdentityRepository(client)
    await _hold(client, ("AAPL", "AAPL", STOCK), ("IWDA", "IWDA", STOCK))
    await _trade(client, ("AAPL", APPLE, STOCK), ("IWDA", None, STOCK))
    await _hold(client, ("AAPL", APPLE, STOCK), ("IWDA", WORLD, ETF))

    corrections = stock_corrections(await repository.get_by_entity(IBKR.id))
    await repository.correct(IBKR.id, corrections)

    right = [("AAPL", APPLE, "STOCK"), ("IWDA", WORLD, "ETF")]
    assert _positions(connection) == right * 2
    assert _trades(connection) == right
    # and there is nothing else to correct
    assert stock_corrections(await repository.get_by_entity(IBKR.id)) == []


@pytest.mark.asyncio
async def test_only_what_the_entity_told_is_looked_at(db):
    client, connection = db
    repository = StockIdentityRepository(client)
    wrong = ("AAPL", "AAPL", STOCK)
    await _hold(client, wrong)
    await _hold(client, wrong, source=MANUAL)
    await _hold(client, wrong, entity=F24)
    await _trade(client, wrong, source=MANUAL)

    assert await repository.get_by_entity(IBKR.id) == [StockIdentity(*wrong)]
    await repository.correct(
        IBKR.id,
        [StockCorrection(StockIdentity(*wrong), StockIdentity("AAPL", APPLE, STOCK))],
    )

    assert _positions(connection) == [
        ("AAPL", APPLE, "STOCK"),
        ("AAPL", "AAPL", "STOCK"),
        ("AAPL", "AAPL", "STOCK"),
    ]
    assert _trades(connection) == [("AAPL", "AAPL", "STOCK")]


def _add_goal(connection, asset_key):
    connection.execute(
        "INSERT INTO investment_goals (id, product_type, asset_key, metric, "
        "target_amount, currency, created_at) "
        "VALUES (?, 'STOCK_ETF', ?, 'VALUE', '100', 'EUR', '2026-01-01')",
        (str(uuid4()), asset_key),
    )
    connection.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("already", [False, True])
async def test_goals_and_what_the_user_said_follow_the_stock(db, already):
    client, connection = db
    instruments = InstrumentRepository(client)
    for key in ["AAPL"] + [APPLE] * already:
        _add_goal(connection, key)
        await instruments.save(
            RegisteredInstrument(uuid4(), key, InstrumentKind.STOCK, "Apple")
        )

    await StockIdentityRepository(client).correct(
        IBKR.id,
        [
            StockCorrection(
                StockIdentity("AAPL", "", STOCK), StockIdentity("AAPL", APPLE, STOCK)
            )
        ],
    )

    # the ones there already were for that ISIN stay as they are
    keys = ["AAPL", APPLE] if already else [APPLE]
    goals = connection.execute("SELECT asset_key FROM investment_goals").fetchall()
    assert sorted(goal["asset_key"] for goal in goals) == keys
    assert sorted(i.key for i in await instruments.get_all()) == keys
