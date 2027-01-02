import json
from collections import defaultdict
from datetime import datetime
from typing import Optional
from uuid import UUID

from dateutil.tz import tzlocal

from application.ports.instrument_port import InstrumentPort
from domain.dezimal import Dezimal
from domain.global_position import AssetType
from domain.instrument_exposure import (
    AIExposureOrigin,
    ExposureBasis,
    ExposureDimension,
    ExposureSource,
    InstrumentExposure,
    InstrumentKind,
    RegisteredInstrument,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.instrument.queries import InstrumentQueries


def _map_exposure(row) -> InstrumentExposure:
    return InstrumentExposure(
        dimension=ExposureDimension(row["dimension"]),
        weights={
            code: Dezimal(weight) for code, weight in json.loads(row["weights"]).items()
        },
        source=ExposureSource(row["source"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        manual=bool(row["is_manual"]),
        ai=_map_origin(row["origin"]),
    )


def _map_origin(origin: Optional[str]) -> Optional[AIExposureOrigin]:
    if not origin:
        return None
    data = json.loads(origin)
    return AIExposureOrigin(
        basis=ExposureBasis(data["basis"]),
        provider=data["provider"],
        model=data["model"],
        as_of=data.get("as_of"),
        links=data.get("links") or [],
    )


def _origin_json(origin: Optional[AIExposureOrigin]) -> Optional[str]:
    if origin is None:
        return None
    return json.dumps(
        {
            "basis": origin.basis.value,
            "provider": origin.provider,
            "model": origin.model,
            "as_of": origin.as_of,
            "links": origin.links,
        }
    )


def _map_instrument(row, exposures: list[InstrumentExposure]) -> RegisteredInstrument:
    return RegisteredInstrument(
        id=UUID(row["id"]),
        key=row["asset_key"],
        kind=InstrumentKind(row["kind"]),
        name=row["name"],
        issuer=row["issuer"],
        asset_type=AssetType(row["asset_type"]) if row["asset_type"] else None,
        checked_at=(
            datetime.fromisoformat(row["checked_at"]) if row["checked_at"] else None
        ),
        answered=bool(row["answered"]),
        exposures=exposures,
    )


class InstrumentRepository(InstrumentPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_all(self) -> list[RegisteredInstrument]:
        async with self._db_client.read() as cursor:
            await cursor.execute(InstrumentQueries.GET_ALL_EXPOSURES)
            exposures: dict[str, list[InstrumentExposure]] = defaultdict(list)
            for row in await cursor.fetchall():
                exposures[row["instrument_id"]].append(_map_exposure(row))
            await cursor.execute(InstrumentQueries.GET_ALL)
            return [
                _map_instrument(row, exposures[row["id"]])
                for row in await cursor.fetchall()
            ]

    async def get_by_key(self, key: str) -> Optional[RegisteredInstrument]:
        async with self._db_client.read() as cursor:
            await cursor.execute(InstrumentQueries.GET_BY_KEY, (key,))
            row = await cursor.fetchone()
            if row is None:
                return None
            await cursor.execute(InstrumentQueries.GET_EXPOSURES, (row["id"],))
            return _map_instrument(
                row, [_map_exposure(exposure) for exposure in await cursor.fetchall()]
            )

    async def save(self, instrument: RegisteredInstrument):
        now = datetime.now(tzlocal()).isoformat()
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                InstrumentQueries.SAVE,
                (
                    str(instrument.id),
                    instrument.key,
                    instrument.kind.value,
                    instrument.name,
                    instrument.issuer,
                    instrument.asset_type.value if instrument.asset_type else None,
                    (
                        instrument.checked_at.isoformat()
                        if instrument.checked_at
                        else None
                    ),
                    instrument.answered,
                    now,
                    now,
                ),
            )

    async def save_exposure(self, instrument_id: UUID, exposure: InstrumentExposure):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                InstrumentQueries.SAVE_EXPOSURE,
                (
                    str(instrument_id),
                    exposure.dimension.value,
                    exposure.manual,
                    json.dumps(
                        {code: str(weight) for code, weight in exposure.weights.items()}
                    ),
                    exposure.source.value,
                    exposure.updated_at.isoformat(),
                    _origin_json(exposure.ai),
                ),
            )

    async def delete_chosen_exposure(
        self, instrument_id: UUID, dimension: ExposureDimension
    ):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                InstrumentQueries.DELETE_CHOSEN_EXPOSURE,
                (str(instrument_id), dimension.value),
            )

    async def mark_checked(self, instrument_id: UUID, now: datetime, answered: bool):
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                InstrumentQueries.MARK_CHECKED,
                (now.isoformat(), answered, str(instrument_id)),
            )
