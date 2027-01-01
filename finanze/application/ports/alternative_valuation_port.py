import abc
from datetime import date
from typing import Optional
from uuid import UUID

from domain.global_position import AlternativeSnapshot, AlternativeValuation


class AlternativeValuationPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_by_entity(
        self, entity_id: UUID, entity_account_id: Optional[UUID] = None
    ) -> dict[str, list[AlternativeValuation]]:
        """The valuations of each investment, by its key."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_id(self, valuation_id: UUID) -> Optional[AlternativeValuation]:
        raise NotImplementedError

    @abc.abstractmethod
    async def save(self, valuation: AlternativeValuation):
        """Stores it in place of any other of the same investment and day."""
        raise NotImplementedError

    @abc.abstractmethod
    async def delete(self, valuation_id: UUID):
        raise NotImplementedError

    @abc.abstractmethod
    async def get_snapshots(
        self, entity_id: UUID, entity_account_id: Optional[UUID], asset_key: str
    ) -> list[AlternativeSnapshot]:
        """How the investment was in every saved position, oldest first."""
        raise NotImplementedError

    @abc.abstractmethod
    async def update_snapshots(self, snapshots: list[AlternativeSnapshot]):
        """Changes what they say it cost, what is pending and what they are worth."""
        raise NotImplementedError

    @abc.abstractmethod
    async def remove_manual_snapshots(
        self,
        entity_id: UUID,
        asset_key: str,
        from_date: date = date.min,
        before: date = date.max,
    ):
        """Takes the investment out of the positions saved by hand on those days."""
        raise NotImplementedError

    @abc.abstractmethod
    async def restore_manual_snapshots(
        self, entity_id: UUID, asset_key: str, from_date: date
    ):
        """Puts the investment, as it was last saved, in the positions saved by
        hand since a day that miss it."""
        raise NotImplementedError
