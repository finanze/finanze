from domain.use_cases.suggest_instrument_exposure import SuggestInstrumentExposure
from infrastructure.controller.mappers.instrument_exposure_mapper import (
    map_exposure_suggestion_request,
)
from quart import jsonify, request


async def suggest_instrument_exposure(
    suggest_instrument_exposure_uc: SuggestInstrumentExposure,
):
    try:
        suggestion = map_exposure_suggestion_request(
            await request.form, (await request.files).get("file")
        )
    except (ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return jsonify(await suggest_instrument_exposure_uc.execute(suggestion)), 200
