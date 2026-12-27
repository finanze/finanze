import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from contextvars import ContextVar
from decimal import Decimal

import httpx
from aiocache import cached

from domain.entity_login import EntityLoginResult, LoginResultCode
from domain.exception.exceptions import TooManyRequests
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.client.http.http_session import get_http_session


class KrakenClient:
    BASE_URL = "https://api.kraken.com/0"
    RATE_LIMIT_ERRORS = (
        "EAPI:Rate limit exceeded",
        "EAuth:Rate limit exceeded",
        "EAuth:Too many requests",
        "EService: Throttled",
    )
    # permission each endpoint needs, as named when creating the key
    PERMISSIONS = {
        "Balance": "Query Funds",
        "TradesHistory": "Query Closed Orders & Trades",
        "Ledgers": "Query Ledger Entries",
    }
    PERMISSION_DENIED = "EGeneral:Permission denied"
    # every key of the IP is refused for about 20 minutes
    LOCKOUT = "EGeneral:Temporary lockout"
    LOCKOUT_SECONDS = 20 * 60

    def __init__(self):
        self._session = get_http_session()
        # A fetcher is shared by all exchange accounts, which may sync concurrently.
        self._credentials: ContextVar[tuple[str, bytes] | None] = ContextVar(
            "kraken_credentials", default=None
        )
        self._request_lock = asyncio.Lock()
        self._nonce = 0
        self._log = logging.getLogger(__name__)

    async def setup(self, api_key: str, secret_key: str) -> EntityLoginResult:
        self._credentials.set(None)
        if not api_key or not secret_key:
            return EntityLoginResult(LoginResultCode.INVALID_CREDENTIALS)
        try:
            secret = base64.b64decode(secret_key, validate=True)
        except (ValueError, binascii.Error):
            return EntityLoginResult(LoginResultCode.INVALID_CREDENTIALS)

        self._credentials.set((api_key, secret))
        try:
            missing = [
                permission
                for endpoint, permission in self.PERMISSIONS.items()
                if not await self._is_allowed(endpoint)
            ]
        except (httpx.HTTPError, ValueError, RuntimeError, TooManyRequests) as error:
            result = self._failed_setup(error)
        else:
            if not missing:
                return EntityLoginResult(LoginResultCode.CREATED)
            result = EntityLoginResult(
                LoginResultCode.INVALID_CREDENTIALS,
                message=f"The API key is missing permissions: {', '.join(missing)}",
            )
        self._credentials.set(None)
        self._log.error("Kraken setup error: %s", result.message)
        return result

    async def _is_allowed(self, endpoint: str) -> bool:
        try:
            await self._private(endpoint)
        except RuntimeError as error:
            if str(error) == self.PERMISSION_DENIED:
                return False
            raise
        return True

    @classmethod
    def _failed_setup(cls, error: Exception) -> EntityLoginResult:
        message = str(error) or type(error).__name__
        details = None
        if isinstance(error, TooManyRequests):
            code = LoginResultCode.COOLDOWN
        elif message == cls.LOCKOUT:
            code = LoginResultCode.COOLDOWN
            details = {"wait": cls.LOCKOUT_SECONDS}
        elif message in {"EAPI:Invalid key", "EAPI:Invalid signature"}:
            code = LoginResultCode.INVALID_CREDENTIALS
        elif message.startswith(("EService:", "EGeneral:Internal error")) or (
            isinstance(error, httpx.HTTPStatusError)
            and error.response.status_code >= 500
        ):
            code = LoginResultCode.CURRENTLY_UNAVAILABLE
        else:
            code = LoginResultCode.UNEXPECTED_ERROR
        return EntityLoginResult(code, message=message, details=details)

    async def get_balances(self) -> dict:
        return await self._private("Balance")

    async def get_trades(self, start: int | None):
        async for page in self._history(
            "TradesHistory",
            "trades",
            start,
            type="no position",
            consolidate_taker=False,
        ):
            yield page

    async def get_ledger(self, start: int | None, types: str, valued_in: str):
        """Entries come with their value in ``valued_in`` when they were made."""
        async for page in self._history(
            "Ledgers",
            "ledger",
            start,
            type=types,
            quote={"asset": valued_in, "aclass": "currency"},
        ):
            yield page

    @cached(ttl=3600, noself=True)
    async def get_assets(self, asset_class: str = "currency") -> dict:
        return await self._public("Assets", aclass=asset_class)

    @cached(ttl=3600, noself=True)
    async def get_pairs(self, asset_class: str = "currency") -> dict:
        return await self._public("AssetPairs", aclass_base=asset_class)

    @cached(ttl=30, noself=True)
    async def get_tickers(self, asset_class: str | None = None) -> dict:
        params = {"asset_class": asset_class} if asset_class else {}
        return await self._public("Ticker", **params)

    async def _public(self, endpoint: str, **params) -> dict:
        response = await self._session.get(
            f"{self.BASE_URL}/public/{endpoint}", params=params
        )
        return await self._result(response)

    async def _history(self, endpoint: str, entries: str, start: int | None, **filters):
        seen_cursors = set()
        params = {**filters, "with_cursor": True}
        if start is not None:
            params["start"] = start
        while True:
            result = await self._private(endpoint, **params)
            yield result[entries]
            cursor = (result.get("cursor") or {}).get("next")
            if not cursor:
                return
            if cursor in seen_cursors:
                raise RuntimeError("Kraken returned a repeated history cursor")
            seen_cursors.add(cursor)
            params["cursor"] = cursor

    async def _private(self, endpoint: str, **params) -> dict:
        credentials = self._credentials.get()
        if credentials is None:
            raise RuntimeError("Kraken credentials are not set")
        api_key, secret = credentials
        path = f"/0/private/{endpoint}"
        for attempt in range(3):
            async with self._request_lock:
                self._nonce = max(time.time_ns() // 1_000_000, self._nonce + 1)
                nonce = str(self._nonce).encode()
                body = json.dumps({"nonce": self._nonce, **params}).encode()
                digest = hashlib.sha256(nonce + body).digest()
                signature = hmac.digest(secret, path.encode() + digest, "sha512")
                response = await self._session.post(
                    f"{self.BASE_URL}/private/{endpoint}",
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "API-Key": api_key,
                        "API-Sign": base64.b64encode(signature).decode(),
                    },
                )
            try:
                return await self._result(response)
            except TooManyRequests:
                if attempt == 2:
                    raise
                await asyncio.sleep(15 * (attempt + 1))

    @classmethod
    async def _result(cls, response: HttpResponse) -> dict:
        if response.status == 429:
            raise TooManyRequests()
        response.raise_for_status()
        data = json.loads(await response.read(), parse_float=Decimal)
        for error in data["error"]:
            if error.startswith(cls.RATE_LIMIT_ERRORS):
                raise TooManyRequests()
            if error.startswith("E"):
                raise RuntimeError(error)
        return data["result"]
