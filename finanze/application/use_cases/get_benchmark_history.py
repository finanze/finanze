from datetime import datetime

from dateutil.tz import tzlocal

from application.ports.benchmark_data_provider import BenchmarkDataProvider
from domain.benchmark import (
    BENCHMARK_CURRENCIES,
    BENCHMARK_STALE_DAYS,
    BenchmarkHistory,
    BenchmarkHistoryQuery,
)
from domain.exception.exceptions import BenchmarkHistoryUnavailable
from domain.use_cases.get_benchmark_history import GetBenchmarkHistory


class GetBenchmarkHistoryImpl(GetBenchmarkHistory):
    def __init__(self, benchmark_data_provider: BenchmarkDataProvider):
        self._provider = benchmark_data_provider

    async def execute(self, query: BenchmarkHistoryQuery) -> BenchmarkHistory:
        currency = query.currency.upper()
        if currency not in BENCHMARK_CURRENCIES:
            raise ValueError(f"Unsupported benchmark currency: {query.currency}")
        if query.from_date and query.to_date and query.from_date > query.to_date:
            raise ValueError("from_date must be before or equal to to_date")

        dataset = await self._provider.get_dataset(query.benchmark)
        series = dataset.series.get(currency) if dataset is not None else None
        if dataset is None or series is None or not series.days:
            raise BenchmarkHistoryUnavailable(
                f"No {query.benchmark.value} data available in {currency}"
            )

        today = datetime.now(tzlocal()).date()
        stale = (today - series.last_day).days > BENCHMARK_STALE_DAYS

        return BenchmarkHistory(
            benchmark=query.benchmark,
            currency=currency,
            updated_at=dataset.updated_at,
            stale=stale,
            last_date=series.last_day,
            proxy=dataset.proxy,
            source=series.source,
            points=series.window(query.from_date, query.to_date),
        )
