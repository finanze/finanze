import abc

from domain.global_position import ProductType
from domain.manual_holdings import ManualHoldingTransactionsSummary


class GetManualHoldingTransactions(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, product_type: ProductType
    ) -> list[ManualHoldingTransactionsSummary]:
        raise NotImplementedError
