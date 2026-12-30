from dataclasses import asdict

from quart import jsonify, request

from domain.exception.exceptions import CalculationInputError
from domain.loan_simulation import LoanSimulationParams
from domain.use_cases.simulate_loan import SimulateLoan


async def simulate_loan(simulate_loan_uc: SimulateLoan):
    body = await request.get_json() or {}
    try:
        params = LoanSimulationParams(**body)
        result = await simulate_loan_uc.execute(params)
    except (TypeError, ValueError, CalculationInputError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return jsonify(asdict(result)), 200
