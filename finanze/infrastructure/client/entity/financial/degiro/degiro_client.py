import asyncio
import logging
import re
import time
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from dateutil.tz import tzlocal

from domain.entity_login import (
    EntityLoginResult,
    EntitySession,
    LoginConfirmationType,
    LoginOptions,
    LoginResultCode,
    TwoFactor,
)
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.client.http.http_session import new_http_session

DATE_FORMAT = "%d/%m/%Y"
DEVICE_ID_COOKIE = "deviceUUID"
DEVICE_COOKIES = (DEVICE_ID_COOKIE, "deviceToken")
DEVICE_COOKIES_PATH = "/login"
MAINTENANCE_STATUS = 405

# DEGIRO tells the outcome of a login by name, and by number in "status"
_BAD_CREDENTIALS = ("badCredentials", 3)
_ACCOUNT_BLOCKED = ("accountBlocked", 4)
_TOTP_NEEDED = ("totpNeeded", 6)
_IN_APP_NEEDED = ("inAppTOTPNeeded", 12)
_IN_APP_DECLINED = "inAppTOTPDeclined"
_IN_APP_INVALID = "inAppTOTPInvalid"


def _is(body: dict, outcome: tuple[str, int]) -> bool:
    name, number = outcome
    return body.get("statusText") == name or body.get("status") == number


class _DegiroLogFilter(logging.Filter):
    """Takes the session and the account number out of the addresses httpx logs."""

    _PRIVATE = re.compile(r"((?:jsessionid|sessionId|intAccount)=|/update/)[^&;?\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if "trader.degiro.nl" in message:
            record.msg = self._PRIVATE.sub(r"\1[REDACTED]", message)
            record.args = ()
        return True


_LOG_FILTER = _DegiroLogFilter()


class DegiroClient:
    BASE_URL = "https://trader.degiro.nl"
    LOGIN_PATH = "/login/secure/login"
    REQUEST_TIMEOUT = 30.0
    TOTP_LENGTH = 6
    IN_APP_POLL_INTERVAL = 5
    IN_APP_TIMEOUT_SECONDS = 120

    def __init__(self) -> None:
        self._session = None
        self._session_id: str | None = None
        self._int_account: int | None = None
        self._remember = False
        self._log = logging.getLogger(__name__)
        logging.getLogger("httpx").addFilter(_LOG_FILTER)
        self._cancel_event: asyncio.Event = asyncio.Event()

    async def login(
        self,
        username: str,
        password: str,
        login_options: LoginOptions,
        two_factor: TwoFactor | None = None,
        session: EntitySession | None = None,
    ) -> EntityLoginResult:
        self._reset()
        self._remember = login_options.remember_device or bool(
            session and "device" in session.payload
        )
        credentials = {"username": username.strip().lower(), "password": password}

        if two_factor and two_factor.process_id:
            return await self._wait_in_app_approval(credentials, two_factor.process_id)
        if two_factor and two_factor.code:
            return await self._login_with_code(credentials, two_factor.code)

        device = _valid_device(session)
        if not login_options.force_new_session:
            if session and await self._resume(session):
                return EntityLoginResult(LoginResultCode.RESUMED)
            if login_options.avoid_new_login and not device:
                return EntityLoginResult(LoginResultCode.NOT_LOGGED)

        status, body = await self._post_login(
            "", {**credentials, **self._present_device(device)}
        )
        if body.get("sessionId"):
            return await self._finish_login(body)
        needs_user = _is(body, _IN_APP_NEEDED) or _is(body, _TOTP_NEEDED)
        if needs_user and login_options.avoid_new_login:
            return EntityLoginResult(LoginResultCode.NOT_LOGGED)
        if _is(body, _IN_APP_NEEDED) and body.get("inAppToken"):
            return EntityLoginResult(
                LoginResultCode.CODE_REQUESTED,
                confirmation_type=LoginConfirmationType.IN_APP,
                process_id=body["inAppToken"],
            )
        if _is(body, _TOTP_NEEDED):
            return EntityLoginResult(
                LoginResultCode.CODE_REQUESTED,
                confirmation_type=LoginConfirmationType.AUTHENTICATOR,
                details={"pinLength": self.TOTP_LENGTH},
            )
        return self._failed_login(status, body, LoginResultCode.INVALID_CREDENTIALS)

    def cancel_login(self) -> None:
        self._cancel_event.set()

    async def get_portfolio(self) -> dict:
        return await self._get_update("portfolio")

    async def get_total_portfolio(self) -> dict:
        return await self._get_update("totalPortfolio", "cashFunds")

    async def get_products_info(self, product_ids: list[int]) -> dict:
        if not product_ids:
            return {}
        return await self._request(
            "POST", "/product_search/secure/v5/products/info", json=product_ids
        )

    async def get_transactions_history(
        self, from_date: date, to_date: date
    ) -> list[dict]:
        result = await self._request(
            "GET",
            "/portfolio-reports/secure/v4/transactions",
            params={
                **_date_range(from_date, to_date),
                "groupTransactionsByOrder": "false",
            },
        )
        return result.get("data") or []

    async def get_account_overview(self, from_date: date, to_date: date) -> list[dict]:
        result = await self._request(
            "GET",
            "/portfolio-reports/secure/v6/accountoverview",
            params=_date_range(from_date, to_date),
        )
        return (result.get("data") or {}).get("cashMovements") or []

    def _reset(self) -> None:
        self._cancel_event.clear()
        self._session_id = None
        self._int_account = None
        self._session = new_http_session(timeout=self.REQUEST_TIMEOUT)
        self._session.headers["Accept"] = "application/json, text/plain, */*"
        self._session.headers["Origin"] = self.BASE_URL
        self._session.headers["Referer"] = f"{self.BASE_URL}/trader"
        self._session.headers["User-Agent"] = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )

    async def _post_login(self, step: str, body: dict) -> tuple[int, dict]:
        response = await self._session.post(
            self.BASE_URL + self.LOGIN_PATH + step,
            json={
                "isPassCodeReset": False,
                "isRedirectToMobile": False,
                "queryParams": {},
                **body,
            },
        )
        try:
            result = await response.json()
        except ValueError:
            result = None
        return response.status, result if isinstance(result, dict) else {}

    async def _login_with_code(self, credentials: dict, code: str) -> EntityLoginResult:
        status, body = await self._post_login(
            "/totp", {**credentials, "oneTimePassword": code}
        )
        if body.get("sessionId"):
            return await self._finish_login(body)
        return self._failed_login(status, body, LoginResultCode.INVALID_CODE)

    async def _wait_in_app_approval(
        self, credentials: dict, in_app_token: str
    ) -> EntityLoginResult:
        deadline = time.monotonic() + self.IN_APP_TIMEOUT_SECONDS

        while True:
            outcome = await self._check_in_app_approval(credentials, in_app_token)
            if outcome:
                return outcome
            if time.monotonic() >= deadline:
                return EntityLoginResult(
                    LoginResultCode.UNEXPECTED_ERROR,
                    message="In-app confirmation timed out. Please try again.",
                )
            try:
                await asyncio.wait_for(
                    self._cancel_event.wait(), timeout=self.IN_APP_POLL_INTERVAL
                )
            except TimeoutError:
                continue
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR, message="Login cancelled by user."
            )

    async def _check_in_app_approval(
        self, credentials: dict, in_app_token: str
    ) -> EntityLoginResult | None:
        try:
            status, body = await self._post_login(
                "/in-app", {**credentials, "inAppToken": in_app_token}
            )
        except httpx.TransportError as e:
            # Approving on the same phone leaves Finanze in the background, where the
            # system may cut the request
            self._log.warning("DEGIRO approval check interrupted: %s", e)
            return None

        if body.get("sessionId"):
            return await self._finish_login(body)
        if body.get("statusText") in (_IN_APP_DECLINED, _IN_APP_INVALID):
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="The login was not approved in the DEGIRO app.",
            )
        # While it is not approved, DEGIRO answers as if the credentials were wrong
        if _is(body, _BAD_CREDENTIALS):
            return None
        return self._failed_login(status, body, LoginResultCode.INVALID_CREDENTIALS)

    async def _finish_login(self, login: dict) -> EntityLoginResult:
        self._session_id = login["sessionId"]
        details = await self._get_client_details()
        _raise_on_error(details)
        self._int_account = (await details.json())["data"]["intAccount"]
        payload = {"session_id": self._session_id, "int_account": self._int_account}
        if self._remember:
            # A login with a remembered device already brings its tokens back
            tokens = login.get("userTokens") or await self._remember_device()
            payload["device"] = self._device(tokens)
        return EntityLoginResult(
            LoginResultCode.CREATED,
            session=EntitySession(
                creation=datetime.now(tzlocal()), expiration=None, payload=payload
            ),
        )

    async def _remember_device(self) -> list[dict] | None:
        try:
            response = await self._session.post(
                self.BASE_URL + "/login/secure/remember-me", json={}
            )
            _raise_on_error(response)
            return (await response.json())["data"]["userTokens"]
        except (httpx.HTTPError, ConnectionError, ValueError, KeyError, TypeError) as e:
            self._log.warning("DEGIRO did not remember the device: %r", e)
            return None

    def _device(self, user_tokens: list[dict] | None) -> dict | None:
        if not user_tokens:
            return None
        cookies = {
            cookie.name: cookie.value
            for cookie in self._session.cookie_jar
            if cookie.name in DEVICE_COOKIES
        }
        return {"user_tokens": user_tokens, "cookies": cookies}

    def _present_device(self, device: dict | None) -> dict:
        if not device:
            return {}
        host = urlsplit(self.BASE_URL).hostname
        for name, value in device["cookies"].items():
            self._session.cookies.set(
                name, value, domain=host, path=DEVICE_COOKIES_PATH
            )
        return {
            "deviceId": device["cookies"].get(DEVICE_ID_COOKIE),
            "userTokens": device["user_tokens"],
        }

    async def _resume(self, session: EntitySession) -> bool:
        self._session_id = session.payload.get("session_id")
        self._int_account = session.payload.get("int_account")
        if not self._session_id or not self._int_account:
            return False

        response = await self._get_client_details()
        if response.status == 401:
            return False
        _raise_on_error(response)
        return True

    def _failed_login(
        self, status: int, body: dict, wrong_data: LoginResultCode
    ) -> EntityLoginResult:
        self._log.error(
            "DEGIRO login refused: HTTP %s, status %s %s",
            status,
            body.get("status"),
            body.get("statusText"),
        )
        if status == MAINTENANCE_STATUS:
            return EntityLoginResult(
                LoginResultCode.CURRENTLY_UNAVAILABLE,
                message="DEGIRO is under maintenance.",
            )
        lockout = body.get("remainingLockoutSeconds")
        if lockout:
            return EntityLoginResult(
                LoginResultCode.COOLDOWN, details={"wait": int(lockout)}
            )
        if _is(body, _ACCOUNT_BLOCKED):
            return EntityLoginResult(
                LoginResultCode.BLOCKED, message="DEGIRO has blocked the account."
            )
        if body.get("captchaRequired"):
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="DEGIRO asks for a captcha. Log in once on its website.",
            )
        if _is(body, _BAD_CREDENTIALS):
            return EntityLoginResult(wrong_data)
        reason = body.get("statusText") or f"HTTP {status}"
        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR, message=f"DEGIRO login failed: {reason}"
        )

    async def _get_client_details(self) -> HttpResponse:
        return await self._session.get(
            self.BASE_URL + "/pa/secure/client", params={"sessionId": self._session_id}
        )

    async def _get_update(self, *sections: str) -> dict:
        return await self._request(
            "GET",
            f"/trading/secure/v5/update/{self._int_account}"
            f";jsessionid={self._session_id}",
            params=dict.fromkeys(sections, 0),
        )

    async def _request(
        self, method: str, path: str, params: dict | None = None, **kwargs: Any
    ) -> dict:
        response = await self._session.request(
            method,
            self.BASE_URL + path,
            params={
                **(params or {}),
                "intAccount": self._int_account,
                "sessionId": self._session_id,
            },
            **kwargs,
        )
        _raise_on_error(response)
        return await response.json()


def _valid_device(session: EntitySession | None) -> dict | None:
    device = session.payload.get("device") if session else None
    if not device:
        return None
    now = datetime.now(tzlocal())
    expired = any(
        datetime.fromisoformat(token["ttl"]) <= now for token in device["user_tokens"]
    )
    return None if expired else device


def _raise_on_error(response: HttpResponse) -> None:
    # The URL carries the session, so it must not reach the logs nor the error reports
    if not response.ok:
        raise ConnectionError(f"DEGIRO answered with HTTP {response.status}")


def _date_range(from_date: date, to_date: date) -> dict:
    return {
        "fromDate": from_date.strftime(DATE_FORMAT),
        "toDate": to_date.strftime(DATE_FORMAT),
    }
