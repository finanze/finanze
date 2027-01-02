import abc

from domain.instrument_exposure_suggestion import (
    ExposureSuggestion,
    ExposureSuggestionRequest,
)


class SuggestInstrumentExposure(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def execute(self, request: ExposureSuggestionRequest) -> ExposureSuggestion:
        raise NotImplementedError
