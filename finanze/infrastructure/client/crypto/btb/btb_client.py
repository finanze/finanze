import asyncio
import logging
import time

import httpx

from application.ports.connectable_integration import ConnectableIntegration
from domain.exception.exceptions import (
    IncompleteFetchData,
    IntegrationSetupError,
    IntegrationSetupErrorCode,
    TooManyRequests,
)
from domain.external_integration import ExternalIntegrationPayload
from infrastructure.client.http.http_response import HttpResponse
from infrastructure.client.http.http_session import get_http_session


class BtbClient(ConnectableIntegration):
    HOST = "https://mcp.btb.finance"
    BASE_URL = f"{HOST}/api/v1"
    HEADERS = {"Accept": "application/json", "User-Agent": "Finanze"}
    TIMEOUT_SECONDS = 60.0

    # Over the free limit BTB answers 402, whose body is a payment offer. It is
    # handled as a plain rate limit: only the Retry-After header is read.
    RATE_LIMITED_STATUSES = (402, 429)
    MAX_RATE_LIMIT_RETRIES = 2
    MAX_RETRY_AFTER_SECONDS = 60.0
    DEFAULT_RETRY_AFTER_SECONDS = 30.0

    # The first read of a wallet runs in the background on their side.
    MAX_LOADING_RETRIES = 6
    LOADING_WAIT_SECONDS = 10.0

    # Wallets are read in full once an hour; older data means that read is failing.
    MAX_DATA_AGE_MINUTES = 180

    def __init__(self):
        self._log = logging.getLogger(__name__)
        self._session = get_http_session()
        self._blocked_until = 0.0

    async def setup(self, credentials: ExternalIntegrationPayload) -> None:
        try:
            response = await self._session.get(
                f"{self.HOST}/livez", headers=self.HEADERS
            )
        except httpx.HTTPError as e:
            raise IntegrationSetupError(IntegrationSetupErrorCode.UNREACHABLE) from e
        if not response.ok:
            raise IntegrationSetupError(IntegrationSetupErrorCode.UNREACHABLE)

    async def fetch_portfolio(self, address: str) -> dict:
        data = await self._read_wallet("portfolio", address)
        coverage = data.get("coverage")
        if not isinstance(coverage, dict) or not isinstance(
            coverage.get("chainsFailed"), list
        ):
            raise IncompleteFetchData()

        self._require_complete(
            [
                failed.get("chain") or str(failed.get("chainId"))
                for failed in coverage["chainsFailed"]
            ]
        )
        self._require_list(data, "protocols")
        return data

    async def fetch_liquidity_positions(self, address: str) -> dict:
        data = await self._read_wallet("positions", address)
        self._require_list(data, "notRead")
        self._require_complete(data["notRead"])
        self._require_list(data, "positions")
        return data

    async def fetch_tokens(self, address: str) -> dict:
        data = await self._read_wallet("tokens", address)
        self._require_list(data, "chainsRead")
        self._require_complete(
            [
                chain.get("chain") or str(chain.get("chainId"))
                for chain in data["chainsRead"]
                if chain.get("partial")
            ]
        )
        self._require_list(data, "tokens")

        omitted = data.get("tokensOmitted") or {}
        if omitted.get("count"):
            self._log.warning(
                "BTB lists the 100 most valuable tokens, %s more worth %s USD omitted",
                omitted["count"],
                omitted.get("usd"),
            )
        return data

    @staticmethod
    def _require_complete(affected: list[str]) -> None:
        if affected:
            raise IncompleteFetchData(affected)

    @staticmethod
    def _require_list(data: dict, key: str) -> None:
        if not isinstance(data.get(key), list):
            raise IncompleteFetchData()

    async def _read_wallet(self, action: str, address: str) -> dict:
        for attempt in range(self.MAX_LOADING_RETRIES + 1):
            data = await self._get_json(f"{self.BASE_URL}/wallet/{action}", address)
            if not data.get("loading"):
                self._check_age(data)
                return data
            if attempt < self.MAX_LOADING_RETRIES:
                await asyncio.sleep(self.LOADING_WAIT_SECONDS)

        self._log.warning("BTB is still loading wallet %s", action)
        raise IncompleteFetchData()

    def _check_age(self, data: dict) -> None:
        age = (data.get("dataAge") or {}).get("ageMinutes")
        if age is not None and age > self.MAX_DATA_AGE_MINUTES:
            self._log.warning("BTB answered with data from %s minutes ago", age)
            raise IncompleteFetchData()

    async def _get_json(self, url: str, address: str) -> dict:
        try:
            response = await self._get(url, address)
            if not response.ok:
                body = await response.text()
                self._log.error(f"Error reading BTB: {response.status} {body}")
                raise IncompleteFetchData()
            data = await response.json()
        except (httpx.HTTPError, ValueError) as e:
            self._log.error(f"Error reading BTB: {e!r}")
            raise IncompleteFetchData() from e

        if not isinstance(data, dict):
            raise IncompleteFetchData()
        return data

    async def _get(self, url: str, address: str) -> HttpResponse:
        if time.monotonic() < self._blocked_until:
            raise TooManyRequests()

        for attempt in range(self.MAX_RATE_LIMIT_RETRIES + 1):
            response = await self._send(url, address)
            if response.status not in self.RATE_LIMITED_STATUSES:
                return response

            wait = self._retry_after_seconds(response)
            if (
                wait > self.MAX_RETRY_AFTER_SECONDS
                or attempt == self.MAX_RATE_LIMIT_RETRIES
            ):
                self._blocked_until = time.monotonic() + wait
                break
            await asyncio.sleep(wait)

        raise TooManyRequests()

    async def _send(self, url: str, address: str) -> HttpResponse:
        async def send() -> HttpResponse:
            return await self._session.get(
                url,
                params={"wallet": address},
                headers=self.HEADERS,
                timeout=self.TIMEOUT_SECONDS,
            )

        try:
            return await send()
        except (httpx.NetworkError, httpx.RemoteProtocolError):
            # A dropped connection: reads change nothing, so asking again is safe.
            return await send()

    @classmethod
    def _retry_after_seconds(cls, response: HttpResponse) -> float:
        value = next(
            (
                v
                for k, v in (response.headers or {}).items()
                if k.lower() == "retry-after"
            ),
            None,
        )
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return cls.DEFAULT_RETRY_AFTER_SECONDS
        return seconds if seconds > 0 else cls.DEFAULT_RETRY_AFTER_SECONDS
