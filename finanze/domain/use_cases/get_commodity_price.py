import abc
from domain.commodity_price import CommodityPriceAnswer, CommodityPriceRequest


class GetCommodityPrice(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: CommodityPriceRequest) -> CommodityPriceAnswer:
        """The spot price of a metal on a past day, when it is known."""
        raise NotImplementedError
