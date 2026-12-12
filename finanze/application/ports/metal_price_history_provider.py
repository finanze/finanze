import abc
from typing import Optional

from domain.commodity import CommodityType
from domain.exchange_rate import HistoricMetalRates


class MetalPriceHistoryProvider(metaclass=abc.ABCMeta):
    """The long daily metal price history, used to carry dated pieces back to
    their purchase and to price a past day. Existing snapshots keep being
    revalued from ``HistoricMetalPriceProvider``."""

    @abc.abstractmethod
    async def get_price_history(
        self, commodity: CommodityType
    ) -> Optional[HistoricMetalRates]:
        raise NotImplementedError
