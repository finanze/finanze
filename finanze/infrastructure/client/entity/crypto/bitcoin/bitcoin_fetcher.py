import logging

from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from domain.crypto import (
    CryptoFetchRequest,
    CryptoFetchResults,
)
from domain.dezimal import Dezimal
from infrastructure.client.crypto.blockchain.blockchain_client import BlockchainClient
from infrastructure.client.crypto.space.space_client import SpaceClient
from infrastructure.client.entity.crypto.provider_fallback import fetch_with_fallback

CHAIN = "bitcoin"


def _set_chain(results: CryptoFetchResults) -> CryptoFetchResults:
    for result in results.results.values():
        if result is None:
            continue
        for asset in result.assets:
            asset.chain = CHAIN
    return results


class BitcoinFetcher(CryptoEntityFetcher):
    SCALE = Dezimal("1e-8")

    def __init__(self):
        self._bc_client = BlockchainClient(self.SCALE)
        # One request per address instead of blockchain.info's 80, so it is only
        # asked when blockchain.info fails or rate limits.
        self._mps_client = SpaceClient("btc", "BTC", self.SCALE)
        self._log = logging.getLogger(__name__)

    async def fetch(self, request: CryptoFetchRequest) -> CryptoFetchResults:
        return _set_chain(
            await fetch_with_fallback(
                self._bc_client, self._mps_client, request, self._log, "Bitcoin"
            )
        )
