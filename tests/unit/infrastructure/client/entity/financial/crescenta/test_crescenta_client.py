import base64
import hashlib
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from dateutil.tz import tzlocal

from domain.entity_login import EntityLoginParams, LoginOptions, LoginResultCode
from domain.public_keychain import PublicKeychain, PublicKeyEntry
from infrastructure.client.entity.financial.crescenta.crescenta_fetcher import (
    CrescentaFetcher,
)

ENCODED_TEST_A = "YzcmMDc8ImMXBrmuJcc"
ENCODED_ANOTHER = "VhcYGQIeEwQTDhcbBhoTVpijBUUKiUzD"


def _keychain(value: str) -> PublicKeychain:
    key = hashlib.shake_128(b"CRESCENTA_SECRET").hexdigest(8)
    return PublicKeychain(
        {key: PublicKeyEntry(key, value, 1, 1, datetime.now(tzlocal()))}
    )


def _params(keychain: PublicKeychain) -> EntityLoginParams:
    return EntityLoginParams(
        credentials={"user": "user@example.com", "password": "pass"},
        two_factor=None,
        options=LoginOptions(),
        keychain=keychain,
    )


def _response(status: int, body: dict) -> MagicMock:
    response = MagicMock(status=status, ok=status < 400)
    response.text = AsyncMock(return_value=str(body))
    response.json = AsyncMock(return_value=body)
    return response


@pytest.fixture
def session():
    session = MagicMock()
    session.request = AsyncMock(return_value=_response(200, {"access_token": "token"}))
    with patch(
        "infrastructure.client.entity.financial.crescenta.crescenta_client.get_http_session",
        return_value=session,
    ):
        yield session


def _sent_authorization(session) -> str:
    header = session.request.call_args.kwargs["headers"]["Authorization"]
    return base64.b64decode(header.removeprefix("Basic ")).decode()


@pytest.mark.asyncio
async def test_login_uses_the_secret_of_the_keychain(session):
    result = await CrescentaFetcher().login(_params(_keychain(ENCODED_TEST_A)))

    assert result.code == LoginResultCode.CREATED
    assert _sent_authorization(session) == "app:TEST_A"


@pytest.mark.asyncio
async def test_login_picks_up_a_changed_secret(session):
    fetcher = CrescentaFetcher()

    await fetcher.login(_params(_keychain(ENCODED_TEST_A)))
    await fetcher.login(_params(_keychain(ENCODED_ANOTHER)))

    assert _sent_authorization(session) == "app:ANOTHEREXAMPLE"


@pytest.mark.asyncio
async def test_login_without_the_secret_does_not_blame_the_credentials(session):
    result = await CrescentaFetcher().login(_params(PublicKeychain({})))

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
    session.request.assert_not_called()


@pytest.mark.asyncio
async def test_rejected_login_is_invalid_credentials(session):
    session.request.return_value = _response(401, {"error": "unauthorized"})

    result = await CrescentaFetcher().login(_params(_keychain(ENCODED_TEST_A)))

    assert result.code == LoginResultCode.INVALID_CREDENTIALS
