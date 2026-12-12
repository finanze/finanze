import abc
from typing import Optional

from domain.instrument_price import InstrumentPriceRequest, InstrumentPriceSuggestion


class GetInstrumentPrice(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(
        self, request: InstrumentPriceRequest
    ) -> Optional[InstrumentPriceSuggestion]:
        """The price to suggest for a purchase or sale on a day, or None when
        no trustworthy one is known."""
        raise NotImplementedError
