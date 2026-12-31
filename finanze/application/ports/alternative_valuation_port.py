import abc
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
    async def update_snapshot_values(self, snapshots: list[AlternativeSnapshot]):
        raise NotImplementedError
