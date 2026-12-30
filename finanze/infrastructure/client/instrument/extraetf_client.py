import logging
from datetime import date
from typing import Optional

from aiocache import cached, Cache

from domain.dezimal import Dezimal
from domain.instrument import (
    InstrumentDataRequest,
    InstrumentInfo,
    InstrumentOverview,
    InstrumentType,
)
from domain.instrument_exposure import (
    HUNDRED,
    AssetBucket,
    ExposureSource,
    InstrumentComposition,
    Sector,
    region_of,
)
from domain.instrument_history import InstrumentDividend
from infrastructure.client.http.http_session import get_http_session
from infrastructure.client.instrument.compositions import add_up

# the classes that hold a single kind of asset, by its id
_WHOLE_ASSETS = {4: AssetBucket.COMMODITY, 1240: AssetBucket.CRYPTO}
_ASSETS = {
    "stock": AssetBucket.EQUITY,
    "bond": AssetBucket.FIXED_INCOME,
    "convertible": AssetBucket.FIXED_INCOME,
    "cash": AssetBucket.CASH,
    "preferred": AssetBucket.OTHER,
    "other": AssetBucket.OTHER,
}
_SECTORS = {
    **{sector.value.lower(): sector for sector in Sector},
    "consumer_defense": Sector.CONSUMER_DEFENSIVE,
}


class ExtraEtfClient:
    BASE_URL = "https://extraetf.com"

    def __init__(self):
        self._session = get_http_session()
        self._session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:144.0) Gecko/20100101 Firefox/144.0",
                "Accept": "application/json",
            }
        )
        self._log = logging.getLogger(__name__)

    async def search(self, request: InstrumentDataRequest) -> list[InstrumentOverview]:
        if request.type not in (InstrumentType.ETF,):
            return []

        query = self._build_query(request)
        if not query:
            return []

        raw_docs = await self._search(query=query, limit=50, offset=0)
        if not raw_docs:
            return []

        results: list[InstrumentOverview] = []
        seen_isin: set[str] = set()
        for doc in raw_docs:
            overview = self._map_doc(doc, seen_isin)
            if overview:
                results.append(overview)

        return results

    @staticmethod
    def _build_query(request: InstrumentDataRequest) -> Optional[str]:
        return request.isin or request.ticker or request.name

    @staticmethod
    def _map_doc(doc: object, seen_isin: set[str]) -> Optional[InstrumentOverview]:
        if not isinstance(doc, dict):
            return None

        isin = _safe_str(doc.get("isin"))
        if not isin or isin in seen_isin:
            return None
        seen_isin.add(isin)

        fondname = _safe_str(doc.get("fondname"))
        name_field = _safe_str(doc.get("name"))
        name = fondname or name_field or isin

        currency = _safe_str(doc.get("currency")) or None
        # nav = doc.get("nav") # Prices don't seem to be reliable
        # price: Optional[Dezimal] = None
        # if nav is not None:
        #     try:
        #         price = Dezimal(str(nav))
        #     except Exception:
        #         self._log.debug(
        #             "Failed to parse nav as Dezimal for isin=%s nav=%r", isin, nav
        #         )

        return InstrumentOverview(
            isin=isin,
            name=name,
            currency=currency,
            symbol=None,
            market=None,
            type=InstrumentType.ETF,
            price=None,
        )

    @cached(cache=Cache.MEMORY, ttl=43200)
    async def get_instrument_info(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[InstrumentInfo]:
        if instrument_type not in (InstrumentType.ETF,):
            return None

        item = await self._detail(query.strip())
        if item is None:
            return None

        name = item.get("fondname")
        currency = item.get("currency")

        price_val = None
        returns = item.get("returns")
        if isinstance(returns, dict) and currency is not None:
            for return_data in returns.values():
                if not isinstance(return_data, dict):
                    continue

                price_currency = return_data.get("price_currency")
                if price_currency != currency:
                    continue

                close_price = return_data.get("close_price")
                if close_price is not None:
                    price_val = close_price
                    break

        if price_val is None:
            last_quote = item.get("last_quote")
            if isinstance(last_quote, dict):
                price_val = last_quote.get("m")
                currency = last_quote.get("c")

        if name is None or currency is None or price_val is None:
            return None

        try:
            price = Dezimal(str(price_val))
        except Exception:
            self._log.exception(
                "Failed to parse price for isin=%s price=%s", query, price_val
            )
            return None

        return InstrumentInfo(
            name=name,
            currency=currency,
            type=instrument_type,
            price=price,
            symbol=None,
        )

    @cached(cache=Cache.MEMORY, ttl=3600)
    async def get_dividends(self, isin: str) -> Optional[list[InstrumentDividend]]:
        """Every dividend of the ETF, oldest first. None when it does not know
        the ETF, or knows it pays dividends but lists none."""
        item = await self._detail(isin.strip())
        if item is None:
            return None
        by_year = item.get("distribution_frequency_months")
        currency = _safe_str(item.get("currency"))
        dividends = []
        if isinstance(by_year, dict) and currency:
            dividends = [
                dividend
                for rows in by_year.values()
                for row in rows or []
                if (dividend := _map_dividend(row, currency)) is not None
            ]
        if not dividends and not item.get("is_accumulating"):
            return None
        return sorted(dividends, key=lambda dividend: dividend.ex_date)

    async def get_composition(self, isin: str) -> Optional[InstrumentComposition]:
        """None when it does not know the ETF or what it holds."""
        item = await self._detail(isin)
        if item is None:
            return None
        whole = _WHOLE_ASSETS.get(item.get("asset_class_id"))
        if whole:
            return InstrumentComposition(
                source=ExposureSource.EXTRAETF, assets={whole: HUNDRED}
            )
        holds = item.get("portfolio_breakdown") or {}
        assets = add_up(
            _weights(holds.get("asset_allocation_exposure_list")), _ASSETS.get
        )
        if not assets:
            return None
        return InstrumentComposition(
            source=ExposureSource.EXTRAETF,
            assets=assets,
            regions=add_up(
                _weights(holds.get("country_stocks_exposure_list")), region_of
            ),
            sectors=add_up(
                _weights(holds.get("global_stock_exposure_list")), _SECTORS.get
            ),
        )

    async def _detail(self, isin: str) -> Optional[dict]:
        response = await self._session.get(
            f"{self.BASE_URL}/api-v2/detail/",
            params={"isin": isin, "extraetf_locale": "es"},
            timeout=6,
        )
        if not response.ok:
            body = await response.text()
            self._log.error(
                "ExtraETF detail error status=%s body=%s", response.status, body
            )
            if response.status == 404:
                return None
            response.raise_for_status()

        data = await response.json()
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or not results:
            return None
        return results[0] if isinstance(results[0], dict) else None

    @cached(cache=Cache.MEMORY, ttl=3600)
    async def _search(self, query: str, limit: int = 50, offset: int = 0) -> list[dict]:
        if not query:
            return []
        params = {
            "limit": str(limit),
            "offset": str(offset),
            "leverage": "0",
            "product_type": "etf,etc",
            "query": query,
            "enable_promotions": "false",
        }
        response = await self._session.get(
            f"{self.BASE_URL}/api-v3/search/full/", params=params, timeout=15
        )

        if not response.ok:
            body = await response.text()
            self._log.error(
                "ExtraETF API error status=%s body=%s query=%s",
                response.status,
                body,
                query,
            )
            response.raise_for_status()

        data = await response.json()
        if not isinstance(data, dict):
            return []

        docs = data.get("docs")
        if isinstance(docs, list):
            return docs

        return []


def _weights(rows: Optional[list[dict]]) -> list[tuple[str, Dezimal]]:
    return [
        (row["code"], Dezimal(str(row["value"])))
        for row in rows or []
        if row.get("value") is not None
    ]


def _iso_day(value: object) -> Optional[date]:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _map_dividend(row: object, currency: str) -> Optional[InstrumentDividend]:
    if not isinstance(row, dict):
        return None
    ex_date = _iso_day(row.get("ex_date"))
    try:
        # in the currency of the fund, the other ones are converted from it
        amount = Dezimal(str(row.get("total_in_tc")))
    except Exception:
        return None
    if ex_date is None or not amount.val.is_finite() or amount <= 0:
        return None
    return InstrumentDividend(
        ex_date=ex_date,
        amount=amount,
        currency=currency,
        pay_date=_iso_day(row.get("pay_date")),
    )


def _safe_str(value: object) -> Optional[str]:
    if isinstance(value, str):
        v = value.strip()
        return v if v else None
    return None
