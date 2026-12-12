from datetime import date

from domain.benchmark import BENCHMARK_CURRENCIES, BenchmarkHistoryQuery, BenchmarkId
from domain.use_cases.get_benchmark_history import GetBenchmarkHistory
from quart import jsonify, request


def _invalid(message: str):
    return jsonify({"code": "INVALID_REQUEST", "message": message}), 400


async def benchmark_history(
    get_benchmark_history_uc: GetBenchmarkHistory, benchmark_id: str
):
    try:
        benchmark = BenchmarkId(benchmark_id.upper())
    except ValueError:
        return _invalid(f"Unknown benchmark: {benchmark_id}")

    currency = (request.args.get("currency") or "").upper()
    if not currency:
        return _invalid("currency is required.")
    if currency not in BENCHMARK_CURRENCIES:
        return _invalid(f"Unsupported currency: {currency}")

    from_date_param = request.args.get("from_date")
    to_date_param = request.args.get("to_date")
    try:
        from_date = date.fromisoformat(from_date_param) if from_date_param else None
        to_date = date.fromisoformat(to_date_param) if to_date_param else None
    except ValueError:
        return _invalid("Invalid date format. Use YYYY-MM-DD.")
    if from_date and to_date and from_date > to_date:
        return _invalid("from_date must be before or equal to to_date")

    result = await get_benchmark_history_uc.execute(
        BenchmarkHistoryQuery(
            benchmark=benchmark,
            currency=currency,
            from_date=from_date,
            to_date=to_date,
        )
    )
    proxy = (
        {
            "kind": result.proxy.kind.value,
            "name": result.proxy.name,
            "isin": result.proxy.isin,
            "ticker": result.proxy.ticker,
        }
        if result.proxy is not None
        else None
    )
    return jsonify(
        {
            "id": result.benchmark.value,
            "currency": result.currency,
            "source": result.source,
            "updated_at": result.updated_at.isoformat(),
            "stale": result.stale,
            "last_date": result.last_date.isoformat(),
            "proxy": proxy,
            "points": [
                {"date": point.date.isoformat(), "value": point.value}
                for point in result.points
            ],
        }
    ), 200
