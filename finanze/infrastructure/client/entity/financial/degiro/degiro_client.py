import asyncio
import logging
import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import TypeVar

from dateutil.tz import tzlocal
from degiro_connector.core.exceptions import (
    CaptchaRequiredError,
    DeGiroAuthError,
    DeGiroError,
    DeGiroTransportError,
    InAppApprovalPendingError,
    InAppApprovalRequiredError,
    MaintenanceError,
    SessionExpiredError,
    TwoFactorRequiredError,
)
from degiro_connector.trading import (
    READ_ONLY,
    Credentials,
    RememberedDevice,
    TradingClient,
    TradingSession,
    authenticate,
    remember_device,
)
from degiro_connector.trading.models.account import (
    OverviewRequest,
    UpdateOption,
    UpdateRequest,
)
from degiro_connector.trading.models.transaction import HistoryRequest

from domain.entity_login import (
    EntityLoginResult,
    EntitySession,
    LoginConfirmationType,
    LoginOptions,
    LoginResultCode,
    TwoFactor,
)
from infrastructure.client.http.http_session import new_http_session
from infrastructure.client.http.requests_bridge import RequestsBridge

T = TypeVar("T")

_BAD_CREDENTIALS = 3
_ACCOUNT_BLOCKED = 4
_NOT_APPROVED = ("inAppTOTPDeclined", "inAppTOTPInvalid")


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
    REQUEST_TIMEOUT = 30.0
    TOTP_LENGTH = 6
    IN_APP_POLL_INTERVAL = 5
    IN_APP_TIMEOUT_SECONDS = 120
    DEVICE_RENEWAL = timedelta(days=10)

    def __init__(self) -> None:
        self._bridge: RequestsBridge | None = None
        self._client: TradingClient | None = None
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
        self._cancel_event.clear()
        self._bridge = RequestsBridge(new_http_session(timeout=self.REQUEST_TIMEOUT))
        in_app_token = two_factor.process_id if two_factor else None
        code = two_factor.code if two_factor and not in_app_token else None
        device = None if in_app_token or code else _valid_device(session)

        if not (in_app_token or code or login_options.force_new_session):
            if session and await self._resume(session):
                return EntityLoginResult(LoginResultCode.RESUMED)
            if login_options.avoid_new_login and not device:
                return EntityLoginResult(LoginResultCode.NOT_LOGGED)

        credentials = Credentials(
            username=username.strip().lower(),
            password=password,
            in_app_token=in_app_token or None,
            one_time_password=code or None,
        )
        try:
            if in_app_token:
                trading_session = await self._wait_in_app_approval(credentials)
            else:
                trading_session = await self._authenticate(credentials, device)
        except (InAppApprovalRequiredError, TwoFactorRequiredError) as e:
            if login_options.avoid_new_login:
                return EntityLoginResult(LoginResultCode.NOT_LOGGED)
            return self._code_requested(e)
        except DeGiroError as e:
            self._log.error("DEGIRO login failed: %s", e)
            return _failed_login(e, with_code=bool(code))

        payload = {
            "session_id": trading_session.session_id,
            "int_account": trading_session.int_account,
        }
        if login_options.remember_device or (session and "device" in session.payload):
            if not device or _time_left(device) < self.DEVICE_RENEWAL:
                # It ends the previous permission, which other copies of the same data may
                # be using, so it is not done on every login
                device = await self._remember_device() or device
            payload["device"] = device.model_dump() if device else None
        self._open(trading_session)
        return EntityLoginResult(
            LoginResultCode.CREATED,
            session=EntitySession(
                creation=datetime.now(tzlocal()), expiration=None, payload=payload
            ),
        )

    def cancel_login(self) -> None:
        self._cancel_event.set()

    async def get_portfolio(self) -> list[dict]:
        snapshot = await self._get_update(UpdateOption.PORTFOLIO)
        rows = snapshot.portfolio.items if snapshot.portfolio else []
        return [row.to_payload() for row in rows]

    async def get_cash_funds(self) -> list[dict]:
        snapshot = await self._get_update(UpdateOption.CASH_FUNDS)
        rows = snapshot.cash_funds.items if snapshot.cash_funds else []
        return [row.to_payload() for row in rows]

    async def get_products_info(self, product_ids: list[int]) -> dict[int, dict]:
        if not product_ids:
            return {}
        info = await self._call(lambda client: client.products.get_info(product_ids))
        return {
            product_id: product.to_payload()
            for product_id, product in info.data.items()
        }

    async def get_transactions_history(
        self, from_date: date, to_date: date
    ) -> list[dict]:
        request = HistoryRequest(from_date=from_date, to_date=to_date)
        history = await self._call(
            lambda client: client.portfolio.get_transactions_history(request)
        )
        return [transaction.to_payload() for transaction in history.data]

    async def get_account_overview(self, from_date: date, to_date: date) -> list[dict]:
        request = OverviewRequest(from_date=from_date, to_date=to_date)
        overview = await self._call(lambda client: client.account.get_overview(request))
        return [movement.to_payload() for movement in overview.cash_movements]

    async def _get_update(self, option: UpdateOption):
        request = [UpdateRequest(option=option)]
        return await self._call(lambda client: client.account.get_update(request))

    async def _call(self, operation: Callable[[TradingClient], T]) -> T:
        return await self._bridge.run(lambda: operation(self._client))

    def _open(self, trading_session: TradingSession) -> None:
        self._client = TradingClient(
            trading_session,
            http_session=self._bridge.session,
            allowed_operations=READ_ONLY,
        )

    async def _resume(self, session: EntitySession) -> bool:
        session_id = session.payload.get("session_id")
        int_account = session.payload.get("int_account")
        if not session_id or not int_account:
            return False
        self._open(TradingSession(session_id=session_id, int_account=int_account))
        try:
            await self._call(lambda client: client.account.get_client_details())
        except SessionExpiredError:
            return False
        return True

    async def _authenticate(
        self, credentials: Credentials, device: RememberedDevice | None = None
    ) -> TradingSession:
        return await self._bridge.run(
            lambda: authenticate(
                credentials, device=device, http_session=self._bridge.session
            )
        )

    async def _wait_in_app_approval(self, credentials: Credentials) -> TradingSession:
        deadline = time.monotonic() + self.IN_APP_TIMEOUT_SECONDS

        while True:
            try:
                return await self._authenticate(credentials)
            except InAppApprovalPendingError as e:
                if _is_rejected(e):
                    raise
            except DeGiroTransportError as e:
                # Approving on the same phone leaves Finanze in the background, where the
                # system may cut the request
                self._log.warning("DEGIRO approval check interrupted: %s", e)
            if time.monotonic() >= deadline:
                raise DeGiroAuthError(
                    "In-app confirmation timed out. Please try again."
                )
            try:
                await asyncio.wait_for(
                    self._cancel_event.wait(), timeout=self.IN_APP_POLL_INTERVAL
                )
            except TimeoutError:
                continue
            raise DeGiroAuthError("Login cancelled by user.")

    async def _remember_device(self) -> RememberedDevice | None:
        try:
            return await self._bridge.run(lambda: remember_device(self._bridge.session))
        except DeGiroError as e:
            self._log.warning("DEGIRO did not remember the device: %s", e)
            return None

    def _code_requested(
        self, error: InAppApprovalRequiredError | TwoFactorRequiredError
    ) -> EntityLoginResult:
        if isinstance(error, TwoFactorRequiredError):
            return EntityLoginResult(
                LoginResultCode.CODE_REQUESTED,
                confirmation_type=LoginConfirmationType.AUTHENTICATOR,
                details={"pinLength": self.TOTP_LENGTH},
            )
        if not error.in_app_token:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="In-app confirmation required but no token received",
            )
        return EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            confirmation_type=LoginConfirmationType.IN_APP,
            process_id=error.in_app_token,
        )


def _is_rejected(error: DeGiroError) -> bool:
    details = getattr(error, "error_details", None)
    reason = getattr(details, "status_text", None) or getattr(
        error, "response_text", ""
    )
    return any(name in reason for name in _NOT_APPROVED)


def _failed_login(error: DeGiroError, with_code: bool) -> EntityLoginResult:
    if isinstance(error, MaintenanceError):
        return EntityLoginResult(
            LoginResultCode.CURRENTLY_UNAVAILABLE,
            message="DEGIRO is under maintenance.",
        )
    if isinstance(error, CaptchaRequiredError):
        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR,
            message="DEGIRO asks for a captcha. Log in once on its website.",
        )
    if _is_rejected(error):
        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR,
            message="The login was not approved in the DEGIRO app.",
        )
    status = getattr(getattr(error, "error_details", None), "status", None)
    if status == _BAD_CREDENTIALS:
        return EntityLoginResult(
            LoginResultCode.INVALID_CODE
            if with_code
            else LoginResultCode.INVALID_CREDENTIALS
        )
    if status == _ACCOUNT_BLOCKED:
        return EntityLoginResult(
            LoginResultCode.BLOCKED, message="DEGIRO has blocked the account."
        )
    return EntityLoginResult(LoginResultCode.UNEXPECTED_ERROR, message=str(error))


def _valid_device(session: EntitySession | None) -> RememberedDevice | None:
    payload = session.payload.get("device") if session else None
    if not payload:
        return None
    device = RememberedDevice.model_validate(payload)
    return device if _time_left(device) > timedelta(0) else None


def _time_left(device: RememberedDevice) -> timedelta:
    ends = min(datetime.fromisoformat(token["ttl"]) for token in device.user_tokens)
    return ends - datetime.now(tzlocal())
