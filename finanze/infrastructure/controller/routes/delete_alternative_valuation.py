from uuid import UUID

from domain.exception.exceptions import AlternativeValuationNotFound
from domain.use_cases.delete_alternative_valuation import DeleteAlternativeValuation
from quart import jsonify


async def delete_alternative_valuation(
    delete_uc: DeleteAlternativeValuation, valuation_id: str
):
    try:
        valuation_uuid = UUID(valuation_id)
    except ValueError as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    try:
        await delete_uc.execute(valuation_uuid)
    except AlternativeValuationNotFound as e:
        return jsonify({"code": "NOT_FOUND", "message": str(e)}), 404

    return "", 204
