from __future__ import annotations

import logging
from typing import Optional, TypeVar

from application.ports.instrument_info_provider import InstrumentInfoProvider
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.instrument import (
    InstrumentDataRequest,
    InstrumentInfo,
    InstrumentOverview,
    InstrumentType,
)
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    without_repeated,
)
from domain.money import in_main_units

_Quoted = TypeVar("_Quoted", InstrumentInfo, InstrumentOverview)

MAX_INSTRUMENTS_RETURNED = 15


class InstrumentProviderAdapter(InstrumentInfoProvider):
    def __init__(self, enabled_clients: Optional[list[str]] = None):
        if enabled_clients is None:
            enabled_clients = [
                "ft",
                "yf",
                "finect",
                "qf",
                "tv",
                "ee",
                "je",
                "jeh",
                "le",
            ]

        self._clients_enabled = {name.lower() for name in enabled_clients}
        self._log = logging.getLogger(__name__)

        self._ft = None
        self._yf = None
        self._finect = None
        self._qf = None
        self._tv = None
        self._ee = None
        self._je = None
        self._jeh = None
        self._le = None

        if "ft" in self._clients_enabled:
            from infrastructure.client.instrument.ft_client import FtClient

            self._ft = FtClient()

        if "yf" in self._clients_enabled:
            from infrastructure.client.instrument.yfinance_client import YFinanceClient

            self._yf = YFinanceClient()

        if "finect" in self._clients_enabled:
            from infrastructure.client.instrument.finect_client import FinectClient

            self._finect = FinectClient()

        if "qf" in self._clients_enabled:
            from infrastructure.client.instrument.quefondos_client import (
                QueFondosClient,
            )

            self._qf = QueFondosClient()

        if "tv" in self._clients_enabled:
            from infrastructure.client.instrument.tradingview_client import (
                TradingViewClient,
            )

            self._tv = TradingViewClient()

        if "ee" in self._clients_enabled:
            from infrastructure.client.instrument.extraetf_client import ExtraEtfClient

            self._ee = ExtraEtfClient()

        if "je" in self._clients_enabled:
            from infrastructure.client.instrument.jetf_client import JustEtfClient

            self._je = JustEtfClient()

        if "jeh" in self._clients_enabled:
            from infrastructure.client.instrument.justetf_history_client import (
                JustEtfHistoryClient,
            )

            self._jeh = JustEtfHistoryClient()

        if "le" in self._clients_enabled:
            from infrastructure.client.instrument.local_etf_client import LocalEtfClient

            self._le = LocalEtfClient()

    async def lookup(self, request: InstrumentDataRequest) -> list[InstrumentOverview]:
        query = request.isin or request.ticker or request.name
        if not query:
            return []

        try:
            if request.type == InstrumentType.STOCK:
                results = await self._stock_search(request)
            else:
                results = await self._fund_etf_search(request)
        except Exception:
            self._log.exception(
                "InstrumentProviderAdapter lookup failed, returning empty list"
            )
            return []

        return [
            self._in_main_units(overview)
            for overview in results[:MAX_INSTRUMENTS_RETURNED]
        ]

    async def _stock_search(
        self, request: InstrumentDataRequest
    ) -> list[InstrumentOverview]:
        if self._tv is not None:
            try:
                results = await self._tv.search(request)
                if results:
                    return results
                self._log.debug(
                    "TradingViewClient returned no results, falling back to YFinanceClient"
                )
            except Exception:
                self._log.exception(
                    "TradingViewClient search failed, falling back to YFinanceClient"
                )

        if self._yf is not None:
            return await self._yf.lookup(request)

        return []

    async def _fund_etf_search(
        self, request: InstrumentDataRequest
    ) -> list[InstrumentOverview]:
        if self._finect is not None:
            try:
                results = await self._finect.search(request)
                if results:
                    return results
                self._log.debug(
                    "FinectClient returned no results, falling back to QueFondosClient/FtClient"
                )
            except Exception:
                self._log.exception(
                    "FinectClient search failed, falling back to QueFondosClient/FtClient"
                )

        if request.type == InstrumentType.MUTUAL_FUND and self._qf is not None:
            try:
                results = await self._qf.search(request)
                if results:
                    return results
                self._log.debug(
                    "QueFondosClient returned no results, falling back to FtClient"
                )
            except Exception:
                self._log.exception(
                    "QueFondosClient search failed, falling back to FtClient"
                )

        if self._ft is not None:
            try:
                results = await self._ft.search(request)
                if results:
                    return results
                self._log.debug(
                    "FtClient returned no results, falling back to ExtraEtfClient/YFinanceClient"
                )
            except Exception:
                self._log.exception(
                    "FtClient search failed, falling back to ExtraEtfClient/YFinanceClient"
                )

        if request.type == InstrumentType.ETF and self._ee is not None:
            try:
                results = await self._ee.search(request)
                if results:
                    return results
                self._log.debug(
                    "ExtraEtfClient returned no results, falling back to YFinanceClient"
                )
            except Exception:
                self._log.exception(
                    "ExtraEtfClient search failed, falling back to YFinanceClient"
                )

        if self._yf is not None:
            try:
                results = await self._yf.lookup(request)
                if results:
                    return results
            except Exception:
                if request.type == InstrumentType.ETF:
                    self._log.exception(
                        "YFinanceClient lookup failed for ETF, falling back to LocalEtfClient"
                    )
                else:
                    self._log.exception(
                        "YFinanceClient lookup failed, returning empty list"
                    )
                    return []

        if request.type == InstrumentType.ETF and self._le is not None:
            try:
                return await self._le.search(request)
            except Exception:
                self._log.exception(
                    "LocalEtfClient search failed, returning empty list"
                )

        return []

    async def get_info(
        self, request: InstrumentDataRequest
    ) -> Optional[InstrumentInfo]:
        query = request.isin or request.ticker or request.name
        if not query:
            return None

        try:
            if request.type != InstrumentType.STOCK:
                info = await self._get_instrument_info(query, request.type)
            elif self._yf is not None:
                info = await self._yf.get_instrument_info(query, request.type)
            else:
                return None
        except Exception:
            self._log.exception(
                "InstrumentProviderAdapter get_info failed, returning None"
            )
            return None

        if info is None:
            return None

        return self._in_main_units(info)

    def _history_chain(
        self, instrument_type: InstrumentType, preferred_source: Optional[str]
    ) -> list[tuple[str, object]]:
        if instrument_type == InstrumentType.STOCK:
            chain = [("yfinance", self._yf)]
        elif instrument_type == InstrumentType.ETF:
            chain = [
                ("finect", self._finect),
                ("justetf", self._jeh),
                ("yfinance", self._yf),
            ]
        else:
            chain = [("finect", self._finect), ("yfinance", self._yf)]

        chain = [(source, client) for source, client in chain if client is not None]
        chain.sort(key=lambda entry: entry[0] != preferred_source)
        return chain

    async def get_history(
        self,
        request: InstrumentDataRequest,
        from_date,
        to_date,
        preferred_symbol=None,
        preferred_source=None,
    ):
        failed = False
        for source, client in self._history_chain(request.type, preferred_source):
            symbol = preferred_symbol if source == preferred_source else None
            try:
                points, resolved, resolved_source = await client.get_history(
                    request, from_date, to_date, symbol
                )
                if points:
                    return points, resolved, resolved_source
                self._log.debug("%s returned no history, trying next provider", source)
            except Exception:
                failed = True
                self._log.exception(
                    "%s get_history failed, trying next provider", source
                )
        if failed:
            raise InstrumentProviderUnavailable(
                request.isin or request.ticker or request.name or ""
            )
        return [], None, None

    async def get_splits(
        self,
        request: InstrumentDataRequest,
        from_date,
        to_date,
        preferred_symbol=None,
        preferred_source=None,
    ):
        if self._yf is None:
            return None
        try:
            return await self._yf.get_splits(
                request,
                from_date,
                to_date,
                preferred_symbol if preferred_source == "yfinance" else None,
            )
        except Exception:
            self._log.exception(
                "InstrumentProviderAdapter get_splits failed, returning None"
            )
            return None

    async def get_dividends(
        self,
        request: InstrumentDataRequest,
        from_date,
        preferred_symbol=None,
        preferred_source=None,
    ):
        failed = False
        if request.type == InstrumentType.ETF and request.isin and self._ee is not None:
            try:
                # it knows what the fund announced and when it was paid, while
                # Yahoo converts it to the currency of each listing
                dividends = await self._ee.get_dividends(request.isin)
                if dividends is not None:
                    return await self._with_pay_dates(
                        request,
                        self._normalize_dividends(
                            InstrumentDividends(dividends, "extraetf"), from_date
                        ),
                    )
                self._log.debug("ExtraEtfClient has no dividends, trying YFinance")
            except Exception:
                failed = True
                self._log.exception(
                    "ExtraEtfClient get_dividends failed, trying YFinance"
                )

        if self._yf is not None:
            try:
                found = await self._yf.get_dividends(
                    request,
                    from_date,
                    preferred_symbol if preferred_source == "yfinance" else None,
                )
                if found is not None:
                    found.dividends = without_repeated(found.dividends)
                    return await self._with_pay_dates(
                        request, self._normalize_dividends(found, from_date)
                    )
            except Exception:
                failed = True
                self._log.exception("YFinanceClient get_dividends failed")

        if failed:
            raise InstrumentProviderUnavailable(request.isin or request.ticker or "")
        return None

    async def _with_pay_dates(
        self, request: InstrumentDataRequest, found: InstrumentDividends
    ) -> InstrumentDividends:
        """Yahoo never tells when a dividend was paid, and extraETF not always."""
        if (
            self._tv is None
            or not request.isin
            or all(dividend.pay_date for dividend in found.dividends)
        ):
            return found
        try:
            pay_dates = await self._tv.get_pay_dates(request.isin)
        except Exception:
            self._log.exception(
                "TradingViewClient get_pay_dates failed, leaving them unknown"
            )
            return found
        for dividend in found.dividends:
            if dividend.pay_date is None:
                dividend.pay_date = pay_dates.get(dividend.ex_date)
        return found

    @staticmethod
    def _normalize_dividends(
        found: InstrumentDividends, from_date
    ) -> InstrumentDividends:
        dividends = []
        for dividend in found.dividends:
            if dividend.ex_date < from_date:
                continue
            amount, currency = in_main_units(dividend.amount, dividend.currency)
            dividends.append(
                InstrumentDividend(
                    ex_date=dividend.ex_date,
                    amount=amount,
                    currency=currency,
                    pay_date=dividend.pay_date,
                )
            )
        return InstrumentDividends(dividends, found.source, found.symbol)

    async def _get_instrument_info(
        self, query: str, instrument_type: InstrumentType
    ) -> Optional[InstrumentInfo]:
        if self._finect is not None:
            try:
                info = await self._finect.get_instrument_info(query, instrument_type)
                if info:
                    return info
                else:
                    self._log.debug(
                        "FinectClient returned no info, falling back to Yfinance"
                    )
            except Exception:
                self._log.exception(
                    "FinectClient get_instrument_info failed, falling back to Yfinance"
                )

        if self._yf is not None:
            try:
                info = await self._yf.get_instrument_info(query, instrument_type)
                if info is not None:
                    return info
                self._log.debug(
                    "YFinanceClient returned no info, falling back to QueFondosClient/JustEtfClient"
                )
            except Exception:
                self._log.exception(
                    "YFinanceClient get_instrument_info failed, falling back to QueFondosClient/JustEtfClient"
                )

        if instrument_type == InstrumentType.MUTUAL_FUND:
            if self._qf is None:
                return None
            return await self._qf.get_instrument_info(query, instrument_type)

        if self._je is not None:
            try:
                res = await self._je.get_instrument_info(query, instrument_type)
                if res is not None and res.price is not None:
                    return res
                else:
                    self._log.debug(
                        "JustEtfClient returned no usable info, falling back to ExtraEtfClient"
                    )
            except Exception:
                self._log.exception(
                    "JustEtfClient get_instrument_info failed, falling back to ExtraEtfClient"
                )

        if self._ee is not None:
            return await self._ee.get_instrument_info(query, instrument_type)
        return None

    @staticmethod
    def _in_main_units(quoted: _Quoted) -> _Quoted:
        if quoted.currency:
            quoted.price, quoted.currency = in_main_units(quoted.price, quoted.currency)
        return quoted
