import asyncio
import logging
from datetime import datetime
from typing import Optional
from uuid import uuid4

from dateutil.tz import tzlocal

from application.ports.entity_port import EntityPort
from application.ports.instrument_exposure_provider import InstrumentExposureProvider
from application.ports.instrument_port import InstrumentPort
from application.ports.position_port import PositionPort
from domain.exception.exceptions import ExecutionConflict, InstrumentNotFound
from domain.global_position import PositionQueryRequest
from domain.instrument_exposure import (
    EXPOSURE_PRODUCTS,
    ExposureDimension,
    HeldInstrument,
    InstrumentProfilesUpdate,
    RegisteredInstrument,
    best_exposure,
    composition_by_asset_type,
    held_instruments,
)
from domain.use_cases.update_instrument_profiles import UpdateInstrumentProfiles

_MAX_AT_ONCE = 4


class UpdateInstrumentProfilesImpl(UpdateInstrumentProfiles):
    def __init__(
        self,
        instrument_port: InstrumentPort,
        instrument_exposure_provider: InstrumentExposureProvider,
        position_port: PositionPort,
        entity_port: EntityPort,
    ):
        self._instrument_port = instrument_port
        self._instrument_exposure_provider = instrument_exposure_provider
        self._position_port = position_port
        self._entity_port = entity_port

        self._lock = asyncio.Lock()
        self._log = logging.getLogger(__name__)

    async def execute(
        self, force: bool = False, key: Optional[str] = None
    ) -> InstrumentProfilesUpdate:
        if self._lock.locked():
            raise ExecutionConflict()

        async with self._lock:
            disabled = await self._entity_port.get_disabled_entities()
            positions = await self._position_port.get_last_grouped_by_entity(
                PositionQueryRequest(
                    excluded_entities=[entity.id for entity in disabled],
                    products=EXPOSURE_PRODUCTS,
                )
            )
            known = {
                instrument.key: instrument
                for instrument in await self._instrument_port.get_all()
            }
            instruments = [
                await self._register(held, known.get(held.key))
                for held in held_instruments(positions.values())
                if held.code and key in (None, held.key)
            ]
            if key and not instruments:
                raise InstrumentNotFound()

            now = datetime.now(tzlocal())
            due = [i for i in instruments if key or i.is_due(now, force)]
            turn = asyncio.Semaphore(_MAX_AT_ONCE)

            async def complete_in_turn(
                instrument: RegisteredInstrument,
            ) -> tuple[bool, bool]:
                async with turn:
                    return await self._complete(instrument, now)

            results = await asyncio.gather(*map(complete_in_turn, due))
            updated = sum(is_new for is_new, _ in results)
            unanswered = sum(not answered for _, answered in results)
            self._log.info(
                "Looked for the exposure of %d instruments of %d, updated %d, "
                "unanswered %d",
                len(due),
                len(instruments),
                updated,
                unanswered,
            )
            return InstrumentProfilesUpdate(
                registered=sum(1 for i in instruments if i.key not in known),
                updated=updated,
                unanswered=unanswered,
            )

    async def _register(
        self, held: HeldInstrument, known: Optional[RegisteredInstrument]
    ) -> RegisteredInstrument:
        instrument = known or RegisteredInstrument(
            id=uuid4(), key=held.key, kind=held.kind, name=held.name
        )
        said = (held.kind, held.name, held.issuer, held.asset_type)
        if known and said == (known.kind, known.name, known.issuer, known.asset_type):
            return known
        if instrument.kind != held.kind:
            # other sources know about it
            instrument.checked_at = None
        (
            instrument.kind,
            instrument.name,
            instrument.issuer,
            instrument.asset_type,
        ) = said
        await self._instrument_port.save(instrument)
        return instrument

    async def _complete(
        self, instrument: RegisteredInstrument, now: datetime
    ) -> tuple[bool, bool]:
        """Whether something new was found and whether all the sources answered."""
        lookup = await self._instrument_exposure_provider.lookup(instrument)
        compositions = list(lookup.compositions)
        by_asset_type = composition_by_asset_type(instrument.asset_type)
        if by_asset_type:
            compositions.append(by_asset_type)

        is_new = False
        for dimension in ExposureDimension:
            found = best_exposure(dimension, compositions, now)
            stored = instrument.found_exposure(dimension)
            if found is None or (stored and found.is_worse_than(stored)):
                continue
            await self._instrument_port.save_exposure(instrument.id, found)
            is_new = is_new or stored is None or stored.weights != found.weights
        await self._instrument_port.mark_checked(instrument.id, now, lookup.answered)
        return is_new, lookup.answered
