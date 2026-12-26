import abc

from domain.dividends import FindManualDividendsRequest, ManualDividends


class FindManualDividends(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: FindManualDividendsRequest) -> ManualDividends:
        raise NotImplementedError
