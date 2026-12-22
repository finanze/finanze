import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.entity_login import (
    ChallengeType,
    LoginConfirmationType,
    LoginOptions,
    LoginResultCode,
)
from domain.exception.exceptions import EntityAccessBlocked
from infrastructure.client.entity.financial.myinvestor.v2.myinvestor_client import (
    MyInvestorAPIV2Client,
)

SIGNATURE_REQUEST_ID = "2625a7cd-0c61-456c-b1c1-4cf562cc280e"
SIGNATURE_ID = "V98mXi53AL"
OTP_ID = "VBOTHBLW"


class FakeResponse:
    def __init__(self, *, status=200, json_data=None):
        self.status = status
        self.ok = 200 <= status < 400
        self._json = json_data if json_data is not None else {}

    async def json(self):
        return self._json

    async def text(self):
        return ""


def _token_payload():
    return {
        "payload": {
            "data": {
                "accessToken": "access",
                "refreshToken": "refresh",
                "refreshExpiresIn": 1800,
            }
        }
    }


def _pending_sms_payload(signature_request_id=SIGNATURE_REQUEST_ID):
    return {
        "payload": {
            "data": {
                "signatureRequestId": signature_request_id,
                "status": "PENDING",
                "pendingSignatureMethods": [["OTP_SMS", "OTP_PUSH"]],
            }
        },
        "status": {"code": "ACCEPTED"},
    }


def _sms_sent_payload():
    return {
        "payload": {
            "data": {
                "type": "OTP",
                "signatureId": SIGNATURE_ID,
                "method": "OTP_SMS",
                "channel": "SMS",
                "destination": "******447",
            }
        }
    }


def _sms_complete_payload():
    return {
        "payload": {
            "data": {
                "signatureRequestId": SIGNATURE_REQUEST_ID,
                "operative": "LOGIN",
                "status": "COMPLETE",
                "pendingSignatureMethods": [],
            }
        }
    }


def _legacy_otp_payload():
    return {
        "payload": {
            "data": {
                "otpId": OTP_ID,
                "signatureRequestId": SIGNATURE_REQUEST_ID,
                "otpMedia": "SMS",
                "code": "PENDING_OTP",
            }
        }
    }


def _captcha_required():
    return FakeResponse(
        status=403,
        json_data={"status": {"code": "SECURITY_001", "message": "Captcha required"}},
    )


def _make_client(side_effect):
    client = MyInvestorAPIV2Client()
    client._post_request = AsyncMock(side_effect=side_effect)
    return client


async def _login(client, **kwargs):
    return await client.login(
        "71739020L",
        "secret",
        login_options=kwargs.pop("login_options", LoginOptions()),
        session=kwargs.pop("session", None),
        process_id=kwargs.pop("process_id", None),
        code=kwargs.pop("code", None),
        captcha_token=kwargs.pop("captcha_token", None),
        keychain=kwargs.pop("keychain", None),
    )


class TestMyInvestorLoginCaptcha:
    @pytest.mark.asyncio
    async def test_returns_recaptcha_challenge_on_security_001(self):
        client = _make_client([_captcha_required()])
        keychain = MagicMock()
        keychain.get.return_value.decode.return_value = "site-key"

        result = await _login(client, keychain=keychain)

        assert result.code == LoginResultCode.CODE_REQUESTED
        assert result.confirmation_type == LoginConfirmationType.CHALLENGE
        assert result.challenge_type == ChallengeType.RECAPTCHA
        assert result.process_id == "site-key"
        assert result.details["challenge_domain"] == "myinvestor.es"


class TestMyInvestorLoginSmsOtp:
    @pytest.mark.asyncio
    async def test_202_requests_sms_and_returns_process_id(self):
        client = _make_client(
            [
                FakeResponse(status=202, json_data=_pending_sms_payload()),
                FakeResponse(status=200, json_data=_sms_sent_payload()),
            ]
        )

        result = await _login(client, captcha_token="captcha")

        assert result.code == LoginResultCode.CODE_REQUESTED
        assert result.process_id == f"{SIGNATURE_REQUEST_ID}|{SIGNATURE_ID}"
        assert result.confirmation_type is None
        assert client._post_request.call_count == 2
        token_call, sms_call = client._post_request.call_args_list
        assert token_call.args[0] == "/login/api/v2/auth/token"
        assert token_call.kwargs["body"] == {
            "customerId": "71739020L",
            "password": "secret",
        }
        assert token_call.kwargs["headers"]["X-Recaptcha-Token"] == "captcha"
        assert token_call.kwargs["headers"]["X-Recaptcha-Action"] == "SECURITY_CHECK"
        assert (
            sms_call.args[0]
            == f"/signature/api/v3/public/signature/{SIGNATURE_REQUEST_ID}?method=OTP_SMS"
        )
        assert sms_call.kwargs["body"] is None

    @pytest.mark.asyncio
    async def test_avoid_new_login_skips_sms(self):
        client = _make_client(
            [FakeResponse(status=202, json_data=_pending_sms_payload())]
        )

        result = await _login(client, login_options=LoginOptions(avoid_new_login=True))

        assert result.code == LoginResultCode.NOT_LOGGED
        assert client._post_request.call_count == 1

    @pytest.mark.asyncio
    async def test_legacy_otp_id_still_supported(self):
        client = _make_client(
            [FakeResponse(status=202, json_data=_legacy_otp_payload())]
        )

        result = await _login(client)

        assert result.code == LoginResultCode.CODE_REQUESTED
        assert result.process_id == f"{OTP_ID}|{SIGNATURE_REQUEST_ID}"
        assert client._post_request.call_count == 1


class TestMyInvestorCompleteSmsOtp:
    @pytest.mark.asyncio
    async def test_validates_sms_then_requests_token(self):
        client = _make_client(
            [
                FakeResponse(status=200, json_data=_sms_complete_payload()),
                FakeResponse(status=200, json_data=_token_payload()),
            ]
        )
        client._device_id = "device-1"

        result = await _login(
            client,
            process_id=f"{SIGNATURE_REQUEST_ID}|{SIGNATURE_ID}",
            code="951677",
        )

        assert result.code == LoginResultCode.CREATED
        assert result.session.payload["device_id"] == "device-1"
        assert client._signature_complete is False
        validate_call, token_call = client._post_request.call_args_list
        assert (
            validate_call.args[0]
            == f"/signature/api/v3/public/signature/{SIGNATURE_REQUEST_ID}/validate/{SIGNATURE_ID}"
        )
        assert validate_call.kwargs["body"] == {"code": "951677"}
        assert token_call.args[0] == "/login/api/v2/auth/token"
        assert token_call.kwargs["body"] == {
            "customerId": "71739020L",
            "password": "secret",
        }

    @pytest.mark.asyncio
    async def test_invalid_sms_code(self):
        client = _make_client([FakeResponse(status=400)])

        result = await _login(
            client,
            process_id=f"{SIGNATURE_REQUEST_ID}|{SIGNATURE_ID}",
            code="000000",
        )

        assert result.code == LoginResultCode.INVALID_CODE
        assert client._signature_complete is False
        assert client._post_request.call_count == 1

    @pytest.mark.asyncio
    async def test_short_code_rejected_without_request(self):
        client = _make_client([])

        result = await _login(
            client,
            process_id=f"{SIGNATURE_REQUEST_ID}|{SIGNATURE_ID}",
            code="123",
        )

        assert result.code == LoginResultCode.INVALID_CODE
        client._post_request.assert_not_called()

    @pytest.mark.asyncio
    async def test_token_after_otp_can_request_captcha(self):
        client = _make_client(
            [
                FakeResponse(status=200, json_data=_sms_complete_payload()),
                _captcha_required(),
            ]
        )

        result = await _login(
            client,
            process_id=f"{SIGNATURE_REQUEST_ID}|{SIGNATURE_ID}",
            code="951677",
        )

        assert result.code == LoginResultCode.CODE_REQUESTED
        assert result.confirmation_type == LoginConfirmationType.CHALLENGE
        assert client._signature_complete is True

    @pytest.mark.asyncio
    async def test_post_otp_captcha_retry_requests_token_only(self):
        client = _make_client([FakeResponse(status=200, json_data=_token_payload())])
        client._signature_complete = True
        client._device_id = "device-1"

        result = await _login(client, captcha_token="fresh-captcha")

        assert result.code == LoginResultCode.CREATED
        assert result.session.payload["device_id"] == "device-1"
        assert client._signature_complete is False
        assert client._post_request.call_count == 1
        token_call = client._post_request.call_args
        assert token_call.args[0] == "/login/api/v2/auth/token"
        assert token_call.kwargs["headers"]["X-Recaptcha-Token"] == "fresh-captcha"

    @pytest.mark.asyncio
    async def test_legacy_otp_complete_sends_code_on_token(self):
        client = _make_client([FakeResponse(status=200, json_data=_token_payload())])

        result = await _login(
            client,
            process_id=f"{OTP_ID}|{SIGNATURE_REQUEST_ID}",
            code="123456",
        )

        assert result.code == LoginResultCode.CREATED
        token_call = client._post_request.call_args
        assert token_call.kwargs["body"] == {
            "customerId": "71739020L",
            "password": "secret",
            "otpId": OTP_ID,
            "signatureRequestId": SIGNATURE_REQUEST_ID,
            "code": "123456",
        }


class TestMyInvestorLoginDeviceId:
    @pytest.mark.asyncio
    async def test_reuses_device_id_across_captcha_retry(self):
        client = _make_client(
            [
                _captcha_required(),
                FakeResponse(status=202, json_data=_pending_sms_payload()),
                FakeResponse(status=200, json_data=_sms_sent_payload()),
            ]
        )

        first = await _login(client)
        device_id = client._device_id
        assert first.code == LoginResultCode.CODE_REQUESTED
        assert device_id

        second = await _login(client, captcha_token="captcha")
        assert second.code == LoginResultCode.CODE_REQUESTED
        assert client._device_id == device_id
        token_headers = client._post_request.call_args_list[1].kwargs["headers"]
        assert token_headers["x-device-id"] == device_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "version,account_id,expected_path",
    [
        (
            2,
            "cash-account",
            "/cperf-server/api/v2/cash-accounts/cash-account/flows?dateFrom=20261001&dateTo=20261024",
        ),
        (
            3,
            "cash-uuid",
            "/account/api/v3/account/cash-uuid/flows?dateFrom=2026-10-01&dateTo=2026-10-24",
        ),
    ],
)
async def test_account_movements_use_version_specific_dates(
    version, account_id, expected_path
):
    client = MyInvestorAPIV2Client()
    data = {"flowList": []}
    client._get_request = AsyncMock(return_value={"payload": {"data": data}})

    result = await client.get_account_movements(
        account_id, date(2026, 10, 1), date(2026, 10, 24), version=version
    )

    assert result == data
    client._get_request.assert_awaited_once_with(expected_path)


@pytest.mark.asyncio
async def test_signed_account_movements_send_signature_header():
    client = MyInvestorAPIV2Client()
    client._headers = {"Authorization": "Bearer access"}
    data = {"flowList": []}
    client._base_get_request = AsyncMock(return_value={"payload": {"data": data}})

    result = await client.get_account_movements(
        "cash-uuid",
        date(2026, 4, 25),
        date(2026, 8, 25),
        version=3,
        signature_id=SIGNATURE_REQUEST_ID,
    )

    assert result == data
    client._base_get_request.assert_awaited_once_with(
        "/account/api/v3/account/cash-uuid/flows?dateFrom=2026-04-25&dateTo=2026-08-25",
        client.BASE_URL,
        headers={
            "Authorization": "Bearer access",
            "x-signature-id": SIGNATURE_REQUEST_ID,
        },
    )


@pytest.mark.asyncio
async def test_inapp_signature_endpoints_unwrap_payload():
    client = MyInvestorAPIV2Client()
    started = {"type": "INAPP", "signatureId": SIGNATURE_ID}
    status = {"status": "COMPLETE", "pendingSignatureMethods": []}
    client._post_request = AsyncMock(return_value={"payload": {"data": started}})
    client._get_request = AsyncMock(return_value={"payload": {"data": status}})

    assert await client.start_inapp_signature(SIGNATURE_REQUEST_ID) == started
    assert await client.get_signature(SIGNATURE_REQUEST_ID) == status
    client._post_request.assert_awaited_once_with(
        f"/signature/api/v3/signature/{SIGNATURE_REQUEST_ID}?method=INAPP"
    )
    client._get_request.assert_awaited_once_with(
        f"/signature/api/v3/signature?signatureRequestId={SIGNATURE_REQUEST_ID}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "filters,expected_query",
    [
        ({"status": None}, "&type=ALL"),
        (
            {"status": "COMPLETE", "tx_type": "ON_DEMAND", "isin": "US0378331005"},
            "&type=ON_DEMAND&status=COMPLETE&isin=US0378331005",
        ),
    ],
)
async def test_stock_orders_use_broker_route(filters, expected_query):
    client = MyInvestorAPIV2Client()
    data = [{"id": "stock-order"}]
    client._get_request = AsyncMock(return_value={"payload": {"data": data}})

    result = await client.get_stock_orders(
        "securities-account", date(2026, 11, 8), date(2026, 11, 17), **filters
    )

    assert result == data
    client._get_request.assert_awaited_once_with(
        "/broker/v2/stock-orders?stockAccountId=securities-account"
        f"&dateFrom=2026-11-08&dateTo=2026-11-17{expected_query}"
    )


@pytest.mark.asyncio
async def test_stock_order_details_use_broker_route():
    client = MyInvestorAPIV2Client()
    data = {"instrumentIsin": "US0378331005", "executedShares": "2"}
    client._get_request = AsyncMock(return_value={"payload": {"data": data}})

    assert await client.get_stock_order_details("stock-order") == data
    client._get_request.assert_awaited_once_with("/broker/v2/stock-orders/stock-order")


@pytest.mark.asyncio
async def test_financial_events_unwrap_payload():
    client = MyInvestorAPIV2Client()
    data = [{"eventId": "paid-event", "eventType": "DE"}]
    client._get_request = AsyncMock(return_value={"payload": {"data": data}})

    assert await client.get_financial_events("securities-account") == data
    client._get_request.assert_awaited_once_with(
        "/broker/v2/financial-events?accountId=securities-account"
    )


@pytest.mark.asyncio
async def test_financial_event_details_unwrap_payload():
    client = MyInvestorAPIV2Client()
    data = {"eventType": "DE", "eventCurrency": "EUR"}
    client._get_request = AsyncMock(return_value={"payload": {"data": data}})

    assert (
        await client.get_financial_event_details("securities-account", "paid-event")
        == data
    )
    client._get_request.assert_awaited_once_with(
        "/broker/v2/financial-events/paid-event?accountId=securities-account"
    )


@pytest.mark.asyncio
async def test_cards_endpoints_use_cards_prefix():
    client = MyInvestorAPIV2Client()
    cards_data = [{"cardId": "36948", "accountId": "326832"}]
    totals_data = {"disposable": 6000.0, "limit": 6000.0, "consumedMonth": 0.0}
    client._get_request = AsyncMock(
        side_effect=[
            {"payload": {"data": cards_data}},
            {"payload": {"data": cards_data}},
            {"payload": {"data": totals_data}},
        ]
    )

    assert await client.get_cards() == cards_data
    assert await client.get_cards(account_id="326832") == cards_data
    assert await client.get_card_totals("36948") == totals_data

    assert [call.args[0] for call in client._get_request.await_args_list] == [
        "/cards/api/v1/cards",
        "/cards/api/v1/cards?accountId=326832",
        "/cards/api/v1/cards/36948/totals",
    ]


IMPERVA_BLOCK_BODY = (
    '<html style="height:100%"><body><iframe id="main-iframe" '
    'src="/_Incapsula_Resource?CWUDNSAI=23&edet=16">Request unsuccessful. '
    "Incapsula incident ID: 1-2</iframe></body></html>"
)


class RawResponse:
    def __init__(self, status, body):
        self.status = status
        self.ok = 200 <= status < 400
        self._body = body

    async def text(self):
        return self._body

    async def json(self):
        return json.loads(self._body)


def _client_with_responses(*responses):
    client = MyInvestorAPIV2Client()
    client._session = MagicMock()
    client._session.request = AsyncMock(side_effect=responses)
    return client


@pytest.mark.asyncio
async def test_login_blocked_by_imperva():
    client = _client_with_responses(RawResponse(403, IMPERVA_BLOCK_BODY))

    result = await _login(client)

    assert result.code == LoginResultCode.BLOCKED
    client._session.request.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("process_id", [f"{SIGNATURE_REQUEST_ID}|x", "otp|x"])
async def test_otp_blocked_by_imperva(process_id):
    client = _client_with_responses(RawResponse(403, IMPERVA_BLOCK_BODY))

    result = await _login(client, process_id=process_id, code="123456")

    assert result.code == LoginResultCode.BLOCKED


@pytest.mark.asyncio
async def test_captcha_forbidden_is_not_a_block():
    body = json.dumps({"status": {"code": "SECURITY_001", "message": "Captcha"}})
    client = _client_with_responses(RawResponse(403, body))

    result = await _login(client)

    assert result.code == LoginResultCode.CODE_REQUESTED
    assert result.challenge_type == ChallengeType.RECAPTCHA


@pytest.mark.asyncio
async def test_blocked_get_is_not_retried():
    client = _client_with_responses(RawResponse(403, IMPERVA_BLOCK_BODY))

    with pytest.raises(EntityAccessBlocked):
        await client.get_user()

    client._session.request.assert_awaited_once()
