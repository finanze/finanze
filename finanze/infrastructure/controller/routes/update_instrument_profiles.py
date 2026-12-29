from domain.use_cases.update_instrument_profiles import UpdateInstrumentProfiles
from quart import jsonify


async def update_instrument_profiles(
    update_instrument_profiles_uc: UpdateInstrumentProfiles,
):
    return jsonify(await update_instrument_profiles_uc.execute()), 200
