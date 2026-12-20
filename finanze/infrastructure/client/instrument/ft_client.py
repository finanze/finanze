import logging
import re
from typing import Optional

from aiocache import cached, Cache
from domain.instrument import InstrumentDataRequest, InstrumentOverview, InstrumentType
from infrastructure.client.http.http_session import new_impersonated_http_session

_ISIN_REGEX = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_CURRENCY_REGEX = re.compile(r"^[A-Z]{3}$")

# FT is behind Cloudflare, which answers 403 to the TLS fingerprint of older
# Firefox versions, so a second profile is tried on a 403. Each one carries a
# User-Agent of its own browser: the mobile TLS client sends only the headers
# it is given, and a request without one is rejected too.
_PROFILES = (
    (
        "chrome146",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    ),
    (
        "safari184_ios",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 "
        "Safari/604.1",
    ),
)


class FtClient:
    BASE_URL = "https://www.ft.com/search-api/suggestions"

    def __init__(self):
        self._sessions = []
        self._log = logging.getLogger(__name__)

    def _session(self, index: int):
        while len(self._sessions) <= index:
            impersonate, user_agent = _PROFILES[len(self._sessions)]
            session = new_impersonated_http_session(impersonate=impersonate)
            session.headers.update({"User-Agent": user_agent})
            self._sessions.append(session)
        return self._sessions[index]

    async def search(self, request: InstrumentDataRequest) -> list[InstrumentOverview]:
        query = request.isin or request.ticker or request.name
        if not query:
            return []

        equities = await self._search_equities(query)
        instrument_type = request.type
        results: list[InstrumentOverview] = []
        for eq in equities:
            symbol_str = eq.get("symbol") if isinstance(eq, dict) else None
            name = eq.get("name") if isinstance(eq, dict) else None
            if not symbol_str or not name:
                continue

            parsed = self._parse_symbol(symbol_str)
            if not parsed:
                continue

            isin, currency, market, inferred_type, ticker = parsed

            if (
                instrument_type and instrument_type == InstrumentType.MUTUAL_FUND
            ) and inferred_type != InstrumentType.MUTUAL_FUND:
                continue
            if (
                instrument_type and instrument_type != InstrumentType.MUTUAL_FUND
            ) and inferred_type == InstrumentType.MUTUAL_FUND:
                continue

            results.append(
                InstrumentOverview(
                    isin=isin,
                    name=name,
                    currency=currency,
                    symbol=ticker,
                    market=market,
                    type=instrument_type or inferred_type,
                )
            )

        return results

    @cached(cache=Cache.MEMORY, ttl=86400)
    async def _search_equities(self, partial: str, count: int = 100) -> list[dict]:
        if not partial:
            return []

        params = {"partial": partial, "only": "equities", "count": str(count)}
        for index, (impersonate, _) in enumerate(_PROFILES):
            response = await self._session(index).request(
                "GET", self.BASE_URL, params=params, timeout=10
            )
            if response.status != 403 or index == len(_PROFILES) - 1:
                break
            self._log.warning(
                "FT rejected the %s profile (403), trying the next one", impersonate
            )

        if response.ok:
            data = await response.json()
            if (
                isinstance(data, dict)
                and "equities" in data
                and isinstance(data["equities"], list)
            ):
                return data["equities"]

            return []

        body = await response.text()
        self._log.error("FT Client error status=%s body=%s", response.status, body)
        response.raise_for_status()

        return []

    @staticmethod
    def _parse_symbol(
        symbol: str,
    ) -> Optional[
        tuple[
            Optional[str], Optional[str], Optional[str], InstrumentType, Optional[str]
        ]
    ]:
        """Parse FT symbol into (isin, currency, market, type, ticker).

        Returns:
        - isin: ISIN string for mutual funds (or None)
        - currency: ISO currency code if present (or None)
        - market: market/exchange identifier if present (or None)
        - type: inferred InstrumentType
        - ticker: the ticker component (or None for pure ISIN entries)

        Patterns handled:
        - ISIN:CURRENCY -> mutual fund with ISIN, currency (ticker=None)
        - ISIN -> mutual fund (ticker=None)
        - TICKER:MARKET -> stock (ticker=TICKER, market=MARKET)
        - TICKER:MARKET:CURRENCY -> ETF (ticker=TICKER, market=MARKET, currency=CURRENCY)
        - TICKER:MARKET:XXX where XXX is not an ISO currency -> treat last segment as market
          and return it as market (ticker=TICKER)
        """
        parts = symbol.split(":")
        if len(parts) == 2:
            left, right = parts
            if _ISIN_REGEX.match(left) and _CURRENCY_REGEX.match(right):
                return left, right, None, InstrumentType.MUTUAL_FUND, None
            return None, None, right if right else None, InstrumentType.STOCK, left

        if len(parts) == 3:
            left, market, last = parts
            if _CURRENCY_REGEX.match(last):
                return None, last, market if market else None, InstrumentType.ETF, left

            inferred_market = last if last else market
            return (
                None,
                None,
                inferred_market if inferred_market else None,
                InstrumentType.ETF,
                left,
            )

        if _ISIN_REGEX.match(symbol):
            return symbol, None, None, InstrumentType.MUTUAL_FUND, None

        return None
