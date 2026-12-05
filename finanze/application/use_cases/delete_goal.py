from uuid import UUID

from application.ports.goal_port import GoalPort
from domain.exception.exceptions import GoalNotFound
from domain.use_cases.delete_goal import DeleteGoal


class DeleteGoalImpl(DeleteGoal):
    def __init__(self, goal_port: GoalPort):
        self._goal_port = goal_port

    async def execute(self, goal_id: UUID):
        if await self._goal_port.get_by_id(goal_id) is None:
            raise GoalNotFound()
        await self._goal_port.delete(goal_id)
