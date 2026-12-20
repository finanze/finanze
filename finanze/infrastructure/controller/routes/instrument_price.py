from datetime import date

from domain.external_integration import ExternalIntegrationId
from domain.global_position import EquityType, ProductType
from domain.instrument_price import InstrumentPriceRequest, InstrumentPriceSuggestion
from domain.manual_holdings import HOLDING_PRODUCT_TYPES
from domain.use_cases.get_instrument_price import GetInstrumentPrice
from quart import jsonify, request

_PRODUCT_TYPES = {product_type.value for product_type in HOLDING_PRODUCT_TYPES}


def _number(value) -> float:
    number = float(value)
    # a coin can be worth far less than a cent
    return round(number, 6) if abs(number) >= 1 else float(f"{number:.8g}")


def map_price_suggestion(suggestion: InstrumentPriceSuggestion) -> dict:
    return {
        "date": suggestion.day.isoformat(),
        "quote_date": suggestion.quote_date.isoformat(),
        "price": _number(suggestion.price),
        "currency": suggestion.currency,
        "quote_price": _number(suggestion.quote_price),
        "quote_currency": suggestion.quote_currency,
        "source": suggestion.source,
        "approximate": suggestion.approximate,
    }


async def instrument_price(get_instrument_price_uc: GetInstrumentPrice):
    """The close of a stock, ETF, fund or coin on a day, as a price to suggest.
    Coins are told by ``provider`` and the id it knows them by, ``provider_id``.
    ``suggestion`` is null when no trustworthy price is known."""
    args = request.args
    product_type = args.get("product_type") or ""
    if product_type not in _PRODUCT_TYPES:
        return jsonify(
            {"message": "product_type must be STOCK_ETF, FUND or CRYPTO"}
        ), 400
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
    external_ids = {}
    provider_id = (args.get("provider_id") or "").strip()
    if provider_id:
        try:
            provider = ExternalIntegrationId(args.get("provider") or "")
        except ValueError:
            return jsonify({"message": "Invalid provider"}), 400
        external_ids[provider.value] = provider_id

    suggestion = await get_instrument_price_uc.execute(
        InstrumentPriceRequest(
            product_type=ProductType(product_type),
            day=day,
            currency=currency,
            isin=args.get("isin") or None,
            ticker=args.get("ticker") or None,
            name=args.get("name") or None,
            equity_type=equity,
            external_ids=external_ids,
        )
    )
    return jsonify(
        {"suggestion": map_price_suggestion(suggestion) if suggestion else None}
    ), 200
