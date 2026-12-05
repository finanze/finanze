from uuid import UUID

from domain.use_cases.delete_goal import DeleteGoal
from quart import jsonify


async def delete_goal(delete_goal_uc: DeleteGoal, goal_id: str):
    try:
        goal_uuid = UUID(goal_id)
    except ValueError:
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "Invalid UUID format"}
        ), 400

    await delete_goal_uc.execute(goal_uuid)
    return "", 204
