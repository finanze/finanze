import asyncio
import logging
from datetime import date, timedelta
from typing import Optional

import yfinance as yf
from aiocache import cached
from yfinance.exceptions import YFPricesMissingError, YFTickerMissingError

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

        result = yf.Lookup(query)
        df = None
        if request.type == InstrumentType.MUTUAL_FUND:
            df = result.get_mutualfund()

        elif request.type == InstrumentType.ETF:
            df = result.get_etf()

        elif request.type == InstrumentType.STOCK:
            df = result.get_stock()

        if df is None or df.empty:
            return []

        results: list[InstrumentOverview] = []
        for _, row in df.iterrows():
            names = map(row.get, ("shortName", "longName", "name"))
            name = next(
                (name for name in names if name and isinstance(name, str)), None
            )
            if name is None:
                continue
            symbol = row.name
            currency = row.get("currency")
            market = row.get("exchange")
            price = row.get("regularMarketPrice")
            price = round(Dezimal(price), 2) if price is not None else None

            results.append(
                InstrumentOverview(
                    isin=None,
                    name=name,
                    currency=str(currency) if currency else None,
                    symbol=symbol,
                    market=market,
                    price=price,
                    type=request.type,
                )
            )

        return results

    @cached(ttl=86400)
    async def _resolve_symbol_candidates(
        self, query: str, instrument_type: InstrumentType
    ) -> list[str]:
        symbols = self._search_symbols(query, instrument_type) if query else []
        if not symbols:
            return [query] if self._looks_like_ticker(query) else []
        return sorted(symbols, key=self._exchange_priority)

    @staticmethod
    def _search_symbols(query: str, instrument_type: InstrumentType) -> list[str]:
        result = yf.Lookup(query)
        df = None
        if instrument_type == InstrumentType.MUTUAL_FUND:
            df = result.get_mutualfund()
        elif instrument_type == InstrumentType.ETF:
            df = result.get_etf()
        elif instrument_type == InstrumentType.STOCK:
            df = result.get_stock()

        return [] if df is None or df.empty else list(df.index)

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

    @staticmethod
    def _exchange_priority(symbol: str) -> int:
        suffix = symbol.rsplit(".", 1)[-1].upper() if "." in symbol else ""
        if suffix in _LIQUID_EXCHANGES:
            return 0
        if suffix in _STALE_EXCHANGES:
            return 2
        return 1

    async def _resolve_symbol(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[str]:
        if not query:
            return None

        result = yf.Lookup(query)
        if instrument_type == InstrumentType.MUTUAL_FUND:
            df = result.get_mutualfund()
            if df is not None and not df.empty:
                return df.iloc[0].name

        elif instrument_type == InstrumentType.ETF:
            df = result.get_etf()
            if df is not None and not df.empty:
                return df.iloc[0].name

        elif instrument_type == InstrumentType.STOCK:
            df = result.get_stock()
            if df is not None and not df.empty:
                return df.iloc[0].name

        if self._looks_like_ticker(query):
            return query
        return None

    @cached(ttl=60)
    async def get_instrument_info(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[InstrumentInfo]:
        symbol = await self._resolve_symbol(query, instrument_type)
        if not symbol:
            return None

        try:
            ticker = yf.Ticker(symbol)
        except Exception:
            self._log.exception("invalid ticker %s", symbol)
            return None

        price = None
        currency = None
        quote_type = None

        fast_info = getattr(ticker, "fast_info", None)
        if fast_info:
            price = fast_info.get("last_price")
            currency = fast_info.get("currency")
            quote_type = fast_info.get("quote_type")

        info = getattr(ticker, "info", {}) or {}

        if not price:
            price = info.get("regularMarketPrice") or info.get("previousClose")
        currency = currency or info.get("currency")
        name = info.get("longName") or info.get("shortName") or symbol
        quote_type = quote_type or info.get("quoteType")

        if price is None or currency is None:
            return None

        resolved_type = instrument_type or self._map_quote_type(quote_type)

        return InstrumentInfo(
            name=name,
            currency=str(currency),
            type=resolved_type,
            price=Dezimal(price),
            symbol=symbol,
        )

    @staticmethod
    def _map_quote_type(quote_type: Optional[str]) -> Optional[InstrumentType]:
        if not quote_type:
            return None
        qt = quote_type.upper()
        if qt in ("MUTUALFUND", "FUND"):
            return InstrumentType.MUTUAL_FUND
        if qt == "ETF":
            return InstrumentType.ETF
        if qt == "EQUITY":
            return InstrumentType.STOCK
        return None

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
        candidates = await self._resolve_symbol_candidates(query, request.type)
        if preferred_symbol:
            candidates.insert(0, preferred_symbol)
        if request.name and request.name != query:
            name_candidates = await self._resolve_symbol_candidates(
                request.name, request.type
            )
            candidates.extend(
                candidate
                for candidate in name_candidates
                if candidate not in candidates
            )

        seen: set[str] = set()
        fallback: tuple[list, str] | None = None
        failed = False
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                points = self._fetch_history(candidate, from_date, to_date)
            except Exception:
                self._log.exception("_fetch_history failed for %s", candidate)
                failed = True
                continue
            if not points:
                continue
            currency = self._fetch_currency(candidate)
            if not currency:
                failed = True
                continue
            if request.currency and currency != request.currency:
                continue
            for point in points:
                point.currency = currency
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
                candidates = await self._resolve_symbol_candidates(
                    request.name, request.type
                )
            symbol = candidates[0] if candidates else None
        if not symbol:
            return None

        try:
            ticker = yf.Ticker(symbol)
            history = ticker.history(
                start=from_date, end=to_date, auto_adjust=False, raise_errors=True
            )
        except YFPricesMissingError:
            return []
        except Exception:
            self._log.exception("get_splits failed for %s", symbol)
            return None
        if history is None or history.empty or "Stock Splits" not in history.columns:
            return []
        splits = history["Stock Splits"]
        return [
            InstrumentSplit(date=moment.date(), ratio=Dezimal(str(ratio)))
            for moment, ratio in splits.items()
            if ratio and ratio > 0
        ]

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
                dividends = await asyncio.to_thread(
                    self._fetch_dividends, symbol, from_date
                )
            except Exception:
                self._log.exception("_fetch_dividends failed for %s", symbol)
                failed = True
                continue
            if dividends:
                return InstrumentDividends(dividends, "yfinance", symbol)
            if dividends is not None:
                known = known or symbol
        if failed and (
            listings != [request.ticker]
            or self._search_symbols(request.ticker, request.type)
        ):
            raise InstrumentProviderUnavailable(request.isin or request.ticker or "")
        return InstrumentDividends([], "yfinance", known) if known else None

    async def get_composition(self, isin: str) -> Optional[InstrumentComposition]:
        """None when it does not know the company or says nothing of it."""
        return await asyncio.to_thread(self._fetch_composition, isin)

    @classmethod
    def _fetch_composition(cls, isin: str) -> Optional[InstrumentComposition]:
        symbols = cls._search_symbols(isin, InstrumentType.STOCK)
        for symbol in sorted(symbols, key=cls._exchange_priority)[
            :_MAX_PROFILE_LISTINGS
        ]:
            info = yf.Ticker(symbol).info or {}
            composition = yahoo_composition(info.get("country"), info.get("sector"))
            if composition is not None:
                return composition
        return None

    async def _listings(
        self, request: InstrumentDataRequest, preferred_symbol: Optional[str] = None
    ) -> list[str]:
        """The listings of the instrument, the ones its ISIN gives first: they
        say what was announced, not a conversion of it. A ticker is shared by
        others, so only the listings with that same one count."""
        listings: list[str] = []
        if request.isin:
            listings = await self._resolve_symbol_candidates(request.isin, request.type)
        if not listings and request.ticker:
            root = request.ticker.split(".")[0].upper()
            candidates = await self._resolve_symbol_candidates(
                request.ticker, request.type
            )
            listings = [request.ticker] if request.ticker in candidates else []
            listings += [
                symbol
                for symbol in candidates
                if symbol.split(".")[0].upper() == root and symbol not in listings
            ]
        if preferred_symbol and preferred_symbol not in listings:
            listings = [*listings, preferred_symbol]
        return listings

    @staticmethod
    def _fetch_dividends(
        symbol: str, from_date: date
    ) -> Optional[list[InstrumentDividend]]:
        """None when the listing has nothing in those years. The splits up to
        today are needed, as old dividends are adjusted by them."""
        ticker = yf.Ticker(symbol)
        try:
            history = ticker.history(
                start=from_date,
                end=date.today() + timedelta(days=1),
                auto_adjust=False,
                raise_errors=True,
            )
        except YFPricesMissingError:
            return None
        if history is None or history.empty or "Dividends" not in history.columns:
            return None
        currency = (ticker.history_metadata or {}).get("currency")
        if not currency:
            raise InstrumentProviderUnavailable(f"No currency for {symbol}")
        paid_in = YFinanceClient._dividend_currencies(ticker)
        dividends = [
            InstrumentDividend(
                ex_date=moment.date(),
                amount=Dezimal(str(amount)),
                currency=paid_in.get(moment.date()) or str(currency),
            )
            for moment, amount in history["Dividends"].items()
            if amount and amount > 0
        ]
        splits = [
            InstrumentSplit(date=moment.date(), ratio=Dezimal(str(ratio)))
            for moment, ratio in history["Stock Splits"].items()
            if ratio and ratio > 0
        ]
        return dividends_as_paid(dividends, splits)

    @staticmethod
    def _dividend_currencies(ticker) -> dict[date, str]:
        """Of the few dividends paid in another currency than the listing's.
        yfinance knows them but leaves them out of the history it returns."""
        raw = getattr(getattr(ticker, "_price_history", None), "_dividends", None)
        if "currency" not in getattr(raw, "columns", ()):
            return {}
        return {
            moment.date(): currency
            for moment, currency in raw["currency"].items()
            if currency
        }

    @staticmethod
    def _is_liquid(points: list) -> bool:
        if len(points) < 5:
            return True
        distinct = len({point.price for point in points})
        return distinct / len(points) >= 0.5

    def _fetch_history(self, symbol: str, from_date, to_date) -> list:
        import math

        from domain.instrument_history import InstrumentPricePoint

        ticker = yf.Ticker(symbol)
        hidden = yf.config.debug.hide_exceptions
        # or not being able to ask for its timezone looks like a missing ticker
        yf.config.debug.hide_exceptions = False
        try:
            history = ticker.history(
                start=from_date, end=to_date, auto_adjust=False, raise_errors=True
            )
        except YFTickerMissingError:
            return []
        finally:
            yf.config.debug.hide_exceptions = hidden
        if history is None or history.empty:
            return []

        points = []
        for moment, row in history.iterrows():
            close = row.get("Close")
            if close is None:
                continue
            try:
                if not math.isfinite(float(close)):
                    continue
            except (TypeError, ValueError):
                continue
            points.append(
                InstrumentPricePoint(
                    date=moment.date(),
                    price=Dezimal(str(close)),
                    currency="",
                )
            )
        return points

    @staticmethod
    def _fetch_currency(symbol: str) -> Optional[str]:
        try:
            ticker = yf.Ticker(symbol)
        except Exception:
            return None
        fast_info = getattr(ticker, "fast_info", None)
        currency = fast_info.get("currency") if fast_info else None
        if currency:
            return str(currency)
        try:
            info = getattr(ticker, "info", {}) or {}
        except Exception:
            return None
        currency = info.get("currency")
        return str(currency) if currency else None
