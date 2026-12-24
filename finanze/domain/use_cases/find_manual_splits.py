import abc

from domain.manual_holdings import ManualHoldingRequest
from domain.splits import ManualSplits


class FindManualSplits(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ManualHoldingRequest) -> ManualSplits:
        raise NotImplementedError
