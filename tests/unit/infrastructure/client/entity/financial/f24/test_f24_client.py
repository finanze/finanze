import json
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.entity_login import LoginResultCode
from infrastructure.client.entity.financial.f24 import f24_client
from infrastructure.client.entity.financial.f24.f24_client import F24APIClient

LOGGED = {"success": True, "logged": True, "SID": "sid"}
USERS = {"users": [{"id": 1, "account_type": "brokerage"}]}


def _response(body, status=200):
    response = MagicMock(ok=status < 400, status=status)
    response.json = AsyncMock(return_value=body)
    response.text = AsyncMock(return_value=json.dumps(body))
    return response


@pytest_asyncio.fixture
async def session(monkeypatch):
    session = MagicMock(headers={})
    session.post = AsyncMock()
    monkeypatch.setattr(f24_client, "new_http_session", lambda: session)
    yield session
    await F24APIClient.get_connected_users_assets.cache.clear()
    await F24APIClient.get_allowed_currency_pairs.cache.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        "Incorrect e-mail or password",
        "Incorrect email or password",
        " Incorrect email or password, two attempts remaining ",
        "Invalid credentials. 2 attempts remaining",
        "Last attempt remaining. Incorrect entry will temporarily block your login",
    ],
)
async def test_wrong_password_is_reported_as_invalid_credentials(session, error):
    session.post.return_value = _response(
        {"blocked": False, "error": error, "title": None}
    )

    result = await F24APIClient().login("user@example.com", "password")

    assert result.code == LoginResultCode.INVALID_CREDENTIALS
    session.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_wrong_password_in_the_second_step(session):
    session.post.side_effect = [
        _response(LOGGED),
        _response(USERS),
        _response({"error": "Incorrect email or password"}),
    ]

    result = await F24APIClient().login("user@example.com", "password")

    assert result.code == LoginResultCode.INVALID_CREDENTIALS


@pytest.mark.asyncio
async def test_blocked_login_asks_to_wait_a_day(session):
    error = "Login blocked for 1 hour."
    session.post.return_value = _response(
        {"blocked": True, "error": error, "title": "Incorrect email or password"}
    )

    result = await F24APIClient().login("user@example.com", "password")

    assert result.code == LoginResultCode.BLOCKED
    assert result.message == error
    assert result.details == {"wait": 24 * 60 * 60}
    session.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_other_errors_keep_their_message(session):
    session.post.return_value = _response(
        {"blocked": False, "error": "Use the SMS login"}
    )

    result = await F24APIClient().login("user@example.com", "password")

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
    assert result.message == "Use the SMS login"


@pytest.mark.asyncio
async def test_login_asks_for_english(session):
    session.post.side_effect = [
        _response(LOGGED),
        _response(USERS),
        _response(LOGGED),
    ]

    result = await F24APIClient().login("user@example.com", "password")

    assert result.code == LoginResultCode.CREATED
    assert session.headers["Accept-Language"] == "en"
    assert "site_lang=en" in session.post.await_args_list[0].args[0]


@pytest.mark.asyncio
async def test_currency_pairs_are_only_cached_when_received(session):
    pairs = {"tickers": {"EUR/USD": "EUR/USD"}}
    session.post.side_effect = [
        _response({"error": "Unexpected request content type", "code": 5}),
        _response(pairs),
    ]
    client = F24APIClient()
    client._session = session

    assert "error" in await client.get_allowed_currency_pairs()
    assert await client.get_allowed_currency_pairs() == pairs
    assert await client.get_allowed_currency_pairs() == pairs
    assert session.post.await_count == 2
