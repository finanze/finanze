import abc
from datetime import datetime
from typing import Optional
from uuid import UUID

from domain.instrument_exposure import (
    ExposureDimension,
    InstrumentExposure,
    RegisteredInstrument,
)


class InstrumentPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_all(self) -> list[RegisteredInstrument]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_key(self, key: str) -> Optional[RegisteredInstrument]:
        raise NotImplementedError

    @abc.abstractmethod
    async def save(self, instrument: RegisteredInstrument):
        """Registers it or updates what identifies it, not its exposures."""
        raise NotImplementedError

    @abc.abstractmethod
    async def save_exposure(self, instrument_id: UUID, exposure: InstrumentExposure):
        """Replaces the one it had in that dimension. The one the user chose and
        the one that was found are kept apart."""
        raise NotImplementedError

    @abc.abstractmethod
    async def delete_chosen_exposure(
        self, instrument_id: UUID, dimension: ExposureDimension
    ):
        """Forgets what the user said or accepted from an AI, to go back to what
        the sources tell."""
        raise NotImplementedError

    @abc.abstractmethod
    async def mark_checked(self, instrument_id: UUID, now: datetime, answered: bool):
        raise NotImplementedError
