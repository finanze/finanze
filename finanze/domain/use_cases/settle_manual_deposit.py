import abc

from domain.global_position import ManualTransactionChanges
from domain.manual_deposit import SettleManualDepositRequest


class SettleManualDeposit(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: SettleManualDepositRequest
    ) -> ManualTransactionChanges:
        raise NotImplementedError
