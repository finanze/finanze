from typing import Optional

from application.ports.benchmark_data_provider import BenchmarkDataProvider
from application.ports.metal_price_history_provider import MetalPriceHistoryProvider
from domain.benchmark import (
    BenchmarkDataset,
    BenchmarkId,
    BenchmarkProxy,
    BenchmarkProxyKind,
    BenchmarkSeries,
)
from domain.commodity import CommodityType

# benchmarks read from the metal price datasets instead of the benchmark ones
_METAL_BENCHMARKS = {BenchmarkId.GOLD: CommodityType.GOLD}


class BenchmarkDataAdapter(BenchmarkDataProvider):
    """Serves gold from the metal price history the rest of the app values
    metals with, so its file is fetched and cached once, and every other
    benchmark from the benchmark datasets."""

    def __init__(
        self,
        benchmark_provider: BenchmarkDataProvider,
        metal_price_history_provider: MetalPriceHistoryProvider,
    ):
        self._benchmarks = benchmark_provider
        self._metals = metal_price_history_provider

    async def get_dataset(self, benchmark: BenchmarkId) -> Optional[BenchmarkDataset]:
        commodity = _METAL_BENCHMARKS.get(benchmark)
        if commodity is None:
            return await self._benchmarks.get_dataset(benchmark)

        dataset = await self._metals.get_price_dataset(commodity)
        if dataset is None or dataset.updated_at is None or not dataset.rates.days:
            return None
        rates = dataset.rates
        proxy = (
            BenchmarkProxy(
                name=dataset.proxy_name,
                ticker=dataset.proxy_ticker,
                kind=BenchmarkProxyKind.FUTURES,
            )
            if dataset.proxy_name
            else None
        )
        return BenchmarkDataset(
            benchmark=benchmark,
            updated_at=dataset.updated_at,
            proxy=proxy,
            series={
                currency: BenchmarkSeries(
                    days=rates.days,
                    values=values,
                    source=dataset.sources.get(currency),
                )
                for currency, values in rates.prices.items()
            },
        )
