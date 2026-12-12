from uuid import UUID

from domain.use_cases.update_goal import UpdateGoal
from infrastructure.controller.mappers.goal_mapper import map_goal
from quart import jsonify, request


async def update_goal(update_goal_uc: UpdateGoal, goal_id: str):
    body = await request.get_json()
    try:
        goal = map_goal(body, UUID(goal_id))
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    await update_goal_uc.execute(goal)
    return "", 204
