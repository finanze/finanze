import abc
from uuid import UUID


class DeleteAlternativeValuation(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, valuation_id: UUID):
        raise NotImplementedError
