import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from domain.entity_login import (
    EntitySession,
    LoginConfirmationType,
    LoginOptions,
    LoginResultCode,
    TwoFactor,
)
from infrastructure.client.entity.financial.degiro import degiro_client
from infrastructure.client.entity.financial.degiro.degiro_client import DegiroClient
from infrastructure.client.http.http_session import HttpSession

SESSION_ID = "SESSION.prod"
INT_ACCOUNT = 12345678
LOGIN = "/login/secure/login"
REMEMBER = "/login/secure/remember-me"
CLIENT = "/pa/secure/client"
LOGGED = (200, {"sessionId": SESSION_ID, "status": 0, "statusText": "success"})
DETAILS = (200, {"data": {"intAccount": INT_ACCOUNT}})
EXPIRED = (401, {"errors": [{"text": "Request not authorized"}]})
PENDING = (400, {"status": 3, "statusText": "badCredentials"})
NEEDS_APPROVAL = (
    202,
    {"status": 12, "statusText": "inAppTOTPNeeded", "inAppToken": "T"},
)


class FakeDegiro:
    def __init__(self):
        self.answers: dict[str, list] = {}
        self.requests: list[httpx.Request] = []

    def on(self, path, *answers):
        self.answers[path] = list(answers)
        return self

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        pending = self.answers[request.url.path]
        answer = pending.pop(0) if len(pending) > 1 else pending[0]
        if isinstance(answer, Exception):
            raise answer
        status, body, *cookies = answer
        headers = [("set-cookie", cookie) for cookie in cookies]
        if isinstance(body, str):
            return httpx.Response(status, text=body, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    def paths(self):
        return [request.url.path for request in self.requests]

    def body(self, index):
        return json.loads(self.requests[index].content)


@pytest.fixture
def degiro(monkeypatch):
    fake = FakeDegiro()
    monkeypatch.setattr(
        degiro_client,
        "new_http_session",
        lambda **_: HttpSession(httpx.AsyncClient(transport=httpx.MockTransport(fake))),
    )
    monkeypatch.setattr(DegiroClient, "IN_APP_POLL_INTERVAL", 0.001)
    return fake


def _session(**payload):
    payload = payload or {"session_id": SESSION_ID, "int_account": INT_ACCOUNT}
    return EntitySession(
        creation=datetime.now(timezone.utc), expiration=None, payload=payload
    )


def _tokens(token="TOKEN", days=30):
    ttl = datetime.now(timezone.utc) + timedelta(days=days)
    return [{"token": token, "ttl": ttl.isoformat(timespec="seconds")}]


def _device(days=30):
    return {
        "user_tokens": _tokens(days=days),
        "cookies": {"deviceUUID": "UUID", "deviceToken": "DEVICE"},
    }


def _session_with(device):
    return _session(session_id=SESSION_ID, int_account=INT_ACCOUNT, device=device)


async def _login(client=None, two_factor=None, session=None, **options):
    return await (client or DegiroClient()).login(
        " User@Example.com ",
        "secret",
        LoginOptions(**options),
        two_factor=two_factor,
        session=session,
    )


@pytest.mark.asyncio
async def test_login_stores_the_session_without_the_credentials(degiro):
    degiro.on(LOGIN, LOGGED).on(CLIENT, DETAILS)

    result = await _login()

    assert result.code == LoginResultCode.CREATED
    assert result.session.payload == {
        "session_id": SESSION_ID,
        "int_account": INT_ACCOUNT,
    }
    assert degiro.body(0)["username"] == "user@example.com"
    assert degiro.body(0)["password"] == "secret"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,body,code",
    [
        (400, {"status": 3}, LoginResultCode.INVALID_CREDENTIALS),
        (
            400,
            {"statusText": "badCredentials", "loginFailures": 1},
            LoginResultCode.INVALID_CREDENTIALS,
        ),
        (
            400,
            {"status": 3, "captchaRequired": True},
            LoginResultCode.UNEXPECTED_ERROR,
        ),
        (400, {"statusText": "accountBlocked"}, LoginResultCode.BLOCKED),
        (400, {"statusText": "smsNeeded"}, LoginResultCode.UNEXPECTED_ERROR),
        (
            412,
            {"statusText": "jointAccountPersonNeeded", "persons": []},
            LoginResultCode.UNEXPECTED_ERROR,
        ),
        (405, "<html>maintenance</html>", LoginResultCode.CURRENTLY_UNAVAILABLE),
        (502, "<html>Bad Gateway</html>", LoginResultCode.UNEXPECTED_ERROR),
        (400, [], LoginResultCode.UNEXPECTED_ERROR),
        (200, {"status": 0}, LoginResultCode.UNEXPECTED_ERROR),
    ],
)
async def test_refused_login(degiro, status, body, code):
    degiro.on(LOGIN, (status, body))

    result = await _login()

    assert result.code == code
    assert degiro.paths() == [LOGIN]


@pytest.mark.asyncio
async def test_lockout_tells_how_long_to_wait(degiro):
    degiro.on(LOGIN, (400, {"status": 3, "remainingLockoutSeconds": 60}))

    result = await _login()

    assert result.code == LoginResultCode.COOLDOWN
    assert result.details == {"wait": 60}


@pytest.mark.asyncio
async def test_authenticator_code_keeps_its_leading_zero(degiro):
    degiro.on(LOGIN, (400, {"status": 6, "statusText": "totpNeeded"}))
    degiro.on(LOGIN + "/totp", LOGGED).on(CLIENT, DETAILS)

    requested = await _login()
    result = await _login(two_factor=TwoFactor(code="012345"))

    assert requested.code == LoginResultCode.CODE_REQUESTED
    assert requested.confirmation_type == LoginConfirmationType.AUTHENTICATOR
    assert requested.details == {"pinLength": 6}
    assert result.code == LoginResultCode.CREATED
    assert degiro.body(1)["oneTimePassword"] == "012345"


@pytest.mark.asyncio
async def test_wrong_authenticator_code(degiro):
    degiro.on(LOGIN + "/totp", PENDING)

    result = await _login(two_factor=TwoFactor(code="111111"))

    assert result.code == LoginResultCode.INVALID_CODE


@pytest.mark.asyncio
async def test_approval_in_the_app_survives_a_cut_request(degiro):
    degiro.on(LOGIN, NEEDS_APPROVAL)
    degiro.on(LOGIN + "/in-app", PENDING, httpx.NetworkError("lost"), PENDING, LOGGED)
    degiro.on(CLIENT, DETAILS)
    client = DegiroClient()

    requested = await _login(client)
    result = await _login(client, two_factor=TwoFactor(process_id="T"))

    assert requested.confirmation_type == LoginConfirmationType.IN_APP
    assert requested.process_id == "T"
    assert result.code == LoginResultCode.CREATED
    assert degiro.paths().count(LOGIN + "/in-app") == 4
    assert degiro.body(1)["inAppToken"] == "T"


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["inAppTOTPDeclined", "inAppTOTPInvalid"])
async def test_rejected_approval_stops_asking(degiro, outcome):
    degiro.on(LOGIN + "/in-app", PENDING, (400, {"statusText": outcome}))

    result = await _login(two_factor=TwoFactor(process_id="T"))

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
    assert len(degiro.requests) == 2


@pytest.mark.asyncio
async def test_approval_that_never_comes(degiro, monkeypatch):
    monkeypatch.setattr(DegiroClient, "IN_APP_TIMEOUT_SECONDS", 0.01)
    degiro.on(LOGIN + "/in-app", PENDING)

    result = await _login(two_factor=TwoFactor(process_id="T"))

    assert result.code == LoginResultCode.UNEXPECTED_ERROR
    assert "timed out" in result.message


@pytest.mark.asyncio
async def test_approval_cancelled_by_the_user(degiro, monkeypatch):
    monkeypatch.setattr(DegiroClient, "IN_APP_POLL_INTERVAL", 30)
    degiro.on(LOGIN + "/in-app", PENDING)
    client = DegiroClient()

    login = asyncio.create_task(_login(client, two_factor=TwoFactor(process_id="T")))
    while not degiro.requests:
        await asyncio.sleep(0)
    client.cancel_login()
    result = await asyncio.wait_for(login, timeout=1)

    assert "cancelled" in result.message


@pytest.mark.asyncio
async def test_live_session_is_resumed(degiro):
    degiro.on(CLIENT, DETAILS)

    result = await _login(session=_session())

    assert result.code == LoginResultCode.RESUMED
    assert degiro.paths() == [CLIENT]


@pytest.mark.asyncio
async def test_expired_session_logs_in_again(degiro):
    degiro.on(CLIENT, EXPIRED, DETAILS).on(LOGIN, LOGGED)

    result = await _login(session=_session())

    assert result.code == LoginResultCode.CREATED


@pytest.mark.asyncio
async def test_expired_session_does_not_log_in_during_automatic_refresh(degiro):
    degiro.on(CLIENT, EXPIRED)

    result = await _login(session=_session(), avoid_new_login=True)

    assert result.code == LoginResultCode.NOT_LOGGED
    assert degiro.paths() == [CLIENT]


@pytest.mark.asyncio
async def test_session_is_not_reused_when_a_new_one_is_forced(degiro):
    degiro.on(LOGIN, LOGGED).on(CLIENT, DETAILS)

    result = await _login(session=_session(), force_new_session=True)

    assert result.code == LoginResultCode.CREATED
    assert degiro.paths() == [LOGIN, CLIENT]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 500])
async def test_failed_request_raises_without_leaking_the_session(degiro, status):
    update = f"/trading/secure/v5/update/{INT_ACCOUNT};jsessionid={SESSION_ID}"
    degiro.on(CLIENT, DETAILS).on(update, (status, {}))
    client = DegiroClient()
    await _login(client, session=_session())

    with pytest.raises(ConnectionError) as error:
        await client.get_portfolio()

    assert str(status) in str(error.value)
    assert SESSION_ID not in str(error.value)


@pytest.mark.asyncio
async def test_logs_have_neither_the_session_nor_the_account(degiro, caplog):
    update = f"/trading/secure/v5/update/{INT_ACCOUNT};jsessionid={SESSION_ID}"
    degiro.on(CLIENT, DETAILS).on(update, (201, {"portfolio": {}}))
    client = DegiroClient()

    with caplog.at_level("INFO"):
        await _login(client, session=_session())
        await client.get_portfolio()

    assert "trader.degiro.nl/trading/secure/v5/update/" in caplog.text
    assert SESSION_ID not in caplog.text
    assert str(INT_ACCOUNT) not in caplog.text


@pytest.mark.asyncio
async def test_data_requests(degiro):
    history = "/portfolio-reports/secure/v4/transactions"
    overview = "/portfolio-reports/secure/v6/accountoverview"
    products = "/product_search/secure/v5/products/info"
    degiro.on(CLIENT, DETAILS)
    degiro.on(history, (200, {"data": [{"id": 1}]}))
    degiro.on(overview, (200, {"data": {"cashMovements": [{"id": 2}]}}))
    degiro.on(products, (200, {"data": {"331868": {"isin": "US0378331005"}}}))
    client = DegiroClient()
    await _login(client, session=_session())
    period = (date(2026, 1, 2), date(2027, 1, 2))

    assert await client.get_transactions_history(*period) == [{"id": 1}]
    assert await client.get_account_overview(*period) == [{"id": 2}]
    assert "331868" in (await client.get_products_info([331868]))["data"]
    assert await client.get_products_info([]) == {}

    query = degiro.requests[1].url.params
    assert query["fromDate"] == "02/01/2026"
    assert query["toDate"] == "02/01/2027"
    assert query["intAccount"] == str(INT_ACCOUNT)
    assert query["sessionId"] == SESSION_ID
    assert degiro.body(3) == [331868]


@pytest.mark.asyncio
async def test_device_is_remembered_once_the_login_is_approved(degiro):
    tokens = _tokens()
    degiro.on(
        LOGIN + "/in-app",
        (*LOGGED, "deviceUUID=UUID; Path=/login; Secure", "other=1; Path=/"),
    )
    degiro.on(CLIENT, DETAILS)
    degiro.on(
        REMEMBER,
        (
            200,
            {"data": {"userTokens": tokens}},
            "deviceToken=DEVICE; Path=/login; Secure; HttpOnly",
        ),
    )

    result = await _login(two_factor=TwoFactor(process_id="T"), remember_device=True)

    assert result.code == LoginResultCode.CREATED
    assert result.session.payload["device"] == {
        "user_tokens": tokens,
        "cookies": {"deviceUUID": "UUID", "deviceToken": "DEVICE"},
    }
    assert "deviceUUID=UUID" in degiro.requests[-1].headers["cookie"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [
        (500, {}),
        (200, {"data": None}),
        (200, {"data": {"userTokens": []}}),
        (200, "<html>"),
        httpx.ConnectError("lost"),
    ],
)
async def test_login_goes_on_when_the_device_is_not_remembered(degiro, answer):
    degiro.on(LOGIN, LOGGED).on(CLIENT, DETAILS).on(REMEMBER, answer)

    result = await _login(remember_device=True)

    assert result.code == LoginResultCode.CREATED
    assert result.session.payload["device"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("avoid_new_login", [False, True])
async def test_remembered_device_logs_in_again_without_approval(
    degiro, avoid_new_login
):
    device, renewed = _device(), _tokens("RENEWED")
    degiro.on(CLIENT, EXPIRED, DETAILS)
    degiro.on(
        LOGIN,
        (
            200,
            {"sessionId": SESSION_ID, "userTokens": renewed},
            "deviceUUID=UUID; Path=/login; Secure; HttpOnly",
            "deviceToken=RENEWED; Path=/login; Secure; HttpOnly",
        ),
    )

    result = await _login(
        session=_session_with(device), avoid_new_login=avoid_new_login
    )

    assert result.code == LoginResultCode.CREATED
    assert result.session.payload["device"] == {
        "user_tokens": renewed,
        "cookies": {"deviceUUID": "UUID", "deviceToken": "RENEWED"},
    }
    assert degiro.paths() == [CLIENT, LOGIN, CLIENT]
    assert degiro.body(1)["deviceId"] == "UUID"
    assert degiro.body(1)["userTokens"] == device["user_tokens"]
    assert "deviceToken=DEVICE" in degiro.requests[1].headers["cookie"]


@pytest.mark.asyncio
@pytest.mark.parametrize("device", [_device(days=-1), None])
async def test_automatic_refresh_does_not_ask_for_approval(degiro, device):
    degiro.on(CLIENT, EXPIRED)

    result = await _login(session=_session_with(device), avoid_new_login=True)

    assert result.code == LoginResultCode.NOT_LOGGED
    assert degiro.paths() == [CLIENT]


@pytest.mark.asyncio
async def test_forgotten_device_stops_the_automatic_refresh(degiro):
    degiro.on(CLIENT, EXPIRED).on(LOGIN, NEEDS_APPROVAL)

    result = await _login(session=_session_with(_device()), avoid_new_login=True)

    assert result.code == LoginResultCode.NOT_LOGGED


@pytest.mark.asyncio
async def test_expired_device_is_remembered_again_after_a_new_approval(degiro):
    session = _session_with(_device(days=-1))
    renewed = _tokens("RENEWED")
    degiro.on(CLIENT, EXPIRED, DETAILS).on(LOGIN, NEEDS_APPROVAL)
    degiro.on(LOGIN + "/in-app", LOGGED)
    degiro.on(REMEMBER, (200, {"data": {"userTokens": renewed}}))

    requested = await _login(session=session)
    result = await _login(session=session, two_factor=TwoFactor(process_id="T"))

    assert requested.code == LoginResultCode.CODE_REQUESTED
    assert "userTokens" not in degiro.body(1)
    assert result.session.payload["device"]["user_tokens"] == renewed
