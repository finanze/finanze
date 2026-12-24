from quart import jsonify, request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.manual_holdings import InvalidManualTrade
from domain.use_cases.apply_manual_split import ApplyManualSplit
from infrastructure.controller.mappers.manual_split_mapper import (
    map_apply_split_request,
    map_apply_split_result,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
    invalid_manual_trade_response,
)


async def apply_manual_split(apply_split_uc: ApplyManualSplit):
    body = await request.get_json()
    if not isinstance(body, dict):
        return invalid_holding_request_response(ValueError("Expected a JSON object"))
    try:
        apply_request = map_apply_split_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        result = await apply_split_uc.execute(apply_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify(map_apply_split_result(result)), 200
