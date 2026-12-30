from datetime import datetime
from uuid import uuid4

from dateutil.tz import tzlocal

from application.ports.instrument_port import InstrumentPort
from application.ports.position_port import PositionPort
from domain.exception.exceptions import InstrumentNotFound
from domain.global_position import PositionQueryRequest
from domain.instrument_exposure import (
    EXPOSURE_PRODUCTS,
    ExposureSource,
    InstrumentExposure,
    ManualExposureRequest,
    RegisteredInstrument,
    check_manual_weights,
    held_instruments,
)
from domain.use_cases.set_instrument_exposure import SetInstrumentExposure


class SetInstrumentExposureImpl(SetInstrumentExposure):
    def __init__(self, instrument_port: InstrumentPort, position_port: PositionPort):
        self._instrument_port = instrument_port
        self._position_port = position_port

    async def execute(self, request: ManualExposureRequest):
        instrument = await self._instrument_port.get_by_key(request.key)
        if request.weights is None:
            if instrument is None:
                raise InstrumentNotFound()
            await self._instrument_port.delete_manual_exposure(
                instrument.id, request.dimension
            )
            return

        is_new = instrument is None
        if is_new:
            instrument = await self._held(request.key)
        exposure = InstrumentExposure(
            dimension=request.dimension,
            weights=check_manual_weights(
                request.dimension, instrument.kind, request.weights
            ),
            source=ExposureSource.MANUAL,
            updated_at=datetime.now(tzlocal()),
        )
        if is_new:
            await self._instrument_port.save(instrument)
        await self._instrument_port.save_exposure(instrument.id, exposure)

    async def _held(self, key: str) -> RegisteredInstrument:
        """The ones without an ISIN are only registered when the user tells
        something of them, as nobody else can."""
        positions = await self._position_port.get_last_grouped_by_entity(
            PositionQueryRequest(products=EXPOSURE_PRODUCTS)
        )
        for held in held_instruments(positions.values()):
            if held.key == key:
                return RegisteredInstrument(
                    id=uuid4(),
                    key=held.key,
                    kind=held.kind,
                    name=held.name,
                    issuer=held.issuer,
                    asset_type=held.asset_type,
                )
        raise InstrumentNotFound()
