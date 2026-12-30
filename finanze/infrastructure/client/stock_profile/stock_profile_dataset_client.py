import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from domain.instrument_exposure import ExposureSource, InstrumentComposition
from infrastructure.client.dataset.static_dataset_loader import StaticDatasetLoader
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore
from infrastructure.client.instrument.compositions import company_composition

DATASET_VERSION = 1
# it is published once a week
MAX_AGE = timedelta(days=8)


@dataclass(frozen=True)
class StockProfileDataset:
    updated_at: datetime
    # country of the headquarters and sector by ISIN
    stocks: dict[str, tuple[Optional[str], Optional[str]]]


def parse_stock_profile_dataset(_key: str, raw: Any) -> Optional[StockProfileDataset]:
    if not isinstance(raw, dict) or raw.get("v") != DATASET_VERSION:
        return None
    stocks = raw.get("stocks")
    if not isinstance(stocks, dict) or not stocks:
        return None
    updated_at = datetime.fromisoformat(raw["updated_at"])
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    return StockProfileDataset(
        updated_at,
        {isin: (country, sector) for isin, (country, sector) in stocks.items()},
    )


def is_stock_profile_dataset_fresh(dataset: StockProfileDataset) -> bool:
    return datetime.now(timezone.utc) - dataset.updated_at <= MAX_AGE


class StockProfilesUnavailable(Exception):
    pass


class StockProfileDatasetClient:
    BASE_URL = (
        os.getenv("STOCK_PROFILE_DATASET_URL")
        or "https://static.finanze.me/stock-profiles/v1"
    )

    def __init__(self, store: Optional[StaticDatasetStore] = None):
        self._loader = StaticDatasetLoader(
            name="stock profile",
            base_url=self.BASE_URL,
            parse=parse_stock_profile_dataset,
            is_fresh=is_stock_profile_dataset_fresh,
            store=store,
        )

    async def get_composition(self, isin: str) -> Optional[InstrumentComposition]:
        """None when the stock is not in it."""
        # there is a file for each country, by the first letters of the ISIN
        dataset = await self._loader.load(isin[:2])
        if dataset is None:
            raise StockProfilesUnavailable(isin[:2])
        profile = dataset.stocks.get(isin)
        if profile is None:
            return None
        return company_composition(ExposureSource.FINANCE_DATABASE, *profile)
