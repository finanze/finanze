import abc
from datetime import date
from uuid import UUID

from domain.global_position import ProductType
from domain.manual_holdings import SuggestionKind


class DiscardedSuggestionPort(metaclass=abc.ABCMeta):
    """The dividends and splits of a holding said not to concern it, by day."""

    @abc.abstractmethod
    async def get_days(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
    ) -> set[date]:
        raise NotImplementedError

    @abc.abstractmethod
    async def add(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
        day: date,
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def remove(
        self,
        kind: SuggestionKind,
        entity_id: UUID,
        product_type: ProductType,
        asset_key: str,
        day: date,
    ) -> None:
        raise NotImplementedError
