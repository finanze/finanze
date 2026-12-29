import abc
from uuid import UUID


class DeleteSavedCalculation(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, calculation_id: UUID):
        raise NotImplementedError
