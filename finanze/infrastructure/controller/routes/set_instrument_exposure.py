from domain.use_cases.set_instrument_exposure import SetInstrumentExposure
from infrastructure.controller.mappers.instrument_exposure_mapper import (
    map_manual_exposure,
)
from quart import jsonify, request


async def set_instrument_exposure(set_instrument_exposure_uc: SetInstrumentExposure):
    try:
        exposure = map_manual_exposure(await request.get_json())
    except (ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    await set_instrument_exposure_uc.execute(exposure)
    return "", 204
