import json
import logging
from datetime import date, timedelta
from typing import Optional

import js
from aiocache import cached

from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import (
    InstrumentDataRequest,
    InstrumentInfo,
    InstrumentOverview,
    InstrumentType,
)
from domain.instrument_exposure import InstrumentComposition
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    InstrumentPricePoint,
    InstrumentSplit,
    dividends_as_paid,
)
from infrastructure.client.instrument.yahoo_profile import yahoo_composition

_LIQUID_EXCHANGES = ("MC", "MI", "XD", "XC", "F", "DE", "AS", "VI", "L")
_STALE_EXCHANGES = ("MU", "HA", "HM", "DU", "SG", "OQX", "MX")
_MAX_DIVIDEND_LISTINGS = 4
_MAX_PROFILE_LISTINGS = 3


class YFinanceClient:
    def __init__(self):
        self._log = logging.getLogger(__name__)

    async def lookup(self, request: InstrumentDataRequest) -> list[InstrumentOverview]:
        query = request.isin or request.ticker or request.name
        if not query:
            return []

        try:
            raw = await js.jsBridge.yahooFinance.lookup(query, request.type.value)
            items = json.loads(raw)
        except Exception:
            self._log.exception("yahooFinance bridge lookup failed")
            return []

        results: list[InstrumentOverview] = []
        for item in items:
            price = item.get("price")
            price = round(Dezimal(price), 2) if price is not None else None

            results.append(
                InstrumentOverview(
                    isin=None,
                    name=item.get("name"),
                    currency=item.get("currency"),
                    symbol=item.get("symbol"),
                    market=item.get("exchange"),
                    price=price,
                    type=self._parse_type(item.get("quoteType")) or request.type,
                )
            )

        return results

    @cached(ttl=60)
    async def get_instrument_info(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[InstrumentInfo]:
        if not query:
            return None

        try:
            raw = await js.jsBridge.yahooFinance.getInstrumentInfo(
                query, instrument_type.value
            )
            data = json.loads(raw)
        except Exception:
            self._log.exception("yahooFinance bridge getInstrumentInfo failed")
            return None

        if data is None:
            return None

        resolved_type = self._parse_type(data.get("type")) or instrument_type

        return InstrumentInfo(
            name=data["name"],
            currency=data["currency"],
            type=resolved_type,
            price=Dezimal(data["price"]),
            symbol=data.get("symbol"),
        )

    @staticmethod
    def _parse_type(value: Optional[str]) -> Optional[InstrumentType]:
        if not value:
            return None
        try:
            return InstrumentType(value)
        except ValueError:
            return None

    @staticmethod
    def _exchange_priority(symbol: str) -> int:
        suffix = symbol.rsplit(".", 1)[-1].upper() if "." in symbol else ""
        if suffix in _LIQUID_EXCHANGES:
            return 0
        if suffix in _STALE_EXCHANGES:
            return 2
        return 1

    @staticmethod
    def _is_liquid(points: list) -> bool:
        if len(points) < 5:
            return True
        distinct = len({point.price for point in points})
        return distinct / len(points) >= 0.5

    @staticmethod
    def _looks_like_isin(query: str) -> bool:
        return (
            len(query) == 12
            and query[:2].isalpha()
            and query[:2].isupper()
            and query[2:].isalnum()
        )

    @staticmethod
    def _looks_like_ticker(query: str) -> bool:
        if not query or len(query) > 12 or YFinanceClient._looks_like_isin(query):
            return False
        return all(char.isalnum() or char in ".-^=" for char in query)

    async def _fetch_history(
        self, symbol: str, from_date, to_date
    ) -> tuple[list, Optional[str]]:
        raw = await js.jsBridge.yahooFinance.getHistory(
            symbol, from_date.isoformat(), to_date.isoformat()
        )
        data = json.loads(raw)
        if data is None:
            raise InstrumentProviderUnavailable(symbol)
        currency = data.get("currency")
        if not currency:
            return [], None
        points = [
            InstrumentPricePoint(
                date=date.fromisoformat(item["date"]),
                price=Dezimal(str(item["price"])),
                currency=currency,
            )
            for item in data.get("points", [])
        ]
        return points, currency

    async def get_history(
        self,
        request: InstrumentDataRequest,
        from_date,
        to_date,
        preferred_symbol: Optional[str] = None,
    ) -> tuple[list, Optional[str], Optional[str]]:
        query = request.isin or request.ticker or request.name
        if not query:
            return [], None, None
        failed = False
        candidates = [preferred_symbol] if preferred_symbol else []
        for wanted in dict.fromkeys((query, request.name)):
            try:
                candidates += await self._symbol_candidates(wanted, request.type)
            except Exception:
                self._log.exception("yahooFinance bridge searchSymbols failed")
                failed = True

        seen: set[str] = set()
        fallback: Optional[tuple[list, str]] = None
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                points, currency = await self._fetch_history(
                    candidate, from_date, to_date
                )
            except Exception:
                self._log.exception("yahooFinance bridge getHistory failed")
                failed = True
                continue
            if not points:
                continue
            if request.currency and currency != request.currency:
                continue
            if self._is_liquid(points):
                return points, candidate, "yfinance"
            if fallback is None:
                fallback = (points, candidate)
        if fallback is not None:
            points, candidate = fallback
            return points, candidate, "yfinance"
        if failed:
            raise InstrumentProviderUnavailable(query)
        return [], None, None

    async def get_splits(
        self,
        request: InstrumentDataRequest,
        from_date,
        to_date,
        preferred_symbol: Optional[str] = None,
    ) -> Optional[list]:
        """None when it does not know the instrument or cannot say."""
        symbol = preferred_symbol
        if not symbol:
            if request.isin or request.ticker:
                candidates = await self._listings(request)
            else:
                candidates = await self._symbol_candidates(request.name, request.type)
            symbol = candidates[0] if candidates else None
        if not symbol:
            return None

        try:
            raw = await js.jsBridge.yahooFinance.getSplits(
                symbol, from_date.isoformat(), to_date.isoformat()
            )
            items = json.loads(raw)
            if items is None:
                return None
            return [
                InstrumentSplit(date=item["date"], ratio=Dezimal(str(item["ratio"])))
                for item in items
                if item.get("ratio") and item["ratio"] > 0
            ]
        except Exception:
            self._log.exception("yahooFinance bridge getSplits failed")
            return None

    async def get_dividends(
        self,
        request: InstrumentDataRequest,
        from_date: date,
        preferred_symbol: Optional[str] = None,
    ) -> Optional[InstrumentDividends]:
        """None when it does not know the instrument."""
        listings = await self._listings(request, preferred_symbol)
        known: Optional[str] = None
        failed = False
        for symbol in listings[:_MAX_DIVIDEND_LISTINGS]:
            try:
                dividends = await self._fetch_dividends(symbol, from_date)
            except Exception:
                self._log.exception("yahooFinance bridge getDividends failed")
                failed = True
                continue
            if dividends:
                return InstrumentDividends(dividends, "yfinance", symbol)
            if dividends is not None:
                known = known or symbol
        if failed and (
            listings != [request.ticker]
            or await self._search_symbols(request.ticker, request.type)
        ):
            raise InstrumentProviderUnavailable(request.isin or request.ticker or "")
        return InstrumentDividends([], "yfinance", known) if known else None

    async def get_composition(self, isin: str) -> Optional[InstrumentComposition]:
        """None when it does not know the company or says nothing of it."""
        symbols = await self._search_symbols(isin, InstrumentType.STOCK)
        for symbol in sorted(symbols, key=self._exchange_priority)[
            :_MAX_PROFILE_LISTINGS
        ]:
            profile = json.loads(await js.jsBridge.yahooFinance.getProfile(symbol))
            if profile is None:
                raise InstrumentProviderUnavailable(symbol)
            composition = yahoo_composition(profile["country"], profile["sector"])
            if composition is not None:
                return composition
        return None

    async def _search_symbols(
        self, query: str, instrument_type: InstrumentType
    ) -> list[str]:
        raw = await js.jsBridge.yahooFinance.searchSymbols(query, instrument_type.value)
        symbols = json.loads(raw)
        if symbols is None:
            raise InstrumentProviderUnavailable(query)
        return symbols

    @cached(ttl=86400)
    async def _symbol_candidates(
        self, query: Optional[str], instrument_type: InstrumentType
    ) -> list[str]:
        if not query:
            return []
        symbols = await self._search_symbols(query, instrument_type)
        if not symbols:
            return [query] if self._looks_like_ticker(query) else []
        return sorted(symbols, key=self._exchange_priority)

    async def _listings(
        self, request: InstrumentDataRequest, preferred_symbol: Optional[str] = None
    ) -> list[str]:
        """The listings of the instrument, the ones its ISIN gives first: they
        say what was announced, not a conversion of it. A ticker is shared by
        others, so only the listings with that same one count."""
        listings: list[str] = []
        if request.isin:
            listings = await self._symbol_candidates(request.isin, request.type)
        if not listings and request.ticker:
            root = request.ticker.split(".")[0].upper()
            candidates = await self._symbol_candidates(request.ticker, request.type)
            listings = [request.ticker] if request.ticker in candidates else []
            listings += [
                symbol
                for symbol in candidates
                if symbol.split(".")[0].upper() == root and symbol not in listings
            ]
        if preferred_symbol and preferred_symbol not in listings:
            listings = [*listings, preferred_symbol]
        return listings

    async def _fetch_dividends(
        self, symbol: str, from_date: date
    ) -> Optional[list[InstrumentDividend]]:
        """None when the listing has nothing in those years. The splits up to
        today are needed, as old dividends are adjusted by them."""
        raw = await js.jsBridge.yahooFinance.getDividends(
            symbol,
            from_date.isoformat(),
            (date.today() + timedelta(days=1)).isoformat(),
        )
        data = json.loads(raw)
        if data is None:
            raise InstrumentProviderUnavailable(symbol)
        if not data["known"] and not data["dividends"]:
            return None
        if data["dividends"] and not data.get("currency"):
            raise InstrumentProviderUnavailable(f"No currency for {symbol}")
        dividends = [
            InstrumentDividend(
                ex_date=date.fromisoformat(item["date"]),
                amount=Dezimal(str(item["amount"])),
                currency=item.get("currency") or data["currency"],
            )
            for item in sorted(data["dividends"], key=lambda item: item["date"])
            if item["amount"] > 0
        ]
        splits = [
            InstrumentSplit(
                date=date.fromisoformat(item["date"]), ratio=Dezimal(str(item["ratio"]))
            )
            for item in data["splits"]
            if item["ratio"] > 0
        ]
        return dividends_as_paid(dividends, splits)
