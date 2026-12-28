import abc
from datetime import date

from domain.exchange_rate import ExchangeRates
from domain.rental_calculator import RentalAnalysis, RentalParams, RentalPeriod


class RentalCalculatorPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def analyze(self, params: RentalParams, rates: ExchangeRates) -> RentalAnalysis:
        raise NotImplementedError

    @abc.abstractmethod
    def project(
        self, params: RentalParams, rates: ExchangeRates, until: date
    ) -> list[RentalPeriod]:
        """Year by year from tomorrow, with the payments that fall in each one."""
        raise NotImplementedError
