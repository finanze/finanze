from datetime import date
from uuid import UUID

from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AlternativeInvestmentNotFound,
    InvalidAlternativeValuation,
)
from domain.global_position import SaveAlternativeValuationRequest
from domain.use_cases.save_alternative_valuation import SaveAlternativeValuation
from quart import jsonify, request


async def save_alternative_valuation(save_uc: SaveAlternativeValuation):
    body = await request.get_json()

    try:
        account_id = body.get("entity_account_id")
        req = SaveAlternativeValuationRequest(
            entity_id=UUID(body["entity_id"]),
            entity_account_id=UUID(account_id) if account_id else None,
            key=str(body["key"]),
            date=date.fromisoformat(body["date"]),
            value=Dezimal(str(body["value"])),
            note=(body.get("note") or "").strip() or None,
        )
    except (KeyError, ValueError, TypeError, ArithmeticError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    try:
        valuation = await save_uc.execute(req)
    except InvalidAlternativeValuation as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400
    except AlternativeInvestmentNotFound as e:
        return jsonify({"code": "NOT_FOUND", "message": str(e)}), 404

    return jsonify(valuation), 200
