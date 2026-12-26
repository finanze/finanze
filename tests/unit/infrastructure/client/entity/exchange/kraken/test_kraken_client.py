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
        if request.url.path != "/0/private/Balance":
            return httpx.Response(200, json={"error": [], "result": {}})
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
    assert len(nonces) == 8
    assert nonces == sorted(set(nonces))


async def _setup_with(monkeypatch, respond):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: respond(request.url.path.rsplit("/", 1)[-1])
        )
    ) as http:
        monkeypatch.setattr(
            kraken_client, "get_http_session", lambda: HttpSession(http)
        )
        return await KrakenClient().setup("test key", SECRET)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "denied, missing",
    [
        ({"Balance"}, "Query Funds"),
        ({"TradesHistory"}, "Query Closed Orders & Trades"),
        ({"Ledgers"}, "Query Ledger Entries"),
        (
            {"TradesHistory", "Ledgers"},
            "Query Closed Orders & Trades, Query Ledger Entries",
        ),
    ],
)
async def test_names_the_permissions_the_key_lacks(
    monkeypatch, caplog, denied, missing
):
    def respond(endpoint):
        error = ["EGeneral:Permission denied"] if endpoint in denied else []
        return httpx.Response(200, json={"error": error, "result": {}})

    result = await _setup_with(monkeypatch, respond)

    assert result.code == LoginResultCode.INVALID_CREDENTIALS
    assert result.message == f"The API key is missing permissions: {missing}"
    assert result.message in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, code, details",
    [
        ("EAPI:Invalid key", LoginResultCode.INVALID_CREDENTIALS, None),
        ("EAPI:Invalid signature", LoginResultCode.INVALID_CREDENTIALS, None),
        ("EGeneral:Temporary lockout", LoginResultCode.COOLDOWN, {"wait": 1200}),
        ("EService:Unavailable", LoginResultCode.CURRENTLY_UNAVAILABLE, None),
        ("EGeneral:Internal error:5", LoginResultCode.CURRENTLY_UNAVAILABLE, None),
        ("EAPI:Invalid nonce", LoginResultCode.UNEXPECTED_ERROR, None),
        ("EAuth:Account unconfirmed", LoginResultCode.UNEXPECTED_ERROR, None),
    ],
)
async def test_explains_why_it_could_not_connect(
    monkeypatch, caplog, error, code, details
):
    result = await _setup_with(
        monkeypatch, lambda _: httpx.Response(200, json={"error": [error]})
    )

    assert (result.code, result.message, result.details) == (code, error, details)
    assert error in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, code",
    [
        (503, LoginResultCode.CURRENTLY_UNAVAILABLE),
        (403, LoginResultCode.UNEXPECTED_ERROR),
    ],
)
async def test_tells_an_outage_from_a_rejected_request(monkeypatch, status, code):
    result = await _setup_with(monkeypatch, lambda _: httpx.Response(status))

    assert result.code == code
    assert str(status) in result.message


@pytest.mark.asyncio
async def test_reports_a_connection_failure(monkeypatch):
    def respond(_):
        raise httpx.ConnectError("no route to host")

    result = await _setup_with(monkeypatch, respond)

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
    assert result.message == "no route to host"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", ["EAPI:Rate limit exceeded", "EAuth:Too many requests"]
)
async def test_waits_and_retries_when_asked_to_slow_down(monkeypatch, error):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(kraken_client.asyncio, "sleep", sleep)
    refused = httpx.Response(200, json={"error": [error]})
    answers = [refused, httpx.Response(200, json={"error": [], "result": {}})]
    result = await _setup_with(
        monkeypatch, lambda _: answers.pop(0) if len(answers) > 1 else answers[0]
    )
    assert result.code == LoginResultCode.CREATED
    assert waits == [15]

    result = await _setup_with(monkeypatch, lambda _: refused)
    assert result.code == LoginResultCode.COOLDOWN
    assert waits == [15, 15, 30]
