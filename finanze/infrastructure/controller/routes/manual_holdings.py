from quart import jsonify, request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.manual_holdings import InvalidManualTrade
from domain.use_cases.complete_manual_history import CompleteManualHistory
from domain.use_cases.get_manual_holding_lots import GetManualHoldingLots
from domain.use_cases.get_manual_holding_transactions import (
    GetManualHoldingTransactions,
)
from domain.use_cases.trade_manual_position import TradeManualPosition
from infrastructure.controller.mappers.manual_holding_mapper import (
    holding_product_type,
    map_history_request,
    map_holding_request,
    map_holding_transactions,
    map_lots,
    map_trade_request,
    map_trade_result,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)
from infrastructure.controller.routes.manual_holding_errors import (
    invalid_manual_trade_response,
)


def _invalid(error: Exception):
    return jsonify({"code": "INVALID_REQUEST", "message": str(error)}), 400


def _not_found(error: Exception):
    return jsonify({"code": "NOT_FOUND", "message": str(error)}), 404


async def trade_manual_position(trade_uc: TradeManualPosition):
    body = await request.get_json()
    if not isinstance(body, dict):
        return _invalid(ValueError("Expected a JSON object"))
    try:
        trade_request = map_trade_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return _invalid(e)
    try:
        result = await trade_uc.execute(trade_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return _not_found(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify(map_trade_result(result)), 200


async def get_manual_holding_lots(lots_uc: GetManualHoldingLots, entry_id: str):
    try:
        lots_request = map_holding_request(entry_id, request.args)
    except (KeyError, ValueError, TypeError) as e:
        return _invalid(e)
    try:
        lots = await lots_uc.execute(lots_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return _not_found(e)
    return jsonify(map_lots(lots)), 200


async def complete_manual_history(history_uc: CompleteManualHistory):
    body = await request.get_json()
    if not isinstance(body, dict):
        return _invalid(ValueError("Expected a JSON object"))
    try:
        history_request = map_history_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return _invalid(e)
    try:
        changes = await history_uc.execute(history_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return _not_found(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify({"transactions": map_manual_transaction_changes(changes)}), 200


async def get_manual_holding_transactions(
    transactions_uc: GetManualHoldingTransactions,
):
    try:
        product_type = holding_product_type(request.args["product_type"])
    except (KeyError, ValueError) as e:
        return _invalid(e)
    summaries = await transactions_uc.execute(product_type)
    return jsonify({"holdings": map_holding_transactions(summaries)}), 200
