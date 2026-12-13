import os
from datetime import date, datetime, timezone
from typing import Any, Optional

from dateutil.tz import tzlocal

from application.ports.benchmark_data_provider import BenchmarkDataProvider
from domain.benchmark import (
    BenchmarkDataset,
    BenchmarkId,
    BenchmarkProxy,
    BenchmarkSeries,
)
from domain.dezimal import Dezimal
from infrastructure.client.dataset.static_dataset_loader import (
    StaticDatasetLoader,
    previous_weekday,
)
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore

DATASET_VERSION = 1


def _parse_timestamp(raw: Any) -> datetime:
    parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_benchmark_dataset(key: str, raw: Any) -> Optional[BenchmarkDataset]:
    if not isinstance(raw, dict) or raw.get("v") != DATASET_VERSION:
        return None
    benchmark = BenchmarkId(raw.get("id"))
    if benchmark.value != key:
        return None

    days = tuple(date.fromisoformat(value) for value in raw["dates"])
    if any(prev >= curr for prev, curr in zip(days, days[1:])):
        return None

    raw_proxy = raw.get("proxy")
    proxy = None
    if isinstance(raw_proxy, dict) and raw_proxy.get("isin") and raw_proxy.get("name"):
        proxy = BenchmarkProxy(isin=str(raw_proxy["isin"]), name=str(raw_proxy["name"]))

    sources = raw.get("sources") or {}
    series: dict[str, BenchmarkSeries] = {}
    for currency, values in (raw.get("values") or {}).items():
        if not isinstance(values, list) or len(values) != len(days):
            return None
        series_days: list[date] = []
        series_values: list[Dezimal] = []
        for day, value in zip(days, values):
            if value is None:
                continue
            parsed = Dezimal(str(value))
            if parsed <= 0:
                return None
            series_days.append(day)
            series_values.append(parsed)
        if series_days:
            series[str(currency).upper()] = BenchmarkSeries(
                days=tuple(series_days),
                values=tuple(series_values),
                source=sources.get(currency),
            )

    if not series:
        return None

    return BenchmarkDataset(
        benchmark=benchmark,
        updated_at=_parse_timestamp(raw.get("updated_at")),
        proxy=proxy,
        series=series,
    )


def is_benchmark_dataset_fresh(dataset: BenchmarkDataset) -> bool:
    last_day = dataset.last_day
    if last_day is None:
        return False
    return last_day >= previous_weekday(datetime.now(tzlocal()).date())


class BenchmarkDatasetClient(BenchmarkDataProvider):
    BASE_URL = (
        os.getenv("BENCHMARK_DATASET_URL") or "https://static.finanze.me/benchmarks/v1"
    )

    def __init__(self, store: Optional[StaticDatasetStore] = None):
        self._loader = StaticDatasetLoader(
            name="benchmark",
            base_url=self.BASE_URL,
            parse=parse_benchmark_dataset,
            is_fresh=is_benchmark_dataset_fresh,
            store=store,
        )

    async def get_dataset(self, benchmark: BenchmarkId) -> Optional[BenchmarkDataset]:
        return await self._loader.load(benchmark.value)
