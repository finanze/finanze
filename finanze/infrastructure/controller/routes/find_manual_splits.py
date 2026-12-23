from quart import jsonify, request

from domain.exception.exceptions import EntityNotFound, ManualInvestmentNotFound
from domain.use_cases.find_manual_splits import FindManualSplits
from infrastructure.controller.mappers.manual_split_mapper import (
    map_find_splits_request,
    map_manual_splits,
)
from infrastructure.controller.routes.manual_holding_errors import (
    holding_not_found_response,
    invalid_holding_request_response,
)


async def find_manual_splits(find_splits_uc: FindManualSplits, entry_id: str):
    try:
        holding_request = map_find_splits_request(entry_id, request.args)
    except (KeyError, ValueError, TypeError) as e:
        return invalid_holding_request_response(e)
    try:
        splits = await find_splits_uc.execute(holding_request)
    except (EntityNotFound, ManualInvestmentNotFound) as e:
        return holding_not_found_response(e)
    return jsonify(map_manual_splits(splits)), 200
