from unittest.mock import AsyncMock, patch

import httpx
import pytest

from domain.entity_login import LoginOptions, LoginResultCode
from infrastructure.client.entity.financial.sego.sego_client import SegoAPIClient
from infrastructure.client.http.http_response import HttpResponse

LOGIN_PATH = "/core/v1/Login/Inversor"


def _response(status: int, body: dict) -> HttpResponse:
    request = httpx.Request("POST", SegoAPIClient.BASE_URL + LOGIN_PATH)
    return HttpResponse(httpx.Response(status, json=body, request=request))


def _client(response: HttpResponse) -> SegoAPIClient:
    with patch(
        "infrastructure.client.entity.financial.sego.sego_client.get_http_session"
    ):
        client = SegoAPIClient()
    client._post_request = AsyncMock(return_value=response)
    return client


def _expected_body(code):
    return {
        "codigoTFA": code,
        "isCodigoEnviado": code is not None,
        "isCodigoVerificado": False,
        "waitingTime": None,
        "email": "user@example.com",
        "password": "secret",
    }


@pytest.mark.asyncio
async def test_login_without_code_requests_code():
    client = _client(
        _response(
            200, {"token": None, "isCodigoEnviado": True, "isCodigoVerificado": False}
        )
    )

    result = await client.login("user@example.com", "secret", LoginOptions())

    assert result.code == LoginResultCode.CODE_REQUESTED
    client._post_request.assert_awaited_once_with(
        LOGIN_PATH, body=_expected_body(None), raw=True
    )


@pytest.mark.asyncio
async def test_login_with_code_sends_tfa_code_and_creates_session():
    client = _client(
        _response(
            200,
            {
                "token": "jwt-token",
                "expirationDate": "2026-12-10T18:33:21.093486+00:00",
                "isCodigoEnviado": False,
                "isCodigoVerificado": True,
            },
        )
    )

    result = await client.login(
        "user@example.com", "secret", LoginOptions(), code="123456"
    )

    assert result.code == LoginResultCode.CREATED
    assert result.session.payload == {"token": "jwt-token"}
    assert result.session.expiration.isoformat() == "2026-12-10T18:33:21.093486+00:00"
    assert client._headers["Authorization"] == "Bearer jwt-token"
    client._post_request.assert_awaited_once_with(
        LOGIN_PATH, body=_expected_body("123456"), raw=True
    )


@pytest.mark.asyncio
async def test_login_with_invalid_code():
    client = _client(_response(400, {"status": 400, "detail": "TFA002"}))

    result = await client.login(
        "user@example.com", "secret", LoginOptions(), code="000000"
    )

    assert result.code == LoginResultCode.INVALID_CODE


@pytest.mark.asyncio
async def test_login_with_invalid_credentials():
    client = _client(_response(400, {"status": 400, "detail": "LOGIN001"}))

    result = await client.login("user@example.com", "secret", LoginOptions())

    assert result.code == LoginResultCode.INVALID_CREDENTIALS


@pytest.mark.asyncio
async def test_login_avoiding_new_login_does_not_request_code():
    client = _client(_response(200, {}))

    result = await client.login(
        "user@example.com", "secret", LoginOptions(avoid_new_login=True)
    )

    assert result.code == LoginResultCode.NOT_LOGGED
    client._post_request.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_without_token_is_unexpected_error():
    client = _client(_response(200, {"isCodigoEnviado": False}))

    result = await client.login(
        "user@example.com", "secret", LoginOptions(), code="123456"
    )

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
