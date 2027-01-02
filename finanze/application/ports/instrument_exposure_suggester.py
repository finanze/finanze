import abc

from domain.instrument_exposure import HeldInstrument
from domain.instrument_exposure_suggestion import (
    AIExposureAnswer,
    ExposureSuggestionRequest,
)


class InstrumentExposureSuggester(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def suggest(
        self, instrument: HeldInstrument, request: ExposureSuggestionRequest
    ) -> AIExposureAnswer:
        """Raises AITaskFailed when no model could answer."""
        raise NotImplementedError
