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
    map_history_result,
    map_holding_request,
    map_holding_transactions,
    map_lots,
    map_trade_request,
    map_trade_result,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
    invalid_manual_trade_response,
)


async def trade_manual_position(trade_uc: TradeManualPosition):
    body = await request.get_json()
    if not isinstance(body, dict):
        return invalid_holding_request_response(ValueError("Expected a JSON object"))
    try:
        trade_request = map_trade_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        result = await trade_uc.execute(trade_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify(map_trade_result(result)), 200


async def get_manual_holding_lots(lots_uc: GetManualHoldingLots, entry_id: str):
    try:
        lots_request = map_holding_request(entry_id, request.args)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        lots = await lots_uc.execute(lots_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    return jsonify(map_lots(lots)), 200


async def complete_manual_history(history_uc: CompleteManualHistory):
    body = await request.get_json()
    if not isinstance(body, dict):
        return invalid_holding_request_response(ValueError("Expected a JSON object"))
    try:
        history_request = map_history_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        result = await history_uc.execute(history_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify(map_history_result(result)), 200


async def get_manual_holding_transactions(
    transactions_uc: GetManualHoldingTransactions,
):
    try:
        product_type = holding_product_type(request.args["product_type"])
    except (KeyError, ValueError) as e:
        return invalid_holding_request_response(e)
    summaries = await transactions_uc.execute(product_type)
    return jsonify({"holdings": map_holding_transactions(summaries)}), 200
