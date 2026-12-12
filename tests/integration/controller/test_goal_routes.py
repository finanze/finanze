import sqlite3
from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from application.use_cases.create_goal import CreateGoalImpl
from application.use_cases.delete_goal import DeleteGoalImpl
from application.use_cases.get_goals import GetGoalsImpl
from application.use_cases.update_goal import UpdateGoalImpl
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.global_position import ProductType
from domain.transactions import FundTx, Transactions, TxType
from infrastructure.controller.config import quart
from infrastructure.controller.exception_handler import register_exception_handlers
from infrastructure.controller.routes.create_goal import create_goal
from infrastructure.controller.routes.delete_goal import delete_goal
from infrastructure.controller.routes.get_goals import get_goals
from infrastructure.controller.routes.update_goal import update_goal
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.entity.entity_repository import EntitySQLRepository
from infrastructure.repository.goals.goal_repository import GoalRepository
from infrastructure.repository.transaction.transaction_repository import (
    TransactionSQLRepository,
)

ENTITY = Entity(
    id=uuid4(),
    name="Broker",
    natural_id=None,
    type=EntityType.FINANCIAL_INSTITUTION,
    origin=EntityOrigin.MANUAL,
    icon_url=None,
)
ISIN = "IE00B4L5Y983"
URL = "/api/v1/goals"


def _fund_tx(amount, tx_type, day, isin=ISIN, currency="EUR"):
    return FundTx(
        id=uuid4(),
        ref=str(uuid4()),
        name="World fund",
        amount=Dezimal(amount),
        currency=currency,
        type=tx_type,
        date=datetime(*day, 12, tzinfo=tzlocal()),
        entity=ENTITY,
        source=DataSource.REAL,
        product_type=ProductType.FUND,
        price=Dezimal(1),
        shares=Dezimal(amount),
        fees=Dezimal(0),
        net_amount=Dezimal(amount),
        retentions=Dezimal(0),
        isin=isin,
    )


class _Ctx:
    def __init__(self, tx_repo, entities, test_client):
        self.tx_repo = tx_repo
        self.entities = entities
        self.http = test_client

    async def create(self, **body):
        payload = {"product_type": "FUND", "target_amount": 10000, "currency": "EUR"}
        return await self.http.post(URL, json={**payload, **body})

    async def goals(self):
        response = await self.http.get(URL)
        assert response.status_code == 200
        return await response.get_json()


@pytest_asyncio.fixture
async def ctx(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()

    goal_repo = GoalRepository(client)
    tx_repo = TransactionSQLRepository(client)
    await EntitySQLRepository(client).insert(ENTITY)
    entities = AsyncMock()
    entities.get_disabled_entities = AsyncMock(return_value=[])
    exchange_rates = AsyncMock()
    exchange_rates.get = AsyncMock(return_value={"EUR": {"USD": Dezimal("1.25")}})

    get_goals_uc = GetGoalsImpl(goal_repo, tx_repo, entities, exchange_rates)
    create_goal_uc = CreateGoalImpl(goal_repo)
    update_goal_uc = UpdateGoalImpl(goal_repo)
    delete_goal_uc = DeleteGoalImpl(goal_repo)

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = quart(static_dir)
    register_exception_handlers(app)

    @app.route(URL, methods=["GET"])
    async def get_goals_route():
        return await get_goals(get_goals_uc)

    @app.route(URL, methods=["POST"])
    async def create_goal_route():
        return await create_goal(create_goal_uc)

    @app.route(f"{URL}/<goal_id>", methods=["PUT"])
    async def update_goal_route(goal_id: str):
        return await update_goal(update_goal_uc, goal_id)

    @app.route(f"{URL}/<goal_id>", methods=["DELETE"])
    async def delete_goal_route(goal_id: str):
        return await delete_goal(delete_goal_uc, goal_id)

    yield _Ctx(tx_repo, entities, app.test_client())
    connection.close()


@pytest.mark.asyncio
async def test_goal_lifecycle(ctx):
    assert await ctx.goals() == []

    response = await ctx.create(target_date="2030-12-31")
    assert response.status_code == 201
    created = await response.get_json()
    assert created["id"]
    assert created["product_type"] == "FUND"
    assert created["metric"] == "VALUE"
    assert created["target_amount"] == 10000
    assert created["asset_key"] is None
    assert created["target_date"] == "2030-12-31"

    response = await ctx.create(
        asset_key=f" {ISIN} ", asset_name="World fund", target_amount="2500.50"
    )
    assert response.status_code == 201
    asset_goal = await response.get_json()
    assert asset_goal["asset_key"] == ISIN
    assert asset_goal["target_amount"] == 2500.5

    listed = await ctx.goals()
    assert [goal["id"] for goal in listed] == [created["id"], asset_goal["id"]]
    assert listed[0]["created_at"]
    assert listed[0]["contributed"] is None

    response = await ctx.http.put(
        f"{URL}/{created['id']}",
        json={
            "product_type": "CRYPTO",
            "asset_key": "BTC",
            "target_amount": 20000,
            "currency": "usd",
            "target_date": None,
        },
    )
    assert response.status_code == 204
    updated = (await ctx.goals())[0]
    assert updated["product_type"] == "FUND"
    assert updated["asset_key"] is None
    assert updated["target_amount"] == 20000
    assert updated["currency"] == "USD"
    assert updated["target_date"] is None

    response = await ctx.http.delete(f"{URL}/{created['id']}")
    assert response.status_code == 204
    assert [goal["id"] for goal in await ctx.goals()] == [asset_goal["id"]]

    response = await ctx.create()
    assert response.status_code == 201


@pytest.mark.asyncio
async def test_contribution_goals_report_net_contributions_since_start(ctx):
    await ctx.tx_repo.save(
        Transactions(
            investment=[
                _fund_tx("500", TxType.BUY, (2025, 12, 31)),
                _fund_tx("1000", TxType.BUY, (2026, 1, 15)),
                _fund_tx("200", TxType.SELL, (2026, 2, 1)),
                _fund_tx("125", TxType.BUY, (2026, 3, 1), "LU0000000001", "USD"),
                _fund_tx("300", TxType.BUY, (2026, 8, 1)),
            ]
        )
    )

    response = await ctx.create(
        metric="CONTRIBUTED", start_date="2026-01-01", target_date="2026-06-30"
    )
    assert response.status_code == 201
    response = await ctx.create(
        metric="CONTRIBUTED", start_date="2026-01-01", asset_key=ISIN.lower()
    )
    assert response.status_code == 201

    category, asset = await ctx.goals()
    assert category["start_date"] == "2026-01-01"
    assert category["contributed"] == 900
    assert asset["contributed"] == 1100

    ctx.entities.get_disabled_entities.return_value = [ENTITY]
    assert [goal["contributed"] for goal in await ctx.goals()] == [0, 0]


@pytest.mark.asyncio
async def test_contribution_goal_is_unknown_without_exchange_rate(ctx):
    await ctx.tx_repo.save(
        Transactions(
            investment=[_fund_tx("100", TxType.BUY, (2026, 1, 15), ISIN, "JPY")]
        )
    )
    await ctx.create(metric="CONTRIBUTED", start_date="2026-01-01")

    assert (await ctx.goals())[0]["contributed"] is None


@pytest.mark.asyncio
async def test_duplicate_scope_is_rejected(ctx):
    assert (await ctx.create(asset_key="btc", product_type="CRYPTO")).status_code == 201

    response = await ctx.create(
        asset_key="BTC",
        product_type="CRYPTO",
        metric="CONTRIBUTED",
        start_date="2026-01-01",
    )

    assert response.status_code == 409
    assert (await response.get_json())["code"] == "GOAL_ALREADY_EXISTS"
    assert len(await ctx.goals()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"product_type": "NOPE"},
        {"product_type": None},
        {"target_amount": "abc"},
        {"target_amount": None},
        {"target_amount": True},
        {"target_amount": "NaN"},
        {"currency": None},
        {"metric": "SOMETHING"},
        {"target_date": "31/12/2030"},
        {"target_date": 20301231},
        {"start_date": "not-a-date"},
        {"asset_key": ["IE00B4L5Y983"]},
        {"asset_key": "IE00B4L5Y983", "asset_name": {"name": "World"}},
    ],
)
async def test_malformed_goal_requests_are_rejected(ctx, body):
    response = await ctx.create(**body)

    assert response.status_code == 400
    assert (await response.get_json())["code"] == "INVALID_REQUEST"
    assert await ctx.goals() == []


@pytest.mark.asyncio
async def test_goal_request_must_be_a_json_object(ctx):
    response = await ctx.http.post(URL, json=["FUND"])

    assert response.status_code == 400
    assert (await response.get_json())["code"] == "INVALID_REQUEST"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"target_amount": 0},
        {"target_amount": -10},
        {"target_amount": "1e400"},
        {"currency": "EURO"},
        {"product_type": "LOAN"},
        {"product_type": "DEPOSIT", "asset_key": "Deposit 1"},
        {"metric": "CONTRIBUTED"},
        {
            "metric": "CONTRIBUTED",
            "product_type": "DEPOSIT",
            "start_date": "2026-01-01",
        },
        {
            "metric": "CONTRIBUTED",
            "start_date": "2026-06-01",
            "target_date": "2026-01-01",
        },
    ],
)
async def test_invalid_goals_are_rejected(ctx, body):
    response = await ctx.create(**body)

    assert response.status_code == 400
    payload = await response.get_json()
    assert payload["code"] == "INVALID_GOAL"
    assert payload["message"]
    assert await ctx.goals() == []


@pytest.mark.asyncio
async def test_unknown_goal_operations_return_not_found(ctx):
    missing = uuid4()

    response = await ctx.http.put(
        f"{URL}/{missing}",
        json={"product_type": "FUND", "target_amount": 1, "currency": "EUR"},
    )
    assert response.status_code == 404
    assert (await response.get_json())["code"] == "GOAL_NOT_FOUND"

    response = await ctx.http.delete(f"{URL}/{missing}")
    assert response.status_code == 404
    assert (await response.get_json())["code"] == "GOAL_NOT_FOUND"


@pytest.mark.asyncio
async def test_malformed_goal_ids_are_rejected(ctx):
    response = await ctx.http.put(
        f"{URL}/not-a-uuid",
        json={"product_type": "FUND", "target_amount": 1, "currency": "EUR"},
    )
    assert response.status_code == 400

    response = await ctx.http.delete(f"{URL}/not-a-uuid")
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_invalid_update_keeps_the_stored_goal(ctx):
    created = await (await ctx.create()).get_json()

    response = await ctx.http.put(
        f"{URL}/{created['id']}",
        json={"product_type": "FUND", "target_amount": -1, "currency": "EUR"},
    )

    assert response.status_code == 400
    assert (await response.get_json())["code"] == "INVALID_GOAL"
    assert (await ctx.goals())[0]["target_amount"] == 10000
