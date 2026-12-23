import abc

from domain.dividends import (
    RecordManualDividendsRequest,
    RecordManualDividendsResult,
)


class RecordManualDividends(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: RecordManualDividendsRequest
    ) -> RecordManualDividendsResult:
        raise NotImplementedError
