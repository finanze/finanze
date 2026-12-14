import abc

from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    CompleteManualHistoryResult,
)


class CompleteManualHistory(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: CompleteManualHistoryRequest
    ) -> CompleteManualHistoryResult:
        raise NotImplementedError
