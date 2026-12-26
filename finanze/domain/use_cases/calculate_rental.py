import abc

from domain.rental_calculator import RentalAnalysis, RentalParams


class CalculateRental(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, params: RentalParams) -> RentalAnalysis:
        raise NotImplementedError
