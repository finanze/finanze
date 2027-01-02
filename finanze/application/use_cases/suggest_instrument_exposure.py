from datetime import datetime
from typing import Optional

from dateutil.tz import tzlocal

from application.ports.instrument_exposure_suggester import InstrumentExposureSuggester
from application.ports.position_port import PositionPort
from domain.exception.exceptions import InstrumentNotFound
from domain.global_position import PositionQueryRequest
from domain.instrument_exposure import (
    EXPOSURE_PRODUCTS,
    ExposureDimension,
    ExposureSource,
    HeldInstrument,
    InstrumentExposure,
    ai_origin,
    held_instruments,
)
from domain.instrument_exposure_suggestion import (
    AIExposureAnswer,
    ExposureSuggestion,
    ExposureSuggestionRequest,
)
from domain.use_cases.suggest_instrument_exposure import SuggestInstrumentExposure


class SuggestInstrumentExposureImpl(SuggestInstrumentExposure):
    def __init__(
        self,
        position_port: PositionPort,
        instrument_exposure_suggester: InstrumentExposureSuggester,
    ):
        self._position_port = position_port
        self._instrument_exposure_suggester = instrument_exposure_suggester

    async def execute(self, request: ExposureSuggestionRequest) -> ExposureSuggestion:
        positions = await self._position_port.get_last_grouped_by_entity(
            PositionQueryRequest(products=EXPOSURE_PRODUCTS)
        )
        instrument = next(
            (i for i in held_instruments(positions.values()) if i.key == request.key),
            None,
        )
        if instrument is None:
            raise InstrumentNotFound()

        answer = await self._instrument_exposure_suggester.suggest(instrument, request)
        # what an entity links to hardly ever has the figures, so once on the web
        # they come from a page or from nowhere
        can_read = answer.document_read and (
            request.document is not None or not answer.web_searched
        )
        return ExposureSuggestion(
            key=instrument.key,
            provider=answer.provider,
            model=answer.model,
            web_searched=answer.web_searched,
            document_read=answer.document_read,
            region=self._exposure(
                ExposureDimension.REGION, instrument, answer, can_read
            ),
            sector=self._exposure(
                ExposureDimension.SECTOR, instrument, answer, can_read
            ),
        )

    @staticmethod
    def _exposure(
        dimension: ExposureDimension,
        instrument: HeldInstrument,
        answer: AIExposureAnswer,
        has_read: bool,
    ) -> Optional[InstrumentExposure]:
        weights = answer.composition.weights(dimension, instrument.kind)
        if not weights:
            return None
        return InstrumentExposure(
            dimension=dimension,
            weights=weights,
            source=ExposureSource.AI,
            updated_at=datetime.now(tzlocal()),
            ai=ai_origin(
                provider=answer.provider,
                model=answer.model,
                basis=answer.composition.basis(dimension, instrument.kind),
                as_of=answer.as_of,
                links=answer.links if answer.web_searched else [],
                has_read=has_read,
            ),
        )
