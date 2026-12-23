import abc

from domain.dividends import ManualDividends
from domain.manual_holdings import ManualHoldingRequest


class FindManualDividends(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ManualHoldingRequest) -> ManualDividends:
        raise NotImplementedError
