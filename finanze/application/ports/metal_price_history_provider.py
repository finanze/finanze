import abc
from typing import Optional

from domain.commodity import CommodityType
from domain.exchange_rate import HistoricMetalRates, MetalPriceDataset


class MetalPriceHistoryProvider(metaclass=abc.ABCMeta):
    """The daily price history of a metal per troy ounce, the one source of a
    metal price on a past day."""

    @abc.abstractmethod
    async def get_price_history(
        self, commodity: CommodityType
    ) -> Optional[HistoricMetalRates]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_price_dataset(
        self, commodity: CommodityType
    ) -> Optional[MetalPriceDataset]:
        """The same history with the dataset's own details."""
        raise NotImplementedError
