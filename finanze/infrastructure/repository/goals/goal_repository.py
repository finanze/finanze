from datetime import date, datetime
from typing import Optional
from uuid import UUID, uuid4

from application.ports.goal_port import GoalPort
from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.goal import Goal, GoalMetric
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.goals.queries import GoalQueries


def _to_date(value) -> Optional[date]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _to_datetime(value) -> Optional[datetime]:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _map_goal_row(row) -> Goal:
    return Goal(
        id=UUID(row["id"]),
        product_type=ProductType(row["product_type"]),
        asset_key=row["asset_key"],
        asset_name=row["asset_name"],
        metric=GoalMetric(row["metric"]),
        target_amount=Dezimal(row["target_amount"]),
        currency=row["currency"],
        start_date=_to_date(row["start_date"]),
        target_date=_to_date(row["target_date"]),
        created_at=_to_datetime(row["created_at"]),
    )


def _iso(day: Optional[date]) -> Optional[str]:
    return day.isoformat() if day else None


class GoalRepository(GoalPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_all(self) -> list[Goal]:
        async with self._db_client.read() as cursor:
            await cursor.execute(GoalQueries.GET_ALL)
            return [_map_goal_row(row) for row in await cursor.fetchall()]

    async def get_by_id(self, goal_id: UUID) -> Optional[Goal]:
        async with self._db_client.read() as cursor:
            await cursor.execute(GoalQueries.GET_BY_ID, (str(goal_id),))
            row = await cursor.fetchone()
            return _map_goal_row(row) if row else None

    async def save(self, goal: Goal) -> Goal:
        if goal.id is None:
            goal.id = uuid4()
        goal.created_at = datetime.now(tzlocal())
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                GoalQueries.INSERT,
                (
                    str(goal.id),
                    goal.product_type.value,
                    goal.asset_key,
                    goal.asset_name,
                    goal.metric.value,
                    str(goal.target_amount),
                    goal.currency,
                    _iso(goal.start_date),
                    _iso(goal.target_date),
                    goal.created_at.isoformat(),
                ),
            )
        return goal

    async def update(self, goal: Goal):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                GoalQueries.UPDATE,
                (
                    goal.asset_name,
                    goal.metric.value,
                    str(goal.target_amount),
                    goal.currency,
                    _iso(goal.start_date),
                    _iso(goal.target_date),
                    str(goal.id),
                ),
            )

    async def delete(self, goal_id: UUID):
        async with self._db_client.tx() as cursor:
            await cursor.execute(GoalQueries.DELETE, (str(goal_id),))
