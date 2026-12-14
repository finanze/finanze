from datetime import datetime

from dateutil.tz import tzlocal
from domain.commodity import (
    CommodityRegister,
    UpdateCommodityPosition,
    latest_purchase_date,
)
from domain.use_cases.save_commodities import SaveCommodities
from quart import jsonify, request


async def save_commodities(save_commodities_uc: SaveCommodities):
    body = await request.get_json()

    registers = []
    try:
        for reg in body.get("registers", []):
            registers.append(CommodityRegister(**reg))
    except Exception as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    latest = latest_purchase_date(datetime.now(tzlocal()).date())
    if any(r.purchase_date and r.purchase_date > latest for r in registers):
        return jsonify(
            {"code": "INVALID_REQUEST", "message": "purchase_date is in the future"}
        ), 400

    commodities_request = UpdateCommodityPosition(registers=registers)

    await save_commodities_uc.execute(commodities_request)
    return "", 204
