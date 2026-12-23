from quart import request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.use_cases.discard_manual_dividend import DiscardManualDividend
from infrastructure.controller.mappers.manual_dividend_mapper import (
    map_discard_dividend_request,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
)


async def discard_manual_dividend(discard_dividend_uc: DiscardManualDividend):
    body = await request.get_json()
    if not isinstance(body, dict):
        return invalid_holding_request_response(ValueError("Expected a JSON object"))
    try:
        discard_request = map_discard_dividend_request(body)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        await discard_dividend_uc.execute(discard_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    return "", 204
