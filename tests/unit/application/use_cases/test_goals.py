from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.goal_port import GoalPort
from application.ports.transaction_port import TransactionPort
from application.use_cases.create_goal import CreateGoalImpl
from application.use_cases.delete_goal import DeleteGoalImpl
from application.use_cases.get_goals import GetGoalsImpl
from application.use_cases.update_goal import UpdateGoalImpl
from domain.dezimal import Dezimal
from domain.exception.exceptions import GoalAlreadyExists, GoalNotFound, InvalidGoal
from domain.global_position import ProductType
from domain.goal import Goal, GoalMetric
from domain.transactions import Transactions


def _goal(**overrides) -> Goal:
    values = {
        "id": None,
        "product_type": ProductType.FUND,
        "target_amount": Dezimal("10000"),
        "currency": "EUR",
    }
    return Goal(**{**values, **overrides})


@pytest.mark.asyncio
async def test_create_goal_normalizes_and_saves():
    goals = AsyncMock(spec=GoalPort)
    goals.get_all.return_value = [_goal(id=uuid4(), product_type=ProductType.CRYPTO)]
    goals.save.side_effect = lambda goal: goal
    goal = _goal(id=uuid4(), currency="eur", asset_key=" IE00B4L5Y983 ")

    created = await CreateGoalImpl(goals).execute(goal)

    assert created.id is None
    assert created.currency == "EUR"
    assert created.asset_key == "IE00B4L5Y983"
    goals.save.assert_awaited_once_with(goal)


@pytest.mark.asyncio
async def test_create_goal_rejects_a_second_goal_for_the_same_scope():
    goals = AsyncMock(spec=GoalPort)
    goals.get_all.return_value = [_goal(id=uuid4(), asset_key="btc")]

    with pytest.raises(GoalAlreadyExists):
        await CreateGoalImpl(goals).execute(_goal(asset_key="BTC"))

    goals.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_goal_validates_before_reading_or_writing():
    goals = AsyncMock(spec=GoalPort)

    with pytest.raises(InvalidGoal):
        await CreateGoalImpl(goals).execute(_goal(target_amount=Dezimal(0)))

    goals.get_all.assert_not_awaited()
    goals.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_goal_keeps_the_original_scope():
    goals = AsyncMock(spec=GoalPort)
    goal_id = uuid4()
    goals.get_by_id.return_value = _goal(
        id=goal_id, asset_key="IE00B4L5Y983", asset_name="World fund"
    )
    update = _goal(
        id=goal_id,
        product_type=ProductType.CRYPTO,
        asset_key="BTC",
        target_amount=Dezimal("25000"),
        target_date=date(2030, 1, 1),
    )

    await UpdateGoalImpl(goals).execute(update)

    saved = goals.update.await_args.args[0]
    assert saved.product_type == ProductType.FUND
    assert saved.asset_key == "IE00B4L5Y983"
    assert saved.asset_name == "World fund"
    assert saved.target_amount == Dezimal("25000")
    assert saved.target_date == date(2030, 1, 1)


@pytest.mark.asyncio
async def test_update_goal_rejects_invalid_changes():
    goals = AsyncMock(spec=GoalPort)
    goal_id = uuid4()
    goals.get_by_id.return_value = _goal(id=goal_id, product_type=ProductType.DEPOSIT)

    with pytest.raises(InvalidGoal):
        await UpdateGoalImpl(goals).execute(
            _goal(
                id=goal_id,
                metric=GoalMetric.CONTRIBUTED,
                start_date=date(2026, 1, 1),
            )
        )

    goals.update.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["update", "delete"])
async def test_missing_goal_operations_raise_not_found(operation):
    goals = AsyncMock(spec=GoalPort)
    goals.get_by_id.return_value = None
    goal_id = uuid4()

    with pytest.raises(GoalNotFound):
        if operation == "update":
            await UpdateGoalImpl(goals).execute(_goal(id=goal_id))
        else:
            await DeleteGoalImpl(goals).execute(goal_id)

    goals.update.assert_not_awaited()
    goals.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_goal_removes_an_existing_goal():
    goals = AsyncMock(spec=GoalPort)
    goal_id = uuid4()
    goals.get_by_id.return_value = _goal(id=goal_id)

    await DeleteGoalImpl(goals).execute(goal_id)

    goals.delete.assert_awaited_once_with(goal_id)


def _get_goals(goals):
    txs = AsyncMock(spec=TransactionPort)
    txs.get_all.return_value = Transactions(investment=[], account=[])
    entities = AsyncMock(spec=EntityPort)
    entities.get_disabled_entities.return_value = []
    rates = AsyncMock(spec=ExchangeRateStorage)
    rates.get.return_value = {}
    return GetGoalsImpl(goals, txs, entities, rates), txs, entities, rates


@pytest.mark.asyncio
async def test_get_goals_skips_transactions_when_only_value_goals_exist():
    goals = AsyncMock(spec=GoalPort)
    goals.get_all.return_value = [_goal(id=uuid4())]
    use_case, txs, entities, rates = _get_goals(goals)

    result = await use_case.execute()

    assert result[0].contributed is None
    txs.get_all.assert_not_awaited()
    entities.get_disabled_entities.assert_not_awaited()
    rates.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_goals_loads_transactions_once_from_the_eve_of_the_earliest_start():
    goals = AsyncMock(spec=GoalPort)
    goals.get_all.return_value = [
        _goal(id=uuid4(), metric=GoalMetric.CONTRIBUTED, start_date=date(2026, 3, 1)),
        _goal(
            id=uuid4(),
            product_type=ProductType.CRYPTO,
            metric=GoalMetric.CONTRIBUTED,
            start_date=date(2025, 1, 1),
        ),
        _goal(id=uuid4(), product_type=ProductType.DEPOSIT),
    ]
    use_case, txs, _, _ = _get_goals(goals)

    result = await use_case.execute()

    txs.get_all.assert_awaited_once_with(
        excluded_entities=[],
        from_date=date(2024, 12, 31),
        product_types=[ProductType.CRYPTO, ProductType.FUND],
    )
    assert [goal.contributed for goal in result] == [Dezimal(0), Dezimal(0), None]
