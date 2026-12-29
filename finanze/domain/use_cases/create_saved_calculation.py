import abc

from domain.saved_calculation import SavedCalculation


class CreateSavedCalculation(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, calculation: SavedCalculation) -> SavedCalculation:
        raise NotImplementedError
