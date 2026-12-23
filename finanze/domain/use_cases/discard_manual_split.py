import abc

from domain.splits import DiscardManualSplitRequest


class DiscardManualSplit(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: DiscardManualSplitRequest) -> None:
        raise NotImplementedError
