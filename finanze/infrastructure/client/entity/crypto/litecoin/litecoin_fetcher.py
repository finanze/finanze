import logging

from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from domain.crypto import (
    CryptoFetchRequest,
    CryptoFetchResults,
)
from domain.dezimal import Dezimal
from infrastructure.client.crypto.blockcypher.blockcypher_client import (
    BlockcypherClient,
)
from infrastructure.client.crypto.space.space_client import SpaceClient
from infrastructure.client.entity.crypto.provider_fallback import fetch_with_fallback

CHAIN = "litecoin"


def _set_chain(results: CryptoFetchResults) -> CryptoFetchResults:
    for result in results.results.values():
        if result is None:
            continue
        for asset in result.assets:
            asset.chain = CHAIN
    return results


class LitecoinFetcher(CryptoEntityFetcher):
    TTL = 60
    SCALE = Dezimal("1e-8")

    def __init__(self):
        self._bc_client = BlockcypherClient(chain="ltc", symbol="LTC", scale=self.SCALE)
        self._s_client = SpaceClient(chain="ltc", symbol="LTC", scale=self.SCALE)

        self._log = logging.getLogger(__name__)

    async def fetch(self, request: CryptoFetchRequest) -> CryptoFetchResults:
        return _set_chain(
            await fetch_with_fallback(
                self._bc_client, self._s_client, request, self._log, "Litecoin"
            )
        )
