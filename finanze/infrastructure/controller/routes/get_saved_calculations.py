from domain.use_cases.get_saved_calculations import GetSavedCalculations
from quart import jsonify


async def get_saved_calculations(get_saved_calculations_uc: GetSavedCalculations):
    result = await get_saved_calculations_uc.execute()
    return jsonify(result), 200
