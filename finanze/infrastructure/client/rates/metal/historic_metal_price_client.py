import os
from datetime import date, datetime
from typing import Any, Optional

from dateutil.tz import tzlocal

from application.ports.historic_metal_price_provider import HistoricMetalPriceProvider
from domain.commodity import COMMODITY_SYMBOLS, CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import HistoricMetalRates
from infrastructure.client.dataset.static_dataset_loader import (
    StaticDatasetLoader,
    previous_weekday,
)
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore

DATASET_VERSION = 1
DATASET_UNIT = "TROY_OUNCE"


def parse_metal_dataset(key: str, raw: Any) -> Optional[HistoricMetalRates]:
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
    currencies = sorted(str(currency).upper() for currency in raw_values)
    columns = [raw_values[currency] for currency in sorted(raw_values)]
    if not currencies or any(
        not isinstance(column, list) or len(column) != len(raw_days)
        for column in columns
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
    return HistoricMetalRates(
        unit=WeightUnit.TROY_OUNCE,
        days=tuple(days),
        prices={currency: tuple(values) for currency, values in prices.items()},
    )


def is_metal_dataset_fresh(rates: HistoricMetalRates) -> bool:
    if not rates.days:
        return False
    # futures settle on US trading days, published the next morning (UTC)
    return rates.days[-1] >= previous_weekday(datetime.now(tzlocal()).date())


class HistoricMetalPriceClient(HistoricMetalPriceProvider):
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

    async def get_partial_historic_rates(
        self, commodity: CommodityType, **kwargs
    ) -> Optional[HistoricMetalRates]:
        if commodity not in self.SUPPORTED_COMMODITIES:
            raise ValueError(f"Unsupported commodity type: {commodity}")
        return await self._loader.load(COMMODITY_SYMBOLS[commodity])
