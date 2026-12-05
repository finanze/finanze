from application.ports.goal_port import GoalPort
from domain.exception.exceptions import GoalAlreadyExists
from domain.goal import Goal, normalize_goal, same_scope, validate_goal
from domain.use_cases.create_goal import CreateGoal


class CreateGoalImpl(CreateGoal):
    def __init__(self, goal_port: GoalPort):
        self._goal_port = goal_port

    async def execute(self, goal: Goal) -> Goal:
        goal.id = None
        normalize_goal(goal)
        validate_goal(goal)
        if any(same_scope(goal, other) for other in await self._goal_port.get_all()):
            raise GoalAlreadyExists()
        return await self._goal_port.save(goal)
