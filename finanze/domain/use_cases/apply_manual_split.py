import abc

from domain.splits import ApplyManualSplitRequest, ApplyManualSplitResult


class ApplyManualSplit(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ApplyManualSplitRequest) -> ApplyManualSplitResult:
        raise NotImplementedError
