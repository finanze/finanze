from domain.use_cases.update_instrument_profiles import UpdateInstrumentProfiles
from quart import jsonify, request


async def update_instrument_profiles(
    update_instrument_profiles_uc: UpdateInstrumentProfiles,
):
    force = request.args.get("force", "").lower() == "true"
    key = request.args.get("key")
    return jsonify(await update_instrument_profiles_uc.execute(force, key)), 200
