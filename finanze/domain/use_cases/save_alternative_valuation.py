import abc

from domain.global_position import (
    AlternativeValuation,
    SaveAlternativeValuationRequest,
)


class SaveAlternativeValuation(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: SaveAlternativeValuationRequest
    ) -> AlternativeValuation:
        raise NotImplementedError
