from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from domain.crypto import CryptoFetchRequest
from domain.dezimal import Dezimal
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.crypto.space.space_client import SpaceClient

SCALE = Dezimal("1e-8")
ADDRESS = "ltc1qfake000000000000000000000000000000a01"
OTHER_ADDRESS = "ltc1qfake000000000000000000000000000000a02"
# P2SH addresses share their format between Bitcoin and Litecoin
SHARED_P2SH = "3FakeP2sh000000000000000000000000a1"


def _stats(funded=0, spent=0, tx_count=0):
    return {
        "funded_txo_count": 0,
        "funded_txo_sum": funded,
        "spent_txo_count": 0,
        "spent_txo_sum": spent,
        "tx_count": tx_count,
    }


def _address_payload(address, chain=None, mempool=None):
    return {
        "address": address,
        "chain_stats": chain or _stats(),
        "mempool_stats": mempool or _stats(),
    }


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
        "infrastructure.client.crypto.space.space_client.http_get_with_backoff",
        AsyncMock(side_effect=list(responses)),
    )


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    await SpaceClient._fetch_address.cache.clear()
    yield
    await SpaceClient._fetch_address.cache.clear()


def _client(chain="ltc", symbol="LTC"):
    return SpaceClient(chain, symbol, SCALE)


def _request(*addresses):
    return CryptoFetchRequest(integrations={}, addresses=list(addresses))


def _balance(results, address):
    return results.results[address].assets[0].balance


class TestBalance:
    @pytest.mark.asyncio
    async def test_spent_outputs_are_subtracted(self):
        # an address of the Litecoin chain that received and spent 2674.36 LTC
        payload = _address_payload(
            ADDRESS, chain=_stats(267436152614, 267436152614, 146)
        )
        with _patch_http(_response(body=payload)):
            results = await _client().fetch(_request(ADDRESS))

        assert _balance(results, ADDRESS) == Dezimal(0)
        assert results.results[ADDRESS].has_txs is True

    @pytest.mark.asyncio
    async def test_partially_spent_address_keeps_the_change(self):
        payload = _address_payload(ADDRESS, chain=_stats(6407053767, 6407021417, 25))
        with _patch_http(_response(body=payload)):
            results = await _client().fetch(_request(ADDRESS))

        assert _balance(results, ADDRESS) == Dezimal("0.0003235")

    @pytest.mark.asyncio
    async def test_unconfirmed_outputs_count(self):
        payload = _address_payload(
            ADDRESS,
            chain=_stats(77951, 54305, 10),
            mempool=_stats(0, 4448, 1),
        )
        with _patch_http(_response(body=payload)):
            results = await _client("btc", "BTC").fetch(_request(ADDRESS))

        assert _balance(results, ADDRESS) == Dezimal("0.00019198")

    @pytest.mark.asyncio
    async def test_address_only_seen_in_mempool_is_used(self):
        payload = _address_payload(ADDRESS, mempool=_stats(4306, 0, 1))
        with _patch_http(_response(body=payload)):
            results = await _client("btc", "BTC").fetch(_request(ADDRESS))

        assert results.results[ADDRESS].has_txs is True
        assert _balance(results, ADDRESS) == Dezimal("0.00004306")

    @pytest.mark.asyncio
    async def test_unused_address(self):
        with _patch_http(_response(body=_address_payload(ADDRESS))):
            results = await _client().fetch(_request(ADDRESS))

        assert results.results[ADDRESS].has_txs is False
        assert _balance(results, ADDRESS) == Dezimal(0)

    @pytest.mark.asyncio
    async def test_missing_stats_read_as_empty(self):
        with _patch_http(_response(body={"address": ADDRESS})):
            results = await _client().fetch(_request(ADDRESS))

        assert results.results[ADDRESS].has_txs is False
        assert _balance(results, ADDRESS) == Dezimal(0)


class TestFailures:
    @pytest.mark.asyncio
    async def test_invalid_address_is_left_out(self):
        with _patch_http(_response(400, "Invalid Litecoin address")):
            results = await _client().fetch(_request(ADDRESS))

        assert results.results == {}

    @pytest.mark.asyncio
    async def test_rate_limit_hands_over_completed_addresses(self):
        payload = _address_payload(ADDRESS, chain=_stats(100, 0, 1))
        with _patch_http(_response(body=payload), _response(429)):
            with pytest.raises(TooManyRequests) as exc_info:
                await _client().fetch(_request(ADDRESS, OTHER_ADDRESS))

        completed = exc_info.value.completed.results
        assert list(completed) == [ADDRESS]
        assert completed[ADDRESS].assets[0].balance == Dezimal("0.000001")

    @pytest.mark.asyncio
    async def test_server_error_raises(self):
        with _patch_http(_response(503)):
            with pytest.raises(RuntimeError, match="HTTP 503"):
                await _client().fetch(_request(ADDRESS))


class TestCache:
    @pytest.mark.asyncio
    async def test_same_address_on_two_chains_is_not_shared(self):
        ltc = _address_payload(SHARED_P2SH, chain=_stats(500000000, 0, 1))
        btc = _address_payload(SHARED_P2SH, chain=_stats(1000, 0, 1))
        with _patch_http(_response(body=ltc), _response(body=btc)) as http:
            ltc_results = await _client("ltc", "LTC").fetch(_request(SHARED_P2SH))
            btc_results = await _client("btc", "BTC").fetch(_request(SHARED_P2SH))

        assert http.await_count == 2
        assert _balance(ltc_results, SHARED_P2SH) == Dezimal(5)
        assert _balance(btc_results, SHARED_P2SH) == Dezimal("0.00001")
        assert btc_results.results[SHARED_P2SH].assets[0].symbol == "BTC"
