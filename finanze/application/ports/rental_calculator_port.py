import abc

from domain.exchange_rate import ExchangeRates
from domain.rental_calculator import RentalAnalysis, RentalParams


class RentalCalculatorPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def analyze(self, params: RentalParams, rates: ExchangeRates) -> RentalAnalysis:
        raise NotImplementedError
