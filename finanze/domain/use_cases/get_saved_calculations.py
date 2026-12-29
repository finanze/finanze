import abc

from domain.saved_calculation import SavedCalculation


class GetSavedCalculations(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self) -> list[SavedCalculation]:
        raise NotImplementedError
