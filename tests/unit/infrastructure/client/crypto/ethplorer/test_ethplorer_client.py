from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from domain.exception.exceptions import (
    AddressNotFound,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from infrastructure.client.crypto.ethplorer.ethplorer_client import EthplorerClient

ETHPLORER = "https://api.ethplorer.io"
BINPLORER = "https://api.binplorer.com"
ADDRESS = "0xfake00000000000000000000000000000000c001"
USER_KEY = {"api_key": "EK-fake-user-key"}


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
        "infrastructure.client.crypto.ethplorer.ethplorer_client.http_get_with_backoff",
        AsyncMock(side_effect=list(responses)),
    )


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    await EthplorerClient.fetch_address_info.cache.clear()
    yield
    await EthplorerClient.fetch_address_info.cache.clear()


def _requested_url(http) -> str:
    return http.await_args.args[0]


class TestApiKey:
    @pytest.mark.asyncio
    async def test_uses_the_user_key(self):
        with _patch_http(_response(body={"ETH": {"rawBalance": "0"}})) as http:
            await EthplorerClient().fetch_address_info(ETHPLORER, ADDRESS, USER_KEY)

        assert _requested_url(http) == (
            f"{ETHPLORER}/getAddressInfo/{ADDRESS}?apiKey=EK-fake-user-key"
        )

    @pytest.mark.asyncio
    async def test_same_key_on_binplorer(self):
        with _patch_http(_response(body={"ETH": {"rawBalance": "0"}})) as http:
            await EthplorerClient().fetch_address_info(BINPLORER, ADDRESS, USER_KEY)

        assert _requested_url(http).startswith(f"{BINPLORER}/getAddressInfo/")
        assert _requested_url(http).endswith("apiKey=EK-fake-user-key")

    @pytest.mark.asyncio
    async def test_freekey_without_integration(self):
        with _patch_http(_response(body={"ETH": {"rawBalance": "0"}})) as http:
            await EthplorerClient().fetch_address_info(ETHPLORER, ADDRESS)

        assert _requested_url(http).endswith("apiKey=freekey")


class TestFailures:
    @pytest.mark.asyncio
    async def test_rejected_key_is_invalid_credentials(self):
        body = {"error": {"code": 1, "message": "Invalid API key"}}
        with _patch_http(_response(401, body)):
            with pytest.raises(IntegrationSetupError) as exc_info:
                await EthplorerClient().fetch_address_info(ETHPLORER, ADDRESS, USER_KEY)

        assert exc_info.value.code == IntegrationSetupErrorCode.INVALID_CREDENTIALS

    @pytest.mark.asyncio
    async def test_rate_limit(self):
        with _patch_http(_response(429)):
            with pytest.raises(TooManyRequests):
                await EthplorerClient().fetch_address_info(ETHPLORER, ADDRESS, USER_KEY)

    @pytest.mark.asyncio
    async def test_invalid_address(self):
        body = {"error": {"code": 104, "message": "Invalid address format"}}
        with _patch_http(_response(406, body)):
            with pytest.raises(AddressNotFound):
                await EthplorerClient().fetch_address_info(ETHPLORER, ADDRESS, USER_KEY)
