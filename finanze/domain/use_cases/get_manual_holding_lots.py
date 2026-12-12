import abc

from domain.manual_holdings import ManualHoldingLots, ManualHoldingRequest


class GetManualHoldingLots(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ManualHoldingRequest) -> ManualHoldingLots:
        raise NotImplementedError
