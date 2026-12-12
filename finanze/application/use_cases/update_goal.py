from application.ports.goal_port import GoalPort
from domain.exception.exceptions import GoalNotFound
from domain.goal import Goal, normalize_goal, validate_goal
from domain.use_cases.update_goal import UpdateGoal


class UpdateGoalImpl(UpdateGoal):
    def __init__(self, goal_port: GoalPort):
        self._goal_port = goal_port

    async def execute(self, goal: Goal):
        existing = await self._goal_port.get_by_id(goal.id)
        if existing is None:
            raise GoalNotFound()

        goal.product_type = existing.product_type
        goal.asset_key = existing.asset_key
        if goal.asset_name is None:
            goal.asset_name = existing.asset_name
        normalize_goal(goal)
        validate_goal(goal)
        await self._goal_port.update(goal)
