from datetime import date

from domain.constants import CAPITAL_GAINS_BASE_TAX
from domain.dezimal import Dezimal
from domain.forecast import ForecastRequest
from domain.use_cases.forecast import Forecast
from quart import jsonify, request


async def forecast(forecast_uc: Forecast):
    body = await request.get_json() or {}

    try:
        target_date_raw = body["target_date"]
        target_date = (
            date.fromisoformat(target_date_raw)
            if isinstance(target_date_raw, str)
            else target_date_raw
        )
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    avg_increase_val = body.get("avg_annual_market_increase")
    avg_increase: Dezimal | None = None
    avg_crypto_increase_val = body.get("avg_annual_crypto_increase")
    avg_crypto_increase = Dezimal(0)
    avg_commodity_increase_val = body.get("avg_annual_commodity_increase")
    avg_commodity_increase = Dezimal(0)
    include_re_taxes = body.get("include_real_estate_taxes", True)
    withholding_rate_val = body.get("interest_withholding_rate")
    withholding_rate = CAPITAL_GAINS_BASE_TAX
    try:
        avg_increase = (
            Dezimal(avg_increase_val) if avg_increase_val is not None else None
        )
        avg_crypto_increase = (
            Dezimal(avg_crypto_increase_val)
            if avg_crypto_increase_val is not None
            else Dezimal(0)
        )
        avg_commodity_increase = (
            Dezimal(avg_commodity_increase_val)
            if avg_commodity_increase_val is not None
            else Dezimal(0)
        )
        if withholding_rate_val is not None:
            withholding_rate = Dezimal(withholding_rate_val)
    except Exception as e:
        return jsonify(
            {
                "code": "INVALID_REQUEST",
                "message": f"Some number formats are wrong: {e}",
            }
        ), 400

    try:
        result = await forecast_uc.execute(
            ForecastRequest(
                target_date=target_date,
                avg_annual_market_increase=avg_increase,
                avg_annual_crypto_increase=avg_crypto_increase,
                avg_annual_commodity_increase=avg_commodity_increase,
                include_real_estate_taxes=bool(include_re_taxes),
                interest_withholding_rate=withholding_rate,
            )
        )
    except ValueError as e:
        return jsonify({"code": "INVALID_REQUEST", "message": str(e)}), 400

    return jsonify(result), 200
