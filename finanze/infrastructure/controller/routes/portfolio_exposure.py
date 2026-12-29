from uuid import UUID

from domain.global_position import ProductType
from domain.instrument_exposure import ExposureQuery
from domain.use_cases.get_portfolio_exposure import GetPortfolioExposure
from quart import jsonify, request


async def portfolio_exposure(get_portfolio_exposure_uc: GetPortfolioExposure):
    base_currency = (request.args.get("base_currency") or "").strip().upper()
    if not base_currency:
        return _invalid("base_currency is required.")
    try:
        query = ExposureQuery(
            currency=base_currency,
            products=[
                ProductType(product) for product in request.args.getlist("product_type")
            ]
            or None,
            entities=[UUID(entity) for entity in request.args.getlist("entity")]
            or None,
        )
    except ValueError as e:
        return _invalid(str(e))

    return jsonify(await get_portfolio_exposure_uc.execute(query)), 200


def _invalid(message: str):
    return jsonify({"code": "INVALID_REQUEST", "message": message}), 400
