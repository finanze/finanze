import asyncio
import base64
import json

import httpx
import pytest

from domain.entity_login import LoginResultCode
from infrastructure.client.entity.exchange.kraken import kraken_client
from infrastructure.client.entity.exchange.kraken.kraken_client import KrakenClient
from infrastructure.client.http.http_session import HttpSession

SECRET = base64.b64encode(b"test secret").decode()


@pytest.mark.asyncio
async def test_balance_request_signs_exact_body(monkeypatch):
    monkeypatch.setattr(
        kraken_client.time, "time_ns", lambda: 1_767_225_600_000_000_000
    )

    def handle(request):
        assert request.method == "POST"
        assert request.url.path == "/0/private/Balance"
        assert request.headers["API-Key"] == "test key"
        assert request.content == b'{"nonce": 1767225600000}'
        assert request.headers["API-Sign"] == (
            "oI0Mziw/Mr66aIqI8B1buq32VQy3QoWUBLwMDt225CU+kK2Htik6DRsxT9LeGR9r"
            "91yfdKAokXQrgNizgK1+AA=="
        )
        return httpx.Response(200, json={"error": [], "result": {}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(
            kraken_client, "get_http_session", lambda: HttpSession(http)
        )
        assert (
            await KrakenClient().setup("test key", SECRET)
        ).code == LoginResultCode.CREATED


@pytest.mark.asyncio
async def test_rejects_bad_credentials_and_clears_previous_key(monkeypatch):
    def handle(request):
        return httpx.Response(200, json={"error": ["EAPI:Invalid key"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(
            kraken_client, "get_http_session", lambda: HttpSession(http)
        )
        client = KrakenClient()
        assert (
            await client.setup("test key", "!")
        ).code == LoginResultCode.INVALID_CREDENTIALS
        assert (
            await client.setup("test key", SECRET)
        ).code == LoginResultCode.INVALID_CREDENTIALS
        with pytest.raises(RuntimeError, match="credentials are not set"):
            await client.get_balances()


@pytest.mark.asyncio
async def test_concurrent_accounts_keep_credentials_separate(monkeypatch):
    nonces = []

    def handle(request):
        nonces.append(json.loads(request.content)["nonce"])
        return httpx.Response(
            200, json={"error": [], "result": {"key": request.headers["API-Key"]}}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(
            kraken_client, "get_http_session", lambda: HttpSession(http)
        )
        client = KrakenClient()
        second_logged_in = asyncio.Event()

        async def first():
            await client.setup("first", SECRET)
            await second_logged_in.wait()
            return await client.get_balances()

        async def second():
            await client.setup("second", SECRET)
            second_logged_in.set()
            return await client.get_balances()

        assert await asyncio.gather(first(), second()) == [
            {"key": "first"},
            {"key": "second"},
        ]
    assert len(nonces) == 4
    assert nonces == sorted(set(nonces))
