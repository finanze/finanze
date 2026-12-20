from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.crypto import (
    CryptoCurrencyType,
    CryptoFetchedPosition,
    CryptoFetchRequest,
    CryptoFetchResult,
    CryptoFetchResults,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.entity.crypto.bitcoin.bitcoin_fetcher import BitcoinFetcher

FAKE_ADDRESS = "bc1qfake0000000000000000000000000000000a01"
EMPTY_ADDRESS = "bc1qfake0000000000000000000000000000000a02"


def _client_results():
    return CryptoFetchResults(
        results={
            FAKE_ADDRESS: CryptoFetchResult(
                address=FAKE_ADDRESS,
                has_txs=True,
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal("0.25"),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            ),
            EMPTY_ADDRESS: None,
        }
    )


class TestBitcoinFetcherChain:
    @pytest.mark.asyncio
    async def test_positions_carry_chain(self):
        fetcher = BitcoinFetcher()
        fetcher._bc_client.fetch = AsyncMock(return_value=_client_results())

        results = await fetcher.fetch(
            CryptoFetchRequest(integrations={}, addresses=[FAKE_ADDRESS, EMPTY_ADDRESS])
        )

        asset = results.results[FAKE_ADDRESS].assets[0]
        assert asset.symbol == "BTC"
        assert asset.balance == Dezimal("0.25")
        assert asset.chain == "bitcoin"
        assert results.results[EMPTY_ADDRESS] is None


class TestBitcoinFetcherFallback:
    def test_fallback_is_mempool_space(self):
        assert BitcoinFetcher()._mps_client.base_url == "https://mempool.space/api"

    @pytest.mark.asyncio
    async def test_blockchain_info_down_uses_mempool_space(self):
        fetcher = BitcoinFetcher()
        fetcher._bc_client.fetch = AsyncMock(side_effect=RuntimeError("HTTP 503"))
        fetcher._mps_client.fetch = AsyncMock(return_value=_client_results())

        results = await fetcher.fetch(
            CryptoFetchRequest(integrations={}, addresses=[FAKE_ADDRESS, EMPTY_ADDRESS])
        )

        asset = results.results[FAKE_ADDRESS].assets[0]
        assert asset.balance == Dezimal("0.25")
        assert asset.chain == "bitcoin"
        fetcher._mps_client.fetch.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_rate_limited_blockchain_info_keeps_answered_addresses(self):
        answered = CryptoFetchResults(
            results={FAKE_ADDRESS: _client_results().results[FAKE_ADDRESS]}
        )
        fetcher = BitcoinFetcher()
        fetcher._bc_client.fetch = AsyncMock(side_effect=TooManyRequests(answered))
        fetcher._mps_client.fetch = AsyncMock(
            return_value=CryptoFetchResults(results={EMPTY_ADDRESS: None})
        )

        results = await fetcher.fetch(
            CryptoFetchRequest(integrations={}, addresses=[FAKE_ADDRESS, EMPTY_ADDRESS])
        )

        assert results.results[FAKE_ADDRESS].assets[0].chain == "bitcoin"
        assert results.results[EMPTY_ADDRESS] is None
        request = fetcher._mps_client.fetch.await_args.args[0]
        assert request.addresses == [EMPTY_ADDRESS]
