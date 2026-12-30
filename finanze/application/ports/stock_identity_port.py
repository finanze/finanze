import abc
from uuid import UUID

from domain.stock_identity import StockCorrection, StockIdentity


class StockIdentityPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_by_entity(self, entity_id: UUID) -> list[StockIdentity]:
        """How each stock was saved in what was fetched from the entity."""
        raise NotImplementedError

    @abc.abstractmethod
    async def correct(self, entity_id: UUID, corrections: list[StockCorrection]):
        """Rewrites what was fetched from the entity, and moves to the new ISIN
        whatever the user had set for the ticker it was followed by."""
        raise NotImplementedError
