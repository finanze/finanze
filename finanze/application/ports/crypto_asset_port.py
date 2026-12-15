import abc
from typing import Optional

from domain.crypto import CryptoAsset
from domain.external_integration import ExternalIntegrationId


class CryptoAssetRegistryPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def get_by_symbol(self, symbol: str) -> Optional[CryptoAsset]:
        raise NotImplementedError

    @abc.abstractmethod
    async def get_by_external_id(
        self,
        provider: ExternalIntegrationId,
        external_id: str,
        symbol: Optional[str] = None,
    ) -> Optional[CryptoAsset]:
        """The coin a provider knows by that id. Symbols are shared by several
        coins, so they only choose between records of the same one."""
        raise NotImplementedError

    @abc.abstractmethod
    async def save(self, asset: CryptoAsset):
        raise NotImplementedError
