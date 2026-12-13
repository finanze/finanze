import asyncio
import os
import re
from datetime import date, datetime
from typing import Any, Optional

from dateutil.tz import tzlocal

from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from domain.dezimal import Dezimal
from domain.exchange_rate import (
    FX_HISTORY_BASE,
    HistoricExchangeRates,
    HistoricExchangeRateSeries,
)
from infrastructure.client.dataset.static_dataset_loader import (
    StaticDatasetLoader,
    previous_weekday,
)
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore

DATASET_VERSION = 1
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


def parse_fx_dataset(key: str, raw: Any) -> Optional[HistoricExchangeRateSeries]:
    if not isinstance(raw, dict) or raw.get("v") != DATASET_VERSION:
        return None
    if raw.get("base") != FX_HISTORY_BASE or raw.get("ccy") != key:
        return None
    raw_days = raw.get("dates")
    raw_values = raw.get("values")
    if not isinstance(raw_days, list) or not isinstance(raw_values, list):
        return None
    if not raw_days or len(raw_days) != len(raw_values):
        return None
    days = tuple(date.fromisoformat(value) for value in raw_days)
    if any(prev >= curr for prev, curr in zip(days, days[1:])):
        return None
    values = tuple(Dezimal(str(value)) for value in raw_values)
    if any(value <= 0 for value in values):
        return None
    return HistoricExchangeRateSeries(
        days=days, units_per_eur=values, ended=raw.get("ended") is True
    )


def is_fx_dataset_fresh(series: HistoricExchangeRateSeries) -> bool:
    # a discontinued currency will never publish a newer rate
    if series.ended:
        return True
    last_day = series.last_day
    if last_day is None:
        return False
    # ECB reference rates are published on TARGET working days around 16:00
    # CET, so the previous weekday is the latest one reliably available.
    return last_day >= previous_weekday(datetime.now(tzlocal()).date())


class HistoricExchangeRateClient(HistoricExchangeRateProvider):
    BASE_URL = os.getenv("FX_DATASET_URL") or "https://static.finanze.me/fx/v1"

    def __init__(self, store: Optional[StaticDatasetStore] = None):
        self._loader = StaticDatasetLoader(
            name="fx",
            base_url=self.BASE_URL,
            parse=parse_fx_dataset,
            is_fresh=is_fx_dataset_fresh,
            store=store,
        )

    async def get_historic_rates(
        self, currencies: set[str]
    ) -> Optional[HistoricExchangeRates]:
        wanted = sorted(
            {
                currency.upper()
                for currency in currencies
                if currency and _CURRENCY_PATTERN.match(currency.upper())
            }
            - {FX_HISTORY_BASE}
        )
        if not wanted:
            return HistoricExchangeRates()
        loaded = await asyncio.gather(*(self._loader.load(c) for c in wanted))
        series = {
            currency: result
            for currency, result in zip(wanted, loaded)
            if result is not None
        }
        if not series:
            return None
        return HistoricExchangeRates(series=series)
