import abc

from domain.manual_deposit import ManualDepositTransactionsRequest
from domain.transactions import DepositTx


class GetManualDepositTransactions(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: ManualDepositTransactionsRequest
    ) -> list[DepositTx]:
        raise NotImplementedError
