import abc
from collections.abc import Sequence
from datetime import date
from typing import Optional

from domain.gains_timeline import (
    AssetSnapshot,
    GainsAssetFilter,
    GainsFlow,
    GainsSplit,
    GainsSettlement,
)


class GainsTimelinePort(metaclass=abc.ABCMeta):
    """Of the ``disconnected_ids`` only what was entered by hand is read, not what
    they reported while they were connected."""

    @abc.abstractmethod
    async def get_asset_snapshots(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        from_date: Optional[date] = None,
        disconnected_ids: Sequence[str] = (),
    ) -> list[AssetSnapshot]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_flows(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        disconnected_ids: Sequence[str] = (),
    ) -> list[GainsFlow]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_split_ratios(
        self, assets: list[GainsAssetFilter]
    ) -> list[GainsSplit]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_settlements(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        disconnected_ids: Sequence[str] = (),
    ) -> list[GainsSettlement]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_data_version(self) -> str:
        raise NotImplementedError
