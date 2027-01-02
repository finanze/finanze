import asyncio
import html
import re
from datetime import date, datetime, timedelta
from typing import Optional

from aiocache import cached, Cache
from domain.dezimal import Dezimal
from domain.instrument import (
    InstrumentDataRequest,
    InstrumentInfo,
    InstrumentOverview,
    InstrumentType,
)
from domain.instrument_code import instrument_code, is_isin
from infrastructure.client.http.http_session import get_http_session

_FUNDS, _PLANS = "fondos", "planes"
_RESULT = re.compile(
    r'<td class="fondo"><a href="[^"]*[?&]isin=([A-Z0-9]+)[^>]*>([^<]+)</a>'
)
_ETF = re.compile(r"\bETFS?\b")
_ROW = re.compile(
    r'<span class="floatleft">([^<]+)</span>\s*<span class="floatright">([^<]+)</span>'
)
_ACCENTS = str.maketrans("ÁÉÍÓÚ", "AEIOU")
_CURRENCY = "EUR"
# some funds only have a value a month, and the closed ones keep the last forever
_MAX_PRICE_AGE = timedelta(days=60)
# what it says of the ones whose value it does not know
_NO_PRICE = Dezimal("0.00001")


class QueFondosClient:
    """Funds and pension plans sold in Spain, from the site of VDOS."""

    BASE_URL = "https://www.quefondos.com/es"

    def __init__(self):
        self._session = get_http_session()
        self._session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:144.0) Gecko/20100101 Firefox/144.0",
                "Accept": "text/html",
            }
        )

    async def search(self, request: InstrumentDataRequest) -> list[InstrumentOverview]:
        query = (request.isin or request.ticker or request.name or "").strip()
        # it does not tell the few ETFs it has from the other funds
        if request.type != InstrumentType.MUTUAL_FUND or not query:
            return []

        code = instrument_code(query)
        if code:
            found = await self._search(_section_of(code), "isinSpell", code)
        else:
            # it writes the names in capitals and without accents
            query = query.upper().translate(_ACCENTS)
            funds, plans = await asyncio.gather(
                self._search(_FUNDS, "nfondoSpell", query),
                self._search(_PLANS, "nfondoSpell", query),
            )
            found = sorted(
                funds + plans,
                key=lambda result: (not result[1].startswith(query), result[1]),
            )

        return [
            InstrumentOverview(isin=isin, name=name, type=InstrumentType.MUTUAL_FUND)
            for isin, name in found
            if not _ETF.search(name)
        ]

    @cached(cache=Cache.MEMORY, ttl=86400)
    async def _search(
        self, section: str, field: str, query: str
    ) -> list[tuple[str, str]]:
        page = await self._get(
            f"{section}/buscador/resumen.html",
            {field: query, "cleanOp": "true", "cardSize": "50"},
        )
        return [
            (code, html.unescape(name).strip()) for code, name in _RESULT.findall(page)
        ]

    @cached(cache=Cache.MEMORY, ttl=43200)
    async def get_instrument_info(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[InstrumentInfo]:
        """None when it does not know the product or a recent price. It gives every
        price in euros, so it is of no use for a product in another currency."""
        code = instrument_code(query)
        if instrument_type != InstrumentType.MUTUAL_FUND or code is None:
            return None

        page = await self._get(f"{_section_of(code)}/ficha/index.html", {"isin": code})
        title = re.search(rf"<title>(.+?) \({code}\)", page)
        if title is None:
            return None

        details = {
            html.unescape(label).strip(" :"): value.strip()
            for label, value in _ROW.findall(page)
        }
        amount, _, currency = details.get("Valor liquidativo", "").partition(" ")
        if not amount or {currency, details.get("Divisa")} != {_CURRENCY}:
            return None
        price = Dezimal(amount.replace(".", "").replace(",", "."))
        priced_on = datetime.strptime(details["Fecha"], "%d/%m/%Y").date()
        if price <= _NO_PRICE or date.today() - priced_on > _MAX_PRICE_AGE:
            return None

        return InstrumentInfo(
            name=html.unescape(title.group(1)).strip(),
            currency=_CURRENCY,
            type=instrument_type,
            price=price,
        )

    async def _get(self, path: str, params: dict[str, str]) -> str:
        response = await self._session.get(
            f"{self.BASE_URL}/{path}", params=params, timeout=10
        )
        response.raise_for_status()
        return await response.text()


def _section_of(code: str) -> str:
    return _FUNDS if is_isin(code) else _PLANS
