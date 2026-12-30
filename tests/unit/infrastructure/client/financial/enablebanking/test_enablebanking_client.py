import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from domain.exception.exceptions import (
    ExternalProviderAppNotLinked,
    ExternalProviderRedirectNotAllowed,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from infrastructure.client.financial.enablebanking.enablebanking_client import (
    EnableBankingClient,
)


@pytest.fixture
def rsa_private_key_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


class FakeResponse:
    def __init__(self, *, ok=True, status=200, json_data=None, text_data=""):
        self.ok = ok
        self.status = status
        self._json = json_data if json_data is not None else {}
        self._text = text_data

    async def json(self):
        return self._json

    async def text(self):
        return self._text

    def raise_for_status(self):
        if not self.ok:
            raise httpx.HTTPStatusError(
                "error",
                request=httpx.Request("GET", "https://api.enablebanking.com"),
                response=httpx.Response(self.status),
            )


def _make_client(response: FakeResponse, pem: str) -> EnableBankingClient:
    client = EnableBankingClient()
    client._application_id = "app-123"
    client._private_key = pem
    client._session = MagicMock()
    client._session.request = AsyncMock(return_value=response)
    return client


class TestBuildJwt:
    def test_jwt_header_and_claims(self, rsa_private_key_pem):
        client = EnableBankingClient()
        client._application_id = "app-123"
        client._private_key = rsa_private_key_pem

        token = client._build_jwt()

        header = jwt.get_unverified_header(token)
        assert header["kid"] == "app-123"
        assert header["alg"] == "RS256"

        public_key = serialization.load_pem_private_key(
            rsa_private_key_pem.encode(), password=None
        ).public_key()
        decoded = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience="api.enablebanking.com",
        )
        assert decoded["iss"] == "enablebanking.com"
        assert decoded["aud"] == "api.enablebanking.com"
        assert decoded["exp"] > decoded["iat"]

    def test_invalid_private_key_raises_invalid_private_key(self):
        client = EnableBankingClient()
        client._application_id = "app-123"
        client._private_key = "not-a-valid-private-key"

        with pytest.raises(IntegrationSetupError) as exc:
            client._build_jwt()
        assert exc.value.code == IntegrationSetupErrorCode.INVALID_PRIVATE_KEY


class TestSetup:
    @pytest.mark.asyncio
    async def test_setup_success(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(json_data={"name": "My App"}), rsa_private_key_pem
        )
        client._application_id = None
        client._private_key = None

        await client.setup(
            {"application_id": "app-123", "private_key": rsa_private_key_pem}
        )

        assert client._application_id == "app-123"
        assert client._private_key == rsa_private_key_pem

    @pytest.mark.asyncio
    async def test_setup_missing_credentials(self, rsa_private_key_pem):
        client = EnableBankingClient()
        with pytest.raises(IntegrationSetupError) as exc:
            await client.setup({"application_id": "app-123"})
        assert exc.value.code == IntegrationSetupErrorCode.INVALID_CREDENTIALS

    @pytest.mark.asyncio
    async def test_setup_invalid_credentials(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(ok=False, status=401, text_data="unauthorized"),
            rsa_private_key_pem,
        )
        client._application_id = None
        client._private_key = None

        with pytest.raises(IntegrationSetupError) as exc:
            await client.setup(
                {"application_id": "app-123", "private_key": rsa_private_key_pem}
            )
        assert exc.value.code == IntegrationSetupErrorCode.INVALID_CREDENTIALS

    @staticmethod
    async def _setup_with(application: dict, pem: str) -> EnableBankingClient:
        client = _make_client(FakeResponse(json_data=application), pem)
        await client.setup({"application_id": "app-123", "private_key": pem})
        return client

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "redirect_urls",
        [
            ["https://finanze.me/eb/v1/entity/callback/"],
            ["https://finanze.me/eb/v1/entity/callback"],
            ["https://example.com", " HTTPS://Finanze.me/eb/v1/entity/callback/ "],
            None,
            "https://finanze.me",
        ],
    )
    async def test_setup_accepts_an_application_that_can_return_to_finanze(
        self, rsa_private_key_pem, redirect_urls
    ):
        await self._setup_with({"redirect_urls": redirect_urls}, rsa_private_key_pem)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "redirect_urls",
        [
            [],
            [None],
            ["https://finanze.me/"],
            ["https://finanze.me/eb/v1/entity/callback/other"],
            ["https://example.com/eb/v1/entity/callback/"],
        ],
    )
    async def test_setup_rejects_an_application_without_the_redirect_url(
        self, rsa_private_key_pem, redirect_urls
    ):
        with pytest.raises(IntegrationSetupError) as exc:
            await self._setup_with(
                {"redirect_urls": redirect_urls}, rsa_private_key_pem
            )
        assert exc.value.code == IntegrationSetupErrorCode.REDIRECT_URL_NOT_ALLOWED

    @pytest.mark.asyncio
    async def test_setup_accepts_an_application_that_is_not_active_yet(
        self, rsa_private_key_pem
    ):
        # The guide saves the credentials before activating the application.
        await self._setup_with(
            {"redirect_urls": [EnableBankingClient.REDIRECT_URL], "active": False},
            rsa_private_key_pem,
        )

    @pytest.mark.asyncio
    async def test_authenticate_does_not_look_at_the_redirect_url(
        self, rsa_private_key_pem
    ):
        client = _make_client(
            FakeResponse(json_data={"redirect_urls": []}), rsa_private_key_pem
        )

        await client.authenticate(
            {"application_id": "app-123", "private_key": rsa_private_key_pem}
        )


class TestStartAuth:
    @staticmethod
    async def _start(response: FakeResponse, pem: str):
        return await _make_client(response, pem).start_auth(
            aspsp_name="Bank",
            aspsp_country="ES",
            state="state",
            valid_until="2030-01-01T00:00:00Z",
        )

    @pytest.mark.asyncio
    async def test_rejected_redirect_url_has_its_own_error(self, rsa_private_key_pem):
        body = {
            "code": 400,
            "message": "Redirect URI not allowed",
            "error": "REDIRECT_URI_NOT_ALLOWED",
        }
        with pytest.raises(ExternalProviderRedirectNotAllowed):
            await self._start(
                FakeResponse(ok=False, status=400, text_data=json.dumps(body)),
                rsa_private_key_pem,
            )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            '{"error": "ASPSP_ERROR", "message": "REDIRECT_URI_NOT_ALLOWED"}',
            '{"error": null}',
            '["REDIRECT_URI_NOT_ALLOWED"]',
            "<html>Bad gateway</html>",
            "",
        ],
    )
    async def test_any_other_rejection_stays_an_http_error(
        self, rsa_private_key_pem, body
    ):
        with pytest.raises(httpx.HTTPStatusError):
            await self._start(
                FakeResponse(ok=False, status=400, text_data=body), rsa_private_key_pem
            )


class TestRequests:
    @pytest.mark.asyncio
    async def test_get_aspsps_uses_cache(self, rsa_private_key_pem):
        aspsps = [{"name": "Bank", "country": "ES"}]
        client = _make_client(
            FakeResponse(json_data={"aspsps": aspsps}), rsa_private_key_pem
        )

        first = await client.get_aspsps("ES")
        second = await client.get_aspsps("ES")

        assert first == second == aspsps
        assert client._session.request.call_count == 1

    @pytest.mark.asyncio
    async def test_get_aspsps_forbidden_raises_provider_app_not_linked(
        self, rsa_private_key_pem
    ):
        client = _make_client(
            FakeResponse(ok=False, status=403, text_data="forbidden"),
            rsa_private_key_pem,
        )

        with pytest.raises(ExternalProviderAppNotLinked):
            await client.get_aspsps("ES")

    @pytest.mark.asyncio
    async def test_start_auth_body(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(json_data={"url": "https://x", "authorization_id": "auth-1"}),
            rsa_private_key_pem,
        )

        result = await client.start_auth(
            "Bank", "ES", "state-1", "2024-01-01T00:00:00+00:00"
        )

        assert result == {"url": "https://x", "authorization_id": "auth-1"}
        call = client._session.request.call_args
        assert call.args[0] == "POST"
        assert call.args[1].endswith("/auth")
        body = call.kwargs["json"]
        assert body["redirect_url"] == EnableBankingClient.REDIRECT_URL
        assert body["aspsp"] == {"name": "Bank", "country": "ES"}
        assert body["state"] == "state-1"
        assert body["access"] == {
            "valid_until": "2024-01-01T00:00:00+00:00",
            "balances": True,
            "transactions": True,
        }
        assert body["psu_type"] == "personal"

    @pytest.mark.asyncio
    async def test_start_auth_sends_requested_psu_type(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(json_data={"url": "https://x", "authorization_id": "auth-1"}),
            rsa_private_key_pem,
        )

        await client.start_auth(
            "Bank", "ES", "state-1", "2024-01-01T00:00:00+00:00", psu_type="business"
        )

        body = client._session.request.call_args.kwargs["json"]
        assert body["psu_type"] == "business"

    @pytest.mark.asyncio
    async def test_get_account_transactions_requests_booked_page(
        self, rsa_private_key_pem
    ):
        client = _make_client(
            FakeResponse(json_data={"transactions": [], "continuation_key": None}),
            rsa_private_key_pem,
        )

        await client.get_account_transactions("acc-1", "2024-01-01", "next-key")

        call = client._session.request.call_args
        assert call.args[0] == "GET"
        assert call.args[1].endswith("/accounts/acc-1/transactions")
        assert call.kwargs["params"] == {
            "date_from": "2024-01-01",
            "transaction_status": "BOOK",
            "continuation_key": "next-key",
        }

    @pytest.mark.asyncio
    async def test_create_session(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(json_data={"session_id": "sess-1", "accounts": []}),
            rsa_private_key_pem,
        )

        result = await client.create_session("code-1")

        assert result["session_id"] == "sess-1"
        call = client._session.request.call_args
        assert call.args[0] == "POST"
        assert call.args[1].endswith("/sessions")
        assert call.kwargs["json"] == {"code": "code-1"}

    @pytest.mark.asyncio
    async def test_too_many_requests(self, rsa_private_key_pem):
        client = _make_client(
            FakeResponse(ok=False, status=429, text_data="rate limit"),
            rsa_private_key_pem,
        )

        with pytest.raises(TooManyRequests):
            await client.get_account_balances("acc-1")
