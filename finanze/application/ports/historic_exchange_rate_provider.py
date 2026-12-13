import abc
from typing import Optional

from domain.exchange_rate import HistoricExchangeRates


class HistoricExchangeRateProvider(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_historic_rates(
        self, currencies: set[str]
    ) -> Optional[HistoricExchangeRates]:
        """Daily reference rates (units per EUR) for the requested currencies.
        Currencies without data are left out; None when none could be loaded."""
        raise NotImplementedError
