import abc

from domain.global_position import ManualTransactionChanges
from domain.manual_holdings import CompleteManualHistoryRequest


class CompleteManualHistory(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: CompleteManualHistoryRequest
    ) -> ManualTransactionChanges:
        raise NotImplementedError
