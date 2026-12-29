import abc
from typing import Optional
from uuid import UUID

from domain.saved_calculation import SavedCalculation


class SavedCalculationPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_all(self) -> list[SavedCalculation]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, calculation_id: UUID) -> Optional[SavedCalculation]:
        raise NotImplementedError

    @abc.abstractmethod
    async def save(self, calculation: SavedCalculation) -> SavedCalculation:
        raise NotImplementedError

    @abc.abstractmethod
    async def update(self, calculation: SavedCalculation) -> SavedCalculation:
        raise NotImplementedError

    @abc.abstractmethod
    async def delete(self, calculation_id: UUID):
        raise NotImplementedError
