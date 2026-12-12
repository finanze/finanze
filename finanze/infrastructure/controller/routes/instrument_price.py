from datetime import date

from domain.global_position import EquityType, ProductType
from domain.instrument_price import InstrumentPriceRequest, InstrumentPriceSuggestion
from domain.use_cases.get_instrument_price import GetInstrumentPrice
from quart import jsonify, request

_PRODUCT_TYPES = {ProductType.STOCK_ETF.value, ProductType.FUND.value}


def _number(value) -> float:
    return round(float(value), 6)


def map_price_suggestion(suggestion: InstrumentPriceSuggestion) -> dict:
    return {
        "date": suggestion.day.isoformat(),
        "quote_date": suggestion.quote_date.isoformat(),
        "price": _number(suggestion.price),
        "currency": suggestion.currency,
        "quote_price": _number(suggestion.quote_price),
        "quote_currency": suggestion.quote_currency,
        "source": suggestion.source,
    }


async def instrument_price(get_instrument_price_uc: GetInstrumentPrice):
    """The close of a stock, ETF or fund on a day, as a price to suggest.
    ``suggestion`` is null when no trustworthy price is known."""
    args = request.args
    product_type = args.get("product_type") or ""
    if product_type not in _PRODUCT_TYPES:
        return jsonify({"message": "product_type must be STOCK_ETF or FUND"}), 400
    try:
        day = date.fromisoformat(args.get("date") or "")
    except ValueError:
        return jsonify({"message": "date must be an ISO date"}), 400
    currency = (args.get("currency") or "").strip()
    if not currency:
        return jsonify({"message": "currency must be provided"}), 400
    equity_type = args.get("equity_type") or None
    try:
        equity = EquityType(equity_type) if equity_type else None
    except ValueError:
        return jsonify({"message": f"Invalid equity type: {equity_type}"}), 400

    suggestion = await get_instrument_price_uc.execute(
        InstrumentPriceRequest(
            product_type=ProductType(product_type),
            day=day,
            currency=currency,
            isin=args.get("isin") or None,
            ticker=args.get("ticker") or None,
            name=args.get("name") or None,
            equity_type=equity,
        )
    )
    return jsonify(
        {"suggestion": map_price_suggestion(suggestion) if suggestion else None}
    ), 200
