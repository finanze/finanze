from domain.use_cases.create_goal import CreateGoal
from infrastructure.controller.mappers.goal_mapper import map_goal
from quart import jsonify, request


async def create_goal(create_goal_uc: CreateGoal):
    body = await request.get_json()
    try:
        goal = map_goal(body)
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    created = await create_goal_uc.execute(goal)
    return jsonify(created), 201
