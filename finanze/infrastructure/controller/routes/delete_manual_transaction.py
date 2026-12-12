from uuid import UUID

from domain.manual_holdings import InvalidManualTrade
from domain.use_cases.delete_manual_transaction import DeleteManualTransaction
from infrastructure.controller.routes.manual_holding_errors import (
    invalid_manual_trade_response,
)
from quart import jsonify, request


async def delete_manual_transaction(
    delete_manual_transaction_uc: DeleteManualTransaction, tx_id: str
):
    try:
        tx_uuid = UUID(tx_id)
    except (ValueError, TypeError):
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "Invalid transaction ID"}
        ), 400

    adjust = request.args.get("adjust_position")
    adjust_position = (
        None if adjust is None else adjust.strip().lower() in ("1", "true", "yes")
    )
    try:
        await delete_manual_transaction_uc.execute(tx_uuid, adjust_position)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    except ValueError as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return "", 204
