from domain.use_cases.create_saved_calculation import CreateSavedCalculation
from infrastructure.controller.mappers.saved_calculation_mapper import (
    map_saved_calculation,
)
from quart import jsonify, request


async def create_saved_calculation(
    create_saved_calculation_uc: CreateSavedCalculation,
):
    body = await request.get_json()
    try:
        calculation = map_saved_calculation(body)
    except (ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    created = await create_saved_calculation_uc.execute(calculation)
    return jsonify(created), 201
