import abc
from typing import Optional

from domain.commodity_price import CommodityPriceRequest, CommodityPriceSuggestion


class GetCommodityPrice(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: CommodityPriceRequest
    ) -> Optional[CommodityPriceSuggestion]:
        """The spot price of a metal on a past day, or None when it is not
        known."""
        raise NotImplementedError
