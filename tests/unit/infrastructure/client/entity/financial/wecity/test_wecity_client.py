import logging
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from domain.entity_login import LoginOptions, LoginResultCode
from infrastructure.client.entity.financial.wecity.wecity_client import WecityAPIClient
from infrastructure.client.http.http_response import HttpResponse

USER = "user@example.com"
PASSWORD = "s3cret-password"
CODE = "123456"


async def _login(response, **kwargs):
    session = MagicMock(headers={})
    session.request = AsyncMock(return_value=HttpResponse(response))
    with patch(
        "infrastructure.client.entity.financial.wecity.wecity_client.new_http_session",
        return_value=session,
    ):
        return await WecityAPIClient().login(USER, PASSWORD, LoginOptions(), **kwargs)


def _error(status, message):
    return httpx.Response(
        status, json={"result": "ERROR", "return": None, "msg": message}
    )


class TestSubmitCode:
    @pytest.mark.asyncio
    async def test_unprocessable_code_is_an_invalid_code(self):
        result = await _login(_error(422, "Wrong code"), process_id="p", code=CODE)

        assert result.code == LoginResultCode.INVALID_CODE

    @pytest.mark.asyncio
    async def test_code_requested_again_is_an_invalid_code(self):
        response = httpx.Response(200, json={"return": {"2factor": "Check 2FA"}})

        result = await _login(response, process_id="p", code=CODE)

        assert result.code == LoginResultCode.INVALID_CODE

    @pytest.mark.asyncio
    async def test_other_failures_are_not_blamed_on_the_code(self):
        result = await _login(_error(500, "Down"), process_id="p", code=CODE)

        assert result.code == LoginResultCode.UNEXPECTED_ERROR

    @pytest.mark.asyncio
    async def test_accepted_code_creates_the_session(self):
        response = httpx.Response(
            200,
            json={
                "return": {
                    "token": "token",
                    "sess_time": 1766620000,
                    "sess_expire": 1766800000,
                }
            },
        )

        result = await _login(response, process_id="p", code=CODE)

        assert result.code == LoginResultCode.CREATED
        assert result.session.payload == {"token": "token"}


class TestRequestCode:
    @pytest.mark.asyncio
    async def test_unprocessable_credentials_are_not_an_invalid_code(self):
        result = await _login(_error(422, "Wrong request"))

        assert result.code == LoginResultCode.UNEXPECTED_ERROR


class TestFailureLog:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kwargs", [{}, {"process_id": "p", "code": CODE}])
    async def test_has_status_and_reason_but_no_credentials(self, caplog, kwargs):
        response = httpx.Response(
            422,
            json={
                "result": "ERROR",
                "msg": "Code expired",
                "input": {"username": USER, "password": PASSWORD, "2facode": CODE},
            },
        )

        with caplog.at_level(logging.DEBUG):
            await _login(response, **kwargs)

        assert "422" in caplog.text
        assert "Code expired" in caplog.text
        for secret in (USER, PASSWORD, CODE):
            assert secret not in caplog.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("body", ["<html>Bad gateway</html>", "[]", "{}", ""])
    async def test_unexpected_body_does_not_break_the_login(self, caplog, body):
        result = await _login(httpx.Response(502, text=body), process_id="p", code=CODE)

        assert result.code == LoginResultCode.UNEXPECTED_ERROR
        assert "502" in caplog.text
