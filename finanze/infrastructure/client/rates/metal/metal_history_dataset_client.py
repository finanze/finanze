import os
from datetime import date, datetime, timezone
from typing import Any, Optional

from dateutil.tz import tzlocal

from application.ports.metal_price_history_provider import MetalPriceHistoryProvider
from domain.commodity import COMMODITY_SYMBOLS, CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import HistoricMetalRates, MetalPriceDataset
from infrastructure.client.dataset.static_dataset_loader import (
    StaticDatasetLoader,
    previous_weekday,
)
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore

DATASET_VERSION = 1
DATASET_UNIT = "TROY_OUNCE"


def _parse_timestamp(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_metal_dataset(key: str, raw: Any) -> Optional[MetalPriceDataset]:
    """Daily prices per troy ounce of one metal. Only the days priced in every
    published currency are kept, so all the series share the same days."""
    if not isinstance(raw, dict) or raw.get("v") != DATASET_VERSION:
        return None
    if raw.get("id") != key or raw.get("unit") != DATASET_UNIT:
        return None
    raw_days = raw.get("dates")
    raw_values = raw.get("values")
    if not isinstance(raw_days, list) or not isinstance(raw_values, dict):
        return None
    named = sorted(
        (str(currency).upper(), column) for currency, column in raw_values.items()
    )
    currencies = [currency for currency, _ in named]
    columns = [column for _, column in named]
    if (
        not currencies
        or len(set(currencies)) != len(currencies)
        or any(
            not isinstance(column, list) or len(column) != len(raw_days)
            for column in columns
        )
    ):
        return None

    days: list[date] = []
    prices: dict[str, list[Dezimal]] = {currency: [] for currency in currencies}
    for index, raw_day in enumerate(raw_days):
        row = [column[index] for column in columns]
        if any(value is None for value in row):
            continue
        day = date.fromisoformat(raw_day)
        if days and day <= days[-1]:
            return None
        values = [Dezimal(str(value)) for value in row]
        if any(value <= 0 for value in values):
            return None
        days.append(day)
        for currency, value in zip(currencies, values):
            prices[currency].append(value)
    if not days:
        return None
    proxy = raw.get("proxy") if isinstance(raw.get("proxy"), dict) else {}
    sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
    return MetalPriceDataset(
        rates=HistoricMetalRates(
            unit=WeightUnit.TROY_OUNCE,
            days=tuple(days),
            prices={currency: tuple(values) for currency, values in prices.items()},
        ),
        updated_at=_parse_timestamp(raw.get("updated_at")),
        proxy_ticker=str(proxy["ticker"]) if proxy.get("ticker") else None,
        proxy_name=str(proxy["name"]) if proxy.get("name") else None,
        sources={str(k).upper(): str(v) for k, v in sources.items() if v},
    )


def is_metal_dataset_fresh(dataset: MetalPriceDataset) -> bool:
    rates = dataset.rates
    if not rates.days:
        return False
    # futures settle on US trading days, published the next morning (UTC)
    return rates.days[-1] >= previous_weekday(datetime.now(tzlocal()).date())


class MetalHistoryDatasetClient(MetalPriceHistoryProvider):
    BASE_URL = os.getenv("METAL_DATASET_URL") or "https://static.finanze.me/metals/v1"

    SUPPORTED_COMMODITIES = set(COMMODITY_SYMBOLS)

    def __init__(self, store: Optional[StaticDatasetStore] = None):
        self._loader = StaticDatasetLoader(
            name="metal",
            base_url=self.BASE_URL,
            parse=parse_metal_dataset,
            is_fresh=is_metal_dataset_fresh,
            store=store,
        )

    async def get_price_dataset(
        self, commodity: CommodityType
    ) -> Optional[MetalPriceDataset]:
        if commodity not in self.SUPPORTED_COMMODITIES:
            raise ValueError(f"Unsupported commodity type: {commodity}")
        return await self._loader.load(COMMODITY_SYMBOLS[commodity])

    async def get_price_history(
        self, commodity: CommodityType
    ) -> Optional[HistoricMetalRates]:
        dataset = await self.get_price_dataset(commodity)
        return dataset.rates if dataset is not None else None
