from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from domain.crypto import CryptoFetchRequest
from domain.dezimal import Dezimal
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.crypto.blockcypher import blockcypher_client
from infrastructure.client.crypto.blockcypher.blockcypher_client import (
    BlockcypherClient,
)

SCALE = Dezimal("1e-8")
ADDRESS = "ltc1qfake000000000000000000000000000000b01"
OTHER_ADDRESS = "ltc1qfake000000000000000000000000000000b02"
THIRD_ADDRESS = "ltc1qfake000000000000000000000000000000b03"


def _response(status=200, body=None):
    response = MagicMock()
    response.status = status
    response.ok = 200 <= status < 300
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value="error body")
    response.raise_for_status = MagicMock(side_effect=RuntimeError(f"HTTP {status}"))
    return response


def _patch_http(*responses):
    return patch(
        "infrastructure.client.crypto.blockcypher.blockcypher_client.http_get_with_backoff",
        AsyncMock(side_effect=list(responses)),
    )


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    await BlockcypherClient._fetch_addresses.cache.clear()
    yield
    await BlockcypherClient._fetch_addresses.cache.clear()


def _client():
    return BlockcypherClient(chain="ltc", symbol="LTC", scale=SCALE)


def _request(*addresses):
    return CryptoFetchRequest(integrations={}, addresses=list(addresses))


class TestBalance:
    @pytest.mark.asyncio
    async def test_uses_final_balance_when_confirmations_lag(self):
        # shape returned for an address emptied in the block at the tip, which
        # BlockCypher still counted as unconfirmed
        body = {
            "address": ADDRESS,
            "balance": 2706602010,
            "unconfirmed_balance": -2706602010,
            "final_balance": 0,
            "n_tx": 145,
            "unconfirmed_n_tx": 1,
            "final_n_tx": 146,
        }
        with _patch_http(_response(body=body)):
            results = await _client().fetch(_request(ADDRESS))

        result = results.results[ADDRESS]
        assert result.assets[0].balance == Dezimal(0)
        assert result.has_txs is True

    @pytest.mark.asyncio
    async def test_address_with_only_unconfirmed_activity_is_used(self):
        body = {
            "address": ADDRESS,
            "balance": 0,
            "unconfirmed_balance": 150000000,
            "final_balance": 150000000,
            "n_tx": 0,
            "unconfirmed_n_tx": 1,
            "final_n_tx": 1,
        }
        with _patch_http(_response(body=body)):
            results = await _client().fetch(_request(ADDRESS))

        result = results.results[ADDRESS]
        assert result.assets[0].balance == Dezimal("1.5")
        assert result.has_txs is True

    @pytest.mark.asyncio
    async def test_falls_back_to_confirmed_fields(self):
        body = {"address": ADDRESS, "balance": 250000000, "n_tx": 3}
        with _patch_http(_response(body=body)):
            results = await _client().fetch(_request(ADDRESS))

        assert results.results[ADDRESS].assets[0].balance == Dezimal("2.5")
        assert results.results[ADDRESS].has_txs is True

    @pytest.mark.asyncio
    async def test_batch_with_unknown_address(self):
        body = [
            {"address": ADDRESS, "final_balance": 100000000, "final_n_tx": 2},
            {"error": "Unable to find address"},
        ]
        with _patch_http(_response(body=body)):
            results = await _client().fetch(_request(ADDRESS, OTHER_ADDRESS))

        assert results.results[ADDRESS].assets[0].balance == Dezimal(1)
        assert results.results[OTHER_ADDRESS] is None


class TestFailures:
    @pytest.mark.asyncio
    async def test_rate_limit_hands_over_completed_batches(self):
        first = [
            {"address": ADDRESS, "final_balance": 100000000, "final_n_tx": 1},
            {"address": OTHER_ADDRESS, "final_balance": 0, "final_n_tx": 0},
        ]
        with _patch_http(_response(body=first), _response(429)):
            with pytest.raises(TooManyRequests) as exc_info:
                await _client().fetch(_request(ADDRESS, OTHER_ADDRESS, THIRD_ADDRESS))

        completed = exc_info.value.completed.results
        assert set(completed) == {ADDRESS, OTHER_ADDRESS}

    @pytest.mark.asyncio
    async def test_is_not_asked_again_until_the_hour_ends(self, monkeypatch):
        clock = MagicMock(wraps=datetime)
        clock.now.return_value = datetime(2026, 1, 5, 23, 40, tzinfo=timezone.utc)
        monkeypatch.setattr(blockcypher_client, "datetime", clock)
        client = _client()
        body = {"address": ADDRESS, "final_balance": 100000000, "final_n_tx": 1}

        with _patch_http(_response(429), _response(body=body)) as http_get:
            for _ in range(3):
                with pytest.raises(TooManyRequests) as exc_info:
                    await client.fetch(_request(ADDRESS))
                assert exc_info.value.completed.results == {}
            assert http_get.await_count == 1
            assert http_get.await_args.kwargs["max_retries"] == 1

            clock.now.return_value = datetime(2026, 1, 6, 0, 0, tzinfo=timezone.utc)
            results = await client.fetch(_request(ADDRESS))

        assert http_get.await_count == 2
        assert results.results[ADDRESS].assets[0].balance == Dezimal(1)
