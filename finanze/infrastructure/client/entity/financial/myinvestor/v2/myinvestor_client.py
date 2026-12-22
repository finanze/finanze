import logging
from datetime import date, datetime
from typing import Optional
from uuid import UUID, uuid4

import httpx
from aiocache import cached, Cache
from dateutil.relativedelta import relativedelta
from dateutil.tz import tzlocal

from domain.entity_login import (
    EntityLoginResult,
    LoginOptions,
    LoginResultCode,
    EntitySession,
    LoginConfirmationType,
    ChallengeType,
)
from domain.exception.exceptions import EntityAccessBlocked
from domain.public_keychain import PublicKeychain
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.client.http.http_session import get_http_session
from infrastructure.client.http.waf import is_imperva_block

GET_DATE_FORMAT = "%Y%m%d"
DATE_FORMAT = "%Y-%m-%d"


class MyInvestorAPIV2Client:
    LOGIN_URL = "https://api.myinvestor.es"
    BASE_URL = "https://api.myinvestor.es"

    TIMEOUT = 30

    def __init__(self):
        self._headers = {}
        self._log = logging.getLogger(__name__)
        self._session = get_http_session()
        self._skey: Optional[str] = None
        self._device_id: Optional[str] = None
        self._signature_complete = False

    async def _execute_request(
        self,
        path: str,
        method: str,
        body: dict | None,
        raw: bool = False,
        base_url: str = BASE_URL,
        headers: dict | None = None,
    ) -> dict | HttpResponse:
        if headers is None:
            headers = self._headers

        response = await self._session.request(
            method, base_url + path, json=body, headers=headers, timeout=self.TIMEOUT
        )

        if is_imperva_block(await response.text()):
            self._log.warning(f"{method} {path} blocked by Imperva ({response.status})")
            raise EntityAccessBlocked("MyInvestor blocked the request")

        if raw:
            return response

        if response.ok:
            return await response.json()

        body_text = await response.text()
        self._log.error("Error Response Body:" + body_text)
        response.raise_for_status()
        return {}

    async def _get_request(self, path: str, base_url: str = BASE_URL) -> dict:
        try:
            return await self._base_get_request(path, base_url)
        except httpx.HTTPStatusError as e:
            self._log.exception(f"GET request to {path} failed: {e}")
            return await self._base_get_request(path, base_url)

    async def _base_get_request(self, path: str, base_url: str, headers=None) -> dict:
        return await self._execute_request(
            path, "GET", body=None, base_url=base_url, headers=headers
        )

    async def _post_request(
        self,
        path: str,
        body: dict | None = None,
        raw: bool = False,
        base_url: str = BASE_URL,
        headers: dict | None = None,
    ) -> dict | HttpResponse:
        return await self._execute_request(
            path, "POST", body=body, raw=raw, base_url=base_url, headers=headers
        )

    def _resolve_device_id(
        self,
        session: Optional[EntitySession],
        process_id: Optional[str],
        code: Optional[str],
        captcha_token: Optional[str],
    ) -> str:
        if session and session.payload and session.payload.get("device_id"):
            self._device_id = session.payload["device_id"]
            return self._device_id

        continuation = bool(
            process_id or code or captcha_token or self._signature_complete
        )
        if self._device_id and continuation:
            return self._device_id

        self._device_id = str(uuid4())
        return self._device_id

    def _init_login_headers(
        self,
        session: Optional[EntitySession],
        process_id: Optional[str],
        code: Optional[str],
        captcha_token: Optional[str],
        keychain: Optional[PublicKeychain],
    ) -> str:
        if keychain:
            entry = keychain.get("MYI_SKEY")
            if entry:
                self._skey = entry.decode()

        self._headers = {}
        self._headers["Content-Type"] = "application/json"
        self._headers["Accept"] = "application/json"
        self._headers["Referer"] = self.BASE_URL
        self._headers["Origin"] = self.BASE_URL
        self._headers["User-Agent"] = (
            "Mozilla/5.0 (Linux; Android 11; moto g(20)) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/95.0.4638.74 Mobile Safari/537.36"
        )
        self._headers["x-myinvestor-app"] = "version=3.135.1,platform=web"

        device_id = self._resolve_device_id(session, process_id, code, captcha_token)
        self._headers["x-device-id"] = device_id
        return device_id

    @staticmethod
    def _auth_headers(base_headers: dict, captcha_token: Optional[str]) -> dict:
        headers = {**base_headers}
        if captcha_token:
            headers["X-Recaptcha-Token"] = captcha_token
            headers["X-Recaptcha-Action"] = "SECURITY_CHECK"
        return headers

    @staticmethod
    def _is_uuid(value: str) -> bool:
        try:
            UUID(value)
            return True
        except (ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def _flatten_signature_methods(raw_methods) -> list[str]:
        flat = []
        for method in raw_methods or []:
            if isinstance(method, list):
                flat.extend(method)
            else:
                flat.append(method)
        return flat

    async def login(
        self,
        username: str,
        password: str,
        login_options: LoginOptions,
        session: Optional[EntitySession],
        process_id: str = None,
        code: str = None,
        captcha_token: str = None,
        keychain: Optional[PublicKeychain] = None,
    ) -> EntityLoginResult:
        device_id = self._init_login_headers(
            session, process_id, code, captcha_token, keychain
        )
        headers = self._auth_headers(self._headers, captcha_token)
        request = {"customerId": username, "password": password}

        if bool(process_id) != bool(code):
            raise ValueError("Invalid params")

        try:
            if code and process_id:
                return await self._complete_otp(
                    request, process_id, code, headers, device_id, login_options
                )

            return await self._request_token(request, headers, device_id, login_options)
        except EntityAccessBlocked as e:
            return EntityLoginResult(LoginResultCode.BLOCKED, message=str(e))

    async def _request_token(
        self,
        request: dict,
        headers: dict,
        device_id: str,
        login_options: LoginOptions,
    ) -> EntityLoginResult:
        response = await self._post_request(
            "/login/api/v2/auth/token",
            body=request,
            raw=True,
            base_url=self.LOGIN_URL,
            headers=headers,
        )

        if response.ok:
            if response.status == 202:
                if login_options.avoid_new_login:
                    return EntityLoginResult(LoginResultCode.NOT_LOGGED)
                if self._signature_complete:
                    return EntityLoginResult(
                        LoginResultCode.UNEXPECTED_ERROR,
                        message="Unexpected pending signature after OTP",
                    )
                return await self._start_otp(response)

            return await self._handle_ok_login(response, device_id)

        if response.status == 400:
            return EntityLoginResult(LoginResultCode.INVALID_CREDENTIALS)
        if response.status == 403:
            return await self._handle_forbidden_login(response)
        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR,
            message=f"Got unexpected response code {response.status}",
        )

    async def _start_otp(self, response: HttpResponse) -> EntityLoginResult:
        try:
            data = (await response.json())["payload"]["data"]
        except (KeyError, TypeError):
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="OTP not found in response",
            )

        otp_id = data.get("otpId")
        signature_request_id = data.get("signatureRequestId")
        if otp_id and signature_request_id:
            return EntityLoginResult(
                LoginResultCode.CODE_REQUESTED,
                process_id=f"{otp_id}|{signature_request_id}",
            )

        methods = self._flatten_signature_methods(data.get("pendingSignatureMethods"))
        if signature_request_id and "OTP_SMS" in methods:
            return await self._request_sms_otp(signature_request_id)

        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR,
            message="OTP not found in response",
        )

    async def _request_sms_otp(self, signature_request_id: str) -> EntityLoginResult:
        response = await self._post_request(
            f"/signature/api/v3/public/signature/{signature_request_id}?method=OTP_SMS",
            body=None,
            raw=True,
            base_url=self.LOGIN_URL,
            headers=self._headers,
        )
        if not response.ok:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=f"Got unexpected response code {response.status}",
            )

        try:
            data = (await response.json())["payload"]["data"]
            signature_id = data["signatureId"]
        except (KeyError, TypeError):
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="OTP not found in response",
            )

        return EntityLoginResult(
            LoginResultCode.CODE_REQUESTED,
            process_id=f"{signature_request_id}|{signature_id}",
        )

    async def _complete_otp(
        self,
        request: dict,
        process_id: str,
        code: str,
        headers: dict,
        device_id: str,
        login_options: LoginOptions,
    ) -> EntityLoginResult:
        if len(code) != 6:
            return EntityLoginResult(LoginResultCode.INVALID_CODE)

        if "|" not in process_id:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="Invalid process id",
            )

        left, right = process_id.split("|", 1)
        if not left or not right:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="Invalid process id",
            )

        if self._is_uuid(left):
            validate_result = await self._validate_sms_otp(left, right, code)
            if validate_result:
                return validate_result
            self._signature_complete = True
            return await self._request_token(request, headers, device_id, login_options)

        request["otpId"] = left
        request["signatureRequestId"] = right
        request["code"] = code

        response = await self._post_request(
            "/login/api/v2/auth/token",
            body=request,
            raw=True,
            base_url=self.LOGIN_URL,
            headers=headers,
        )

        if response.ok:
            return await self._handle_ok_login(response, device_id)
        if response.status == 400:
            return EntityLoginResult(LoginResultCode.INVALID_CODE)
        if response.status == 403:
            return await self._handle_forbidden_login(response)
        return EntityLoginResult(
            LoginResultCode.UNEXPECTED_ERROR,
            message=f"Got unexpected response code {response.status}",
        )

    async def _validate_sms_otp(
        self, signature_request_id: str, signature_id: str, code: str
    ) -> Optional[EntityLoginResult]:
        response = await self._post_request(
            f"/signature/api/v3/public/signature/{signature_request_id}/validate/{signature_id}",
            body={"code": code},
            raw=True,
            base_url=self.LOGIN_URL,
            headers=self._headers,
        )
        if response.status == 400:
            return EntityLoginResult(LoginResultCode.INVALID_CODE)
        if not response.ok:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=f"Got unexpected response code {response.status}",
            )

        try:
            data = (await response.json())["payload"]["data"]
        except (KeyError, TypeError):
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="OTP validation failed",
            )

        if data.get("status") != "COMPLETE":
            return EntityLoginResult(LoginResultCode.INVALID_CODE)
        return None

    async def _handle_forbidden_login(
        self, response: HttpResponse
    ) -> EntityLoginResult:
        body = await response.json()
        error_code = body.get("status", {}).get("code", "")
        if error_code == "SECURITY_001":
            return EntityLoginResult(
                LoginResultCode.CODE_REQUESTED,
                confirmation_type=LoginConfirmationType.CHALLENGE,
                challenge_type=ChallengeType.RECAPTCHA,
                process_id=self._skey,
                message=body.get("status", {}).get("message", ""),
                details={"challenge_domain": "myinvestor.es"},
            )
        else:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=body.get("status", {}).get("message", ""),
            )

    @staticmethod
    def _create_session(token_data: dict, device_id: str) -> EntitySession:
        access_token = token_data["accessToken"]
        refresh_token = token_data["refreshToken"]
        refresh_ttl = token_data["refreshExpiresIn"]
        payload = {
            "device_id": device_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
        }
        refresh_token_expiration = datetime.now(tzlocal()) + relativedelta(
            seconds=refresh_ttl
        )
        return EntitySession(
            creation=datetime.now(tzlocal()),
            expiration=refresh_token_expiration,
            payload=payload,
        )

    async def _handle_ok_login(self, response: HttpResponse, device_id: str):
        try:
            body = await response.json()
            token_data = body.get("payload", {}).get("data", {})
            access_token = token_data["accessToken"]
        except KeyError:
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message="Token not found in response",
            )

        self._headers["Authorization"] = f"Bearer {access_token}"

        session = self._create_session(token_data, device_id)

        self._signature_complete = False
        return EntityLoginResult(LoginResultCode.CREATED, session=session)

    async def refresh_token(self, refresh_token: str) -> HttpResponse:
        # Returns same as login with 201 status code
        return await self._post_request(
            "/login/api/v1/auth/token/refresh",
            body={"refreshToken": refresh_token},
            raw=True,
            base_url=self.LOGIN_URL,
        )

    async def is_under_maintenance(self) -> bool:
        try:
            response = await self._session.get(
                "https://config.myinvestor.es/flags/settings.json",
                timeout=self.TIMEOUT,
            )
            if not response.ok:
                return False

            data = await response.json()
            # read_only maintenance & transactional
            return (
                data.get("enabled") is True and data.get("mode_name") == "maintenance"
            )
        except Exception as e:
            self._log.warning(f"Could not check MyInvestor maintenance status: {e}")
            return False

    async def get_user(self):
        return (await self._get_request("/cperf-server/api/v3/customers/self"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_cash_accounts(self):
        return (await self._get_request("/cperf-server/api/v2/cash-accounts/self"))[
            "payload"
        ]["data"]

    async def get_account_remuneration(self, account_id: str, version: int = 2):
        base_path = (
            "/cperf-server/api/v2/cash-accounts"
            if version == 2
            else "/account/api/v3/account"
        )
        return (await self._get_request(f"{base_path}/{account_id}/remuneration"))[
            "payload"
        ]["data"]

    async def get_account_movements(
        self,
        account_id: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        concept: Optional[str] = None,
        amount_from: Optional[float] = None,
        amount_to: Optional[float] = None,
        flow_type: Optional[str] = None,
        version: int = 2,
        signature_id: Optional[str] = None,
    ):
        date_format = GET_DATE_FORMAT if version == 2 else DATE_FORMAT
        to_date_str = date.strftime(to_date or date.today(), date_format)
        from_date_str = date.strftime(
            from_date or (date.today() - relativedelta(months=1)), date_format
        )

        base_path = (
            "/cperf-server/api/v2/cash-accounts"
            if version == 2
            else "/account/api/v3/account"
        )

        path = f"{base_path}/{account_id}/flows?dateFrom={from_date_str}&dateTo={to_date_str}"

        if concept:
            path += f"&concept={concept}"

        if amount_from:
            path += f"&amountFrom={amount_from}"

        if amount_to:
            path += f"&amountTo={amount_to}"

        if flow_type:
            path += f"&flowType={flow_type}"  # IN, OUT

        if signature_id:
            response = await self._base_get_request(
                path,
                self.BASE_URL,
                headers={**self._headers, "x-signature-id": signature_id},
            )
        else:
            response = await self._get_request(path)
        return response["payload"]["data"]

    async def start_inapp_signature(self, signature_request_id: str) -> dict:
        return (
            await self._post_request(
                f"/signature/api/v3/signature/{signature_request_id}?method=INAPP"
            )
        )["payload"]["data"]

    async def get_signature(self, signature_request_id: str) -> dict:
        return (
            await self._get_request(
                f"/signature/api/v3/signature?signatureRequestId={signature_request_id}"
            )
        )["payload"]["data"]

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_security_accounts(self):
        return (
            await self._get_request(
                "/cperf-server/api/v2/securities-accounts/self-basic"
            )
        )["payload"]["data"]

    async def get_cards(self, account_id=None):
        params = f"?accountId={account_id}" if account_id else ""
        return (await self._get_request(f"/cards/api/v1/cards{params}"))["payload"][
            "data"
        ]

    async def get_card_totals(self, card_id):
        return (await self._get_request(f"/cards/api/v1/cards/{card_id}/totals"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=30)
    async def get_security_account_details(self, security_account_id: str):
        return (
            await self._get_request(
                f"/cperf-server/api/v2/securities-accounts/{security_account_id}"
            )
        )["payload"]["data"]

    async def get_stock_orders(
        self,
        securities_account_id: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        status: Optional[str] = "COMPLETE",
        tx_type: Optional[str] = "ALL",
        isin: Optional[str] = None,
    ):
        to_date = date.strftime(to_date or date.today(), DATE_FORMAT)
        from_date = date.strftime(
            from_date or (date.today().replace(month=1, day=1)), DATE_FORMAT
        )

        path = f"/broker/v2/stock-orders?stockAccountId={securities_account_id}&dateFrom={from_date}&dateTo={to_date}"

        if tx_type:
            path += f"&type={tx_type}"  # RECURRENT ON_DEMAND ALL

        if status:
            path += f"&status={status}"  # COMPLETE PENDING REJECTED CANCEL

        if isin:
            path += f"&isin={isin}"

        return (await self._get_request(path))["payload"]["data"]

    async def get_stock_order_details(self, order_id: str):
        return (await self._get_request(f"/broker/v2/stock-orders/{order_id}"))[
            "payload"
        ]["data"]

    async def get_financial_events(self, securities_account_id: str):
        return (
            await self._get_request(
                f"/broker/v2/financial-events?accountId={securities_account_id}"
            )
        )["payload"]["data"]

    async def get_financial_event_details(
        self, securities_account_id: str, event_id: str
    ):
        return (
            await self._get_request(
                f"/broker/v2/financial-events/{event_id}?accountId={securities_account_id}"
            )
        )["payload"]["data"]

    async def get_fund_orders(
        self,
        securities_account_id: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        status: Optional[str] = "COMPLETE",
        tx_type: Optional[str] = None,
        from_amount: Optional[float] = None,
        to_amount: Optional[float] = None,
        isin: Optional[str] = None,
    ):
        to_date = date.strftime(to_date or date.today(), GET_DATE_FORMAT)
        from_date = date.strftime(
            from_date or (date.today().replace(month=1, day=1)), GET_DATE_FORMAT
        )

        path = f"/cperf-server/api/v2/securities-accounts/{securities_account_id}/orders?dateFrom={from_date}&dateTo={to_date}"

        if tx_type:
            path += f"&type={tx_type}"  # PERIODIC ORDINARY None (=ALL)

        if status:
            path += f"&status={status}"  # COMPLETE PENDING REJECTED CANCEL IN_PROGRESS

        if from_amount:
            path += f"&amountFrom={from_amount}"

        if to_amount:
            path += f"&amountTo={to_amount}"

        if isin:
            path += f"&isin={isin}"

        return (await self._get_request(path))["payload"]["data"]

    @cached(cache=Cache.MEMORY, ttl=240)
    async def get_fund_order_details(self, securities_account_id: str, order_id: str):
        return (
            await self._get_request(
                f"/cperf-server/api/v2/securities-accounts/{securities_account_id}/orders/{order_id}"
            )
        )["payload"]["data"]

    async def get_auto_contributions(self):
        return (
            await self._get_request("/cperf-server/api/v2/automatic-contributions/self")
        )["payload"]["data"]

    async def get_deposits(self):
        return (await self._get_request("/cperf-server/api/v2/deposits/self"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=3600)
    async def get_stock_details(self, stock_id: str):
        return (await self._get_request(f"/broker/v2/stock-etfs/{stock_id}/extended"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=120)
    async def get_credit_accounts(self):
        return (await self._get_request("/loan/api/v1/credit-accounts/self"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def is_portfolio_pledged(self, security_account_id: str):
        return (
            await self._get_request(
                f"/ms-lending/api/v2/pledged/guarantees/portfolios/{security_account_id}/status"
            )
        )["payload"]["data"]["isPledged"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def is_fund_pledged(self, security_account_id: str, fund_isin: str):
        return (
            await self._get_request(
                f"/ms-lending/api/v2/pledged/guarantees/securities-accounts/{security_account_id}/funds/{fund_isin}"
            )
        )["payload"]["data"]["isPledged"]

    @cached(cache=Cache.MEMORY, ttl=86400)
    async def get_fund_details(self, isin: str):
        return (await self._get_request(f"/cperf-server/api/v2/funds/{isin}"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def get_fund_added_values(self, security_account_id: str, fund_isin: str):
        return (
            await self._get_request(
                f"/cperf-server/api/v2/securities-accounts/{security_account_id}/investment-summary/funds/{fund_isin}/added-values"
            )
        )["payload"]["data"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def get_pension_accounts(self):
        return (await self._get_request("/cperf-server/api/v2/pension-accounts/self"))[
            "payload"
        ]["data"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def get_pension_account_details(self, pension_account_id: str):
        return (
            await self._get_request(
                f"/cperf-server/api/v2/pension-accounts/{pension_account_id}"
            )
        )["payload"]["data"]

    async def get_pension_plan_orders(
        self,
        pension_account_id: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        status: Optional[str] = "COMPLETE",
        tx_type: Optional[str] = None,
        from_amount: Optional[float] = None,
        to_amount: Optional[float] = None,
        dgs: Optional[str] = None,
    ):
        to_date = date.strftime(to_date or date.today(), GET_DATE_FORMAT)
        from_date = date.strftime(
            from_date or (date.today().replace(month=1, day=1)), GET_DATE_FORMAT
        )

        path = f"/cperf-server/api/v2/pension-accounts/{pension_account_id}/orders?dateFrom={from_date}&dateTo={to_date}"

        if tx_type:
            path += f"&type={tx_type}"  # PERIODIC ORDINARY None (=ALL)

        if status:
            path += f"&status={status}"  # COMPLETE PENDING REJECTED CANCEL IN_PROGRESS

        if from_amount:
            path += f"&amountFrom={from_amount}"

        if to_amount:
            path += f"&amountTo={to_amount}"

        if dgs:
            path += f"&dgsCode={dgs}"

        return (await self._get_request(path))["payload"]["data"]

    @cached(cache=Cache.MEMORY, ttl=60)
    async def get_pension_plan_order_details(
        self, pension_account_id: str, order_id: str
    ):
        return (
            await self._get_request(
                f"/cperf-server/api/v2/pension-accounts/{pension_account_id}/orders/{order_id}"
            )
        )["payload"]["data"]

    @cached(cache=Cache.MEMORY, ttl=21600)
    async def get_pension_fund_details(self, dgs_code: str):
        return (
            await self._get_request(f"/cperf-server/api/v2/pension-plans/{dgs_code}")
        )["payload"]["data"]
