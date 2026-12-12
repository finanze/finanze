import abc

from domain.manual_holdings import ManualTradeResult, TradeManualPositionRequest


class TradeManualPosition(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: TradeManualPositionRequest) -> ManualTradeResult:
        raise NotImplementedError
