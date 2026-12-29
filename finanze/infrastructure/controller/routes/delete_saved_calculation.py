from uuid import UUID

from domain.use_cases.delete_saved_calculation import DeleteSavedCalculation
from quart import jsonify


async def delete_saved_calculation(
    delete_saved_calculation_uc: DeleteSavedCalculation, calculation_id: str
):
    try:
        calculation_uuid = UUID(calculation_id)
    except ValueError:
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "Invalid UUID format"}
        ), 400

    await delete_saved_calculation_uc.execute(calculation_uuid)
    return "", 204
