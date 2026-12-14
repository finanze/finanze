from domain.exception.exceptions import ManualAccountNotFound
from domain.use_cases.add_manual_transaction import AddManualTransaction
from quart import jsonify, request
from domain.manual_holdings import InvalidManualTrade
from infrastructure.controller.routes.manual_holding_errors import (
    invalid_manual_trade_response,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_add_manual_transaction,
)


async def add_manual_transaction(add_manual_transaction_uc: AddManualTransaction):
    body = await request.get_json()

    try:
        add_request = map_add_manual_transaction(body)
    except Exception as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    try:
        await add_manual_transaction_uc.execute(add_request)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    except ManualAccountNotFound:
        return jsonify({"code": "NOT_FOUND", "message": "Account not found"}), 404
    except ValueError as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return "", 204
