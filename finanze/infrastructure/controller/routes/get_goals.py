from domain.use_cases.get_goals import GetGoals
from quart import jsonify


async def get_goals(get_goals_uc: GetGoals):
    result = await get_goals_uc.execute()
    return jsonify(result), 200
