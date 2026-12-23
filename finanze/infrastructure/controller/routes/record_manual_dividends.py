from quart import jsonify, request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.manual_holdings import InvalidManualTrade
from domain.use_cases.record_manual_dividends import RecordManualDividends
from infrastructure.controller.mappers.manual_dividend_mapper import (
    map_record_dividends_request,
    map_record_dividends_result,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
    invalid_manual_trade_response,
)


async def record_manual_dividends(record_dividends_uc: RecordManualDividends):
    body = await request.get_json()
    if not isinstance(body, dict):
        return invalid_holding_request_response(ValueError("Expected a JSON object"))
    try:
        record_request = map_record_dividends_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        result = await record_dividends_uc.execute(record_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    except InvalidManualTrade as e:
        return invalid_manual_trade_response(e)
    return jsonify(map_record_dividends_result(result)), 200
