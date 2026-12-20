from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.crypto import CryptoFetchRequest
from domain.dezimal import Dezimal
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.crypto.blockchain.blockchain_client import BlockchainClient

SCALE = Dezimal("1e-8")


def _address(i: int) -> str:
    return f"bc1qfake{i:033d}"


def _response(status=200, body=None):
    response = MagicMock()
    response.status = status
    response.ok = 200 <= status < 300
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value="error body")
    response.raise_for_status = MagicMock(side_effect=RuntimeError(f"HTTP {status}"))
    return response


def _multiaddr(addresses):
    return {
        "addresses": [
            {"address": a, "final_balance": 1000, "n_tx": 1} for a in addresses
        ]
    }


def _patch_http(*responses):
    return patch(
        "infrastructure.client.crypto.blockchain.blockchain_client.http_get_with_backoff",
        AsyncMock(side_effect=list(responses)),
    )


class TestRateLimit:
    @pytest.mark.asyncio
    async def test_hands_over_completed_batches(self):
        batch_size = BlockchainClient.MAX_ADDRESSES_PER_REQUEST
        addresses = [_address(i) for i in range(batch_size + 5)]
        first_batch = addresses[:batch_size]

        with _patch_http(_response(body=_multiaddr(first_batch)), _response(429)):
            with pytest.raises(TooManyRequests) as exc_info:
                await BlockchainClient(SCALE).fetch(
                    CryptoFetchRequest(integrations={}, addresses=addresses)
                )

        completed = exc_info.value.completed.results
        assert list(completed) == first_batch
        assert completed[first_batch[0]].assets[0].balance == Dezimal("0.00001")

    @pytest.mark.asyncio
    async def test_first_batch_rate_limited_hands_over_nothing(self):
        with _patch_http(_response(429)):
            with pytest.raises(TooManyRequests) as exc_info:
                await BlockchainClient(SCALE).fetch(
                    CryptoFetchRequest(integrations={}, addresses=[_address(1)])
                )

        assert exc_info.value.completed.results == {}
