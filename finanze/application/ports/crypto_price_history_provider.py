import abc
from datetime import date
from typing import Optional

from domain.crypto_price_history import CryptoDailyClose


class CryptoPriceHistoryProvider(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_close(
        self, external_ids: dict[str, str], day: date
    ) -> Optional[CryptoDailyClose]:
        """The close of a day of the coin that ``external_ids`` tell, by the
        provider that gave each id. None when no provider knows it or when they
        do not agree. Raises InstrumentProviderUnavailable when they failed, so
        that nothing is learnt from it."""
        raise NotImplementedError
