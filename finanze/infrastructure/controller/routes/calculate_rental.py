from dataclasses import asdict

from quart import jsonify, request

from domain.exception.exceptions import CalculationInputError
from domain.rental_calculator import RentalParams
from domain.use_cases.calculate_rental import CalculateRental


async def calculate_rental(calculate_rental_uc: CalculateRental):
    body = await request.get_json() or {}
    try:
        params = RentalParams(**body)
        result = await calculate_rental_uc.execute(params)
    except (TypeError, ValueError, CalculationInputError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return jsonify(asdict(result)), 200
