from datetime import date

from domain.commodity import CommodityType
from domain.commodity_price import CommodityPriceRequest, CommodityPriceSuggestion
from domain.use_cases.get_commodity_price import GetCommodityPrice
from quart import jsonify, request


def map_commodity_price(suggestion: CommodityPriceSuggestion) -> dict:
    return {
        "date": suggestion.day.isoformat(),
        "quote_date": suggestion.quote_date.isoformat(),
        "price": round(float(suggestion.price), 6),
        "currency": suggestion.currency,
        "unit": suggestion.unit.value,
    }


async def commodity_price(get_commodity_price_uc: GetCommodityPrice):
    """The price of a metal per troy ounce on a past day. ``suggestion`` is
    null when it is not known."""
    args = request.args
    try:
        commodity = CommodityType(args.get("type") or "")
    except ValueError:
        return jsonify({"message": "type must be a commodity type"}), 400
    try:
        day = date.fromisoformat(args.get("date") or "")
    except ValueError:
        return jsonify({"message": "date must be an ISO date"}), 400
    currency = (args.get("currency") or "").strip()
    if not currency:
        return jsonify({"message": "currency must be provided"}), 400

    suggestion = await get_commodity_price_uc.execute(
        CommodityPriceRequest(commodity=commodity, day=day, currency=currency)
    )
    return jsonify(
        {"suggestion": map_commodity_price(suggestion) if suggestion else None}
    ), 200
