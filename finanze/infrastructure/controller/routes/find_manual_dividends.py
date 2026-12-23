from quart import jsonify, request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.use_cases.find_manual_dividends import FindManualDividends
from infrastructure.controller.mappers.manual_dividend_mapper import (
    map_find_dividends_request,
    map_manual_dividends,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
)


async def find_manual_dividends(find_dividends_uc: FindManualDividends, entry_id: str):
    try:
        holding_request = map_find_dividends_request(entry_id, request.args)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        dividends = await find_dividends_uc.execute(holding_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    return jsonify(map_manual_dividends(dividends)), 200
