import json
import logging
import re
from datetime import datetime, date
from typing import Optional

import tzlocal
from aiocache import cached
from requests_toolbelt import MultipartEncoder

from domain.entity_login import EntityLoginResult, LoginResultCode
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.client.http.http_session import new_http_session

DATE_FORMAT = "%Y-%m-%d"

# A wrong password has no code of its own, only its text tells it apart
_WRONG_CREDENTIALS = re.compile(
    r"incorrect e-?mail or password|invalid credentials"
    r"|attempts? remaining|will temporarily block your login",
    re.IGNORECASE,
)

# A login is blocked for an hour and an IP address for a day. Signing in from a blocked
# address resets the passwords of the accounts that used it, so assume the longest one.
_BLOCK_SECONDS = 24 * 60 * 60


def _failed_login(body: dict) -> Optional[EntityLoginResult]:
    error = str(body.get("error") or "").strip()
    if body.get("blocked"):
        return EntityLoginResult(
            LoginResultCode.BLOCKED,
            message=error,
            details={"wait": _BLOCK_SECONDS},
        )
    if "error" not in body:
        return None
    if _WRONG_CREDENTIALS.search(error):
        return EntityLoginResult(LoginResultCode.INVALID_CREDENTIALS)
    return EntityLoginResult(LoginResultCode.UNEXPECTED_ERROR, message=error)


class F24APIClient:
    BASE_URL = "https://freedom24.com"

    def __init__(self):
        self._session = None
        self._log = logging.getLogger(__name__)

    async def _execute_request(
        self,
        path: str,
        method: str,
        data: Optional[str] = None,
        headers: Optional[dict] = None,
    ) -> dict:
        kwargs = {}
        if data is not None:
            kwargs["data"] = data
        if headers is not None:
            kwargs["headers"] = headers
        response = await self._session.request(method, self.BASE_URL + path, **kwargs)

        if response.ok:
            return await response.json()

        body = await response.text()
        self._log.error("Error Response Body:" + body)
        response.raise_for_status()
        return {}

    async def _post_request(
        self, path: str, data: str, headers: Optional[dict] = None
    ) -> dict:
        return await self._execute_request(path, "POST", data=data, headers=headers)

    async def _multi_part(self, path: str, data: dict) -> HttpResponse:
        multipart_data = MultipartEncoder(fields=data)

        return await self._session.post(
            self.BASE_URL + path,
            content=multipart_data.to_string(),
            headers={"Content-Type": multipart_data.content_type},
        )

    async def _request_login(
        self, username: str, password: str, user_id: Optional[str] = None
    ) -> HttpResponse:
        timezone = {
            "timezone": tzlocal.get_localzone_name(),
            "offset": str(datetime.now().astimezone().utcoffset().seconds // 3600 * -1),
        }

        data = {
            "login": username,
            "password": password,
            "rememberMe": "true",
            "mode": "regular",
            "timezone": json.dumps(timezone),
        }

        if user_id:
            data["userId"] = user_id
        else:
            data["getAccounts"] = "true"

        return await self._multi_part(
            "/authentication/ajax-check-login-password", data=data
        )

    async def login(self, username: str, password: str) -> EntityLoginResult:
        self._session = new_http_session()
        self._session.headers["Origin"] = self.BASE_URL
        # Mobile adds the language of the device, but the login errors are read in English
        self._session.headers["Accept-Language"] = "en"

        timezone_name = tzlocal.get_localzone_name()
        timezone_offset = int(
            datetime.now().astimezone().utcoffset().seconds // 3600 * -1
        )

        auth_response = await self.auth_by_login(
            username, password, timezone_name, timezone_offset
        )

        if auth_response.ok:
            response_body = await auth_response.json()
            failed_login = _failed_login(response_body)
            if failed_login:
                return failed_login
        else:
            body = await auth_response.text()
            if "maintenance" in body:
                return EntityLoginResult(
                    LoginResultCode.CURRENTLY_UNAVAILABLE,
                    message="Entity portal under maintenance",
                )

            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=f"Got unexpected response code {auth_response.status}",
            )

        user_id = None
        users = await self.get_connected_users_assets()
        users = users.get("users", [])
        for user in users:
            if user.get("account_type") == "brokerage":
                user_id = str(user.get("id"))
                break

        login_response = await self._request_login(username, password, user_id)

        if login_response.ok:
            response_body = await login_response.json()
            failed_login = _failed_login(response_body)
            if failed_login:
                return failed_login
            else:
                if (
                    response_body["success"]
                    and response_body["logged"]
                    and response_body["SID"]
                ):
                    return EntityLoginResult(LoginResultCode.CREATED)
                self._log.error(response_body)
                return EntityLoginResult(
                    LoginResultCode.UNEXPECTED_ERROR, message="Got unexpected response"
                )
        else:
            await login_response.text()
            return EntityLoginResult(
                LoginResultCode.UNEXPECTED_ERROR,
                message=f"Got unexpected response code {login_response.status}",
            )

    async def get_cash_flows(self) -> dict:
        data = {"q": '{"cmd":"getUserCashFlows","params":{"filter":{}}}'}
        resp = await self._multi_part("/api", data=data)
        return await resp.json()

    async def get_positions(self, user_id: str) -> dict:
        data = (
            'q={"cmd":"getUserPositions","params":{"requestedUserId":' + user_id + "}}"
        )
        headers = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
        return await self._post_request("/api", data=data, headers=headers)

    async def get_trades(self, user_id: str) -> dict:
        data = f"user_id={user_id}"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        return await self._post_request(
            "/portfolios/ajax-get-trades/", data=data, headers=headers
        )

    async def get_off_balance(self) -> dict:
        data = {"q": '{"cmd":"getOffBalanceAssets","params":{}}'}
        resp = await self._multi_part("/api?cmd=getOffBalanceAssets", data=data)
        return await resp.json()

    async def get_orders_history(
        self,
        from_date: date,
        to_date: Optional[date] = None,
        skip: int = 0,
        take: int = 1000,
    ) -> dict:
        to_date_str = date.strftime(to_date or date.today(), DATE_FORMAT)

        data = {
            "q": """
            {
                "cmd": "getOrdersHistory",
                "params": {
                    "from": "%s",
                    "order": 1,
                    "page": {
                        "skip": %s,
                        "take": %s
                    },
                    "sort": 0,
                    "till": "%s"
                }
            }
        """
            % (from_date, skip, take, to_date_str)
        }
        resp = await self._multi_part("/api?cmd=getOrdersHistory", data=data)
        return await resp.json()

    async def switch_user(self, trader_systems_id: str):
        data = (
            'q={"cmd":"switchToConnectedUser","params":{"trader_systems_id":"'
            + trader_systems_id
            + '"}}'
        )
        headers = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
        return await self._post_request(
            "/api?cmd=switchToConnectedUser", data=data, headers=headers
        )

    @cached(
        ttl=20,
        key_builder=lambda f, self: "f24_connected_users_assets",
    )
    async def get_connected_users_assets(self):
        data = {"q": '{"cmd":"getConnectedUsersAssets"}'}
        resp = await self._multi_part("/api?cmd=getConnectedUsersAssets", data=data)
        return await resp.json()

    async def auth_by_login(
        self, username: str, password: str, timezone_name: str, timezone_offset: int
    ):
        payload = {
            "cmd": "authByLogin",
            "params": {
                "login": username,
                "password": password,
                "rememberMe": 1,
                "viewOnlyMode": False,
                "authCodeId": None,
                "getAccounts": True,
                "timezone": {
                    "timezone": timezone_name,
                    "offset": timezone_offset,
                },
            },
        }
        data = {"q": json.dumps(payload)}
        # site_lang also replaces a language cookie kept from previous logins
        return await self._multi_part("/api?cmd=authByLogin&site_lang=en", data=data)

    async def find_by_ticker(self, ticker: str):
        data = (
            'q={"cmd":"tickerFinder","params":{"text":"'
            + ticker
            + '","exchanges":"MCX,SPBEX,FORTS,EASTE,FIX,SPBFOR,UFORTS,UFOUND,EU,ATHEX,BIST,KASE,AIX,ITS,HKEX,EUROBOND,CRPT,IMEX"}}'
        )
        headers = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
        return await self._post_request("/api", data=data, headers=headers)

    @cached(
        ttl=3600,
        key_builder=lambda f, self: "f24_allowed_currency_pairs",
        skip_cache_func=lambda pairs: "error" in pairs,
    )
    async def get_allowed_currency_pairs(self) -> dict:
        data = {"q": '{"cmd":"getAllowedCurrencyPairs"}'}
        resp = await self._multi_part("/api?cmd=getAllowedCurrencyPairs", data=data)
        pairs = await resp.json()
        if "error" in pairs:
            self._log.warning("Could not get currency pairs: %s", pairs["error"])
        return pairs
