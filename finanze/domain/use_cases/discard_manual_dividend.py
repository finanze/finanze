import abc

from domain.dividends import DiscardManualDividendRequest


class DiscardManualDividend(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: DiscardManualDividendRequest) -> None:
        raise NotImplementedError
