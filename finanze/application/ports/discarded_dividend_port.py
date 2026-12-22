import abc
from datetime import date
from uuid import UUID

from domain.global_position import ProductType


class DiscardedDividendPort(metaclass=abc.ABCMeta):
    """The dividends of a holding said not to have been received."""

    @abc.abstractmethod
    async def get_ex_dates(
        self, entity_id: UUID, product_type: ProductType, asset_key: str
    ) -> set[date]:
        raise NotImplementedError

    @abc.abstractmethod
    async def add(
        self, entity_id: UUID, product_type: ProductType, asset_key: str, ex_date: date
    ) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    async def remove(
        self, entity_id: UUID, product_type: ProductType, asset_key: str, ex_date: date
    ) -> None:
        raise NotImplementedError
