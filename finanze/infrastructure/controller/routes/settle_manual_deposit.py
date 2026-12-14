from datetime import date
from uuid import UUID

from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    EntityNotFound,
    InvalidDepositSettlement,
    ManualInvestmentNotFound,
)
from domain.manual_deposit import SettleManualDepositRequest
from domain.use_cases.settle_manual_deposit import SettleManualDeposit
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)
from quart import jsonify, request


async def settle_manual_deposit(settle_uc: SettleManualDeposit):
    body = await request.get_json()
    if not isinstance(body, dict):
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "Expected a JSON object"}
        ), 400

    try:
        req = SettleManualDepositRequest(
            entity_id=UUID(body["entity_id"]),
            entry_id=UUID(body["entry_id"]),
            payout_date=date.fromisoformat(body["payout_date"]),
            interests=Dezimal(str(body.get("interests") or 0)),
            retentions=Dezimal(str(body.get("retentions") or 0)),
            create_investment_tx=bool(body.get("create_investment_tx", True)),
        )
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    try:
        changes = await settle_uc.execute(req)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return jsonify({"code": "NOT_FOUND", "message": str(e)}), 404
    except InvalidDepositSettlement as e:
        return jsonify({"code": e.reason, "message": str(e)}), 400

    return jsonify({"transactions": map_manual_transaction_changes(changes)}), 200
