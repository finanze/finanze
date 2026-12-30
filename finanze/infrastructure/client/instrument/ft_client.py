import html
import logging
import re
from typing import Optional

from aiocache import cached, Cache
from domain.dezimal import Dezimal
from domain.instrument import InstrumentDataRequest, InstrumentOverview, InstrumentType
from domain.instrument_exposure import (
    AssetBucket,
    ExposureSource,
    InstrumentComposition,
    Region,
    Sector,
)
from infrastructure.client.http.http_session import new_impersonated_http_session
from infrastructure.client.instrument.compositions import add_up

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

_TABLE = re.compile(r"<table.*?</table>", re.DOTALL)
_ROW = re.compile(r"<tr.*?</tr>", re.DOTALL)
_CELL = re.compile(r"<t[hd].*?</t[hd]>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_PERCENTAGE = re.compile(r"-?[\d,]+(\.\d+)?%")
_ASSETS = {
    "UK stock": AssetBucket.EQUITY,
    "Non-UK stock": AssetBucket.EQUITY,
    "UK bond": AssetBucket.FIXED_INCOME,
    "Non-UK bond": AssetBucket.FIXED_INCOME,
    "Cash": AssetBucket.CASH,
    "Other": AssetBucket.OTHER,
}
_CONTINENTS = {"Americas", "Greater Asia", "Greater Europe"}
# without the continents, which add up several of them
_REGIONS = {
    "United States": Region.UNITED_STATES,
    "Canada": Region.CANADA,
    "Latin America": Region.LATIN_AMERICA,
    "United Kingdom": Region.UNITED_KINGDOM,
    "Eurozone": Region.EUROZONE,
    "Europe - ex Euro": Region.REST_OF_EUROPE,
    "Europe - Emerging": Region.EMERGING_EUROPE,
    "Middle East": Region.MIDDLE_EAST,
    "Africa": Region.AFRICA,
    "Japan": Region.JAPAN,
    "Australasia": Region.AUSTRALASIA,
    "Developed Asia": Region.DEVELOPED_ASIA,
    "Emerging Asia": Region.EMERGING_ASIA,
}
# only the ones that weigh the most are listed, and the rest as "Other"
_SECTORS = {sector.value.replace("_", " ").title(): sector for sector in Sector}


class FtClient:
    BASE_URL = "https://www.ft.com/search-api/suggestions"
    HOLDINGS_URL = "https://markets.ft.com/data/funds/tearsheet/holdings"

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

    async def get_composition(self, isin: str) -> Optional[InstrumentComposition]:
        """None when it does not know the fund or what it holds."""
        listed = [
            equity.get("symbol") or "" for equity in await self._search_equities(isin)
        ]
        symbol = next((s for s in listed if s.startswith(f"{isin}:")), None)
        if symbol is None:
            return None
        response = await self._get(self.HOLDINGS_URL, {"s": symbol})
        response.raise_for_status()
        return read_composition(await response.text())

    async def _get(self, url: str, params: dict[str, str]):
        for index, (impersonate, _) in enumerate(_PROFILES):
            response = await self._session(index).request(
                "GET", url, params=params, timeout=10
            )
            if response.status != 403 or index == len(_PROFILES) - 1:
                break
            self._log.warning(
                "FT rejected the %s profile (403), trying the next one", impersonate
            )
        return response

    @cached(cache=Cache.MEMORY, ttl=86400)
    async def _search_equities(self, partial: str, count: int = 100) -> list[dict]:
        if not partial:
            return []

        params = {"partial": partial, "only": "equities", "count": str(count)}
        response = await self._get(self.BASE_URL, params)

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


def read_composition(page: str) -> Optional[InstrumentComposition]:
    """What the tables of the holdings page of a fund say it holds."""
    assets, regions, sectors = {}, {}, {}
    for table in map(_read_table, _TABLE.findall(page)):
        if not assets and "Non-UK stock" in table:
            assets = add_up(table.items(), _ASSETS.get)
        elif not regions and table.keys() & _CONTINENTS:
            regions = add_up(table.items(), _REGIONS.get)
        elif not sectors and table.keys() & _SECTORS.keys():
            sectors = add_up(table.items(), _SECTORS.get)
    if not assets:
        return None
    return InstrumentComposition(
        source=ExposureSource.FINANCIAL_TIMES,
        assets=assets,
        regions=regions,
        sectors=sectors,
    )


def _read_table(table: str) -> dict[str, Dezimal]:
    """The first percentage of each row, which is the net one, by its name."""
    weights = {}
    for row in _ROW.findall(table):
        cells = [
            " ".join(html.unescape(_TAG.sub(" ", cell)).split())
            for cell in _CELL.findall(row)
        ]
        if len(cells) > 1 and _PERCENTAGE.fullmatch(cells[1]):
            weights[cells[0]] = Dezimal(cells[1].rstrip("%").replace(",", ""))
    return weights
