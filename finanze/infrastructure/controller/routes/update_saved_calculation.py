from uuid import UUID

from domain.use_cases.update_saved_calculation import UpdateSavedCalculation
from infrastructure.controller.mappers.saved_calculation_mapper import (
    map_saved_calculation,
)
from quart import jsonify, request


async def update_saved_calculation(
    update_saved_calculation_uc: UpdateSavedCalculation, calculation_id: str
):
    body = await request.get_json()
    try:
        calculation = map_saved_calculation(body, UUID(calculation_id))
    except (ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    updated = await update_saved_calculation_uc.execute(calculation)
    return jsonify(updated), 200
