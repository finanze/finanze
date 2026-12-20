import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from application.ports.crypto_price_history_provider import (
    CryptoPriceHistoryProvider,
)
from application.ports.gains_timeline_port import GainsTimelinePort
from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.instrument_history_provider import InstrumentHistoryProvider
from application.ports.instrument_info_provider import InstrumentInfoProvider
from application.ports.instrument_price_history_port import InstrumentPriceHistoryPort
from application.use_cases.instrument_history_common import InstrumentHistoryLoader
from dateutil.tz import tzlocal
from domain.crypto_price_history import (
    CRYPTO_HISTORY_CURRENCY,
    CryptoDailyClose,
    is_settled,
)
from domain.dezimal import Dezimal
from domain.exception.exceptions import InstrumentProviderUnavailable
from domain.gains_timeline import GainsAssetFilter
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentPricePoint
from domain.instrument_price import (
    PRICE_MAX_STALENESS_DAYS,
    InstrumentPriceRequest,
    InstrumentPriceSuggestion,
)
from domain.manual_holdings import HOLDING_PRODUCT_TYPES, holding_asset_key
from domain.manual_lots import split_factor_from
from domain.use_cases.get_instrument_price import GetInstrumentPrice

# providers whose prices come in the currency they say: yfinance reads it from
# the listing, justETF converts the series to the currency it is asked for
_LABELLED_SOURCES = {"yfinance", "justetf"}
# Finect labels its series with the currency it was asked for, so the label
# only holds when the instrument's own currency confirms it
_CONFIRMED_SOURCES = {"finect"}
# providers known to report closes in today's units after a split
_SPLIT_ADJUSTED_SOURCES = {"yfinance"}
# after the source of a cached price that is not a close
_APPROXIMATE = "approximate"


def _today() -> date:
    return datetime.now(tzlocal()).date()


def _pence(currency: str) -> bool:
    return (
        len(currency) >= 3
        and currency[:2].upper() == "GB"
        and (currency[-1] in ("p", "P") or currency[-1].upper() == "X")
    )


class GetInstrumentPriceImpl(GetInstrumentPrice):
    """The close of a stock, ETF, fund or coin on a day, to suggest as the price of a
    purchase or sale. Reads the price cache the gains timeline keeps and fills
    it the same way, and says nothing rather than something wrong: the
    currency has to be known, a split after the day has to be accounted for
    and a conversion needs that day's reference rate."""

    def __init__(
        self,
        instrument_history_provider: Optional[InstrumentHistoryProvider],
        instrument_price_history: Optional[InstrumentPriceHistoryPort],
        instrument_info_provider: Optional[InstrumentInfoProvider],
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider],
        gains_timeline_port: Optional[GainsTimelinePort] = None,
        crypto_price_history: Optional[CryptoPriceHistoryProvider] = None,
    ):
        self._history = InstrumentHistoryLoader(
            instrument_history_provider, instrument_price_history
        )
        self._info = instrument_info_provider
        self._fx = historic_exchange_rate_provider
        self._gains_timeline_port = gains_timeline_port
        self._price_cache = instrument_price_history
        self._crypto = crypto_price_history
        self._log = logging.getLogger(__name__)

    async def execute(
        self, request: InstrumentPriceRequest
    ) -> Optional[InstrumentPriceSuggestion]:
        if request.product_type not in HOLDING_PRODUCT_TYPES:
            return None
        currency = (request.currency or "").strip().upper()
        if len(currency) != 3:
            return None
        today = _today()
        # today's price is the current one, which the holding already has
        if request.day >= today:
            return None
        if request.product_type == ProductType.CRYPTO:
            return await self._crypto_price(request, currency)
        isin = (request.isin or "").strip().upper()
        ticker = (request.ticker or "").strip()
        # never look an instrument up by its name: it could be another one
        if not isin and not (request.product_type == ProductType.STOCK_ETF and ticker):
            return None
        asset_key = holding_asset_key(request.product_type, isin, ticker, request.name)
        if request.product_type == ProductType.FUND:
            instrument_type = InstrumentType.MUTUAL_FUND
        elif request.equity_type == EquityType.ETF:
            instrument_type = InstrumentType.ETF
        else:
            instrument_type = InstrumentType.STOCK
        data_request = InstrumentHistoryLoader.request_for(
            asset_key, instrument_type, request.name, currency
        )

        # up to yesterday, so later days of the same instrument need no fetch
        yesterday = today - timedelta(days=1)
        earliest = request.day - timedelta(days=PRICE_MAX_STALENESS_DAYS)
        points = await self._history.history(
            InstrumentHistoryLoader.price_key(request.product_type, asset_key),
            data_request,
            earliest,
            yesterday,
            yesterday,
        )
        point = next(
            (
                point
                for point in reversed(points)
                if earliest <= point.date <= request.day
            ),
            None,
        )
        if point is None:
            return None

        quote = await self._quote(point, data_request)
        if quote is None:
            return None
        quote_price, quote_currency = quote

        factor = await self._split_factor(
            request.product_type, asset_key, data_request, request.day, today
        )
        if factor != 1 and (point.source or "").lower() not in _SPLIT_ADJUSTED_SOURCES:
            return None
        price = await self._convert(
            quote_price * factor, quote_currency, currency, point.date
        )
        if price is None or price <= 0:
            return None
        return InstrumentPriceSuggestion(
            day=request.day,
            quote_date=point.date,
            price=price,
            currency=currency,
            quote_price=quote_price,
            quote_currency=quote_currency,
            source=point.source or "",
        )

    async def _crypto_price(
        self, request: InstrumentPriceRequest, currency: str
    ) -> Optional[InstrumentPriceSuggestion]:
        """Coins are told by the id a provider gave them, never by a symbol that
        others may share, and priced in dollars."""
        close = await self._crypto_close(request.external_ids, request.day)
        if close is None:
            return None
        price = await self._convert(
            close.price, CRYPTO_HISTORY_CURRENCY, currency, close.day
        )
        if price is None or price <= 0:
            return None
        return InstrumentPriceSuggestion(
            day=request.day,
            quote_date=close.day,
            price=price,
            currency=currency,
            quote_price=close.price,
            quote_currency=CRYPTO_HISTORY_CURRENCY,
            source=close.source,
            approximate=close.approximate,
        )

    async def _crypto_close(
        self, external_ids: dict[str, str], day: date
    ) -> Optional[CryptoDailyClose]:
        ids = {provider: value for provider, value in external_ids.items() if value}
        if (
            self._crypto is None
            or not ids
            or not is_settled(day, datetime.now(timezone.utc))
        ):
            return None
        provider, external_id = sorted(ids.items())[0]
        key = f"{ProductType.CRYPTO.value}:{provider}:{external_id}"
        if self._price_cache is not None:
            for point in await self._price_cache.get_history(key, day, day):
                source, _, precision = (point.source or "").partition(":")
                return CryptoDailyClose(
                    day=day,
                    price=point.price,
                    source=source,
                    approximate=precision == _APPROXIMATE,
                )
        try:
            close = await self._crypto.get_close(ids, day)
        except InstrumentProviderUnavailable:
            # it says nothing about the coin, so it is asked again next time
            return None
        if close is not None and self._price_cache is not None:
            await self._price_cache.upsert(
                key,
                [
                    InstrumentPricePoint(
                        date=day, price=close.price, currency=CRYPTO_HISTORY_CURRENCY
                    )
                ],
                source=f"{close.source}:{_APPROXIMATE}"
                if close.approximate
                else close.source,
            )
        return close

    async def _quote(
        self, point: InstrumentPricePoint, request: InstrumentDataRequest
    ) -> Optional[tuple[Dezimal, str]]:
        """The close and the currency it is really in, when that is known."""
        source = (point.source or "").lower()
        price = point.price
        currency = (point.currency or "").strip()
        if _pence(currency):
            currency = "GBP"
            price = price / Dezimal(100)
        currency = currency.upper()
        if len(currency) != 3 or not currency.isalpha() or price <= 0:
            return None
        if source in _LABELLED_SOURCES:
            return price, currency
        if source in _CONFIRMED_SOURCES and self._info is not None:
            try:
                info = await self._info.get_info(request)
            except Exception:
                self._log.exception("Could not confirm the currency of %s", request)
                return None
            own = (info.currency or "").strip().upper() if info else ""
            if own == currency:
                return price, currency
        return None

    async def _split_factor(
        self,
        product_type: ProductType,
        asset_key: str,
        request: InstrumentDataRequest,
        day: date,
        today: date,
    ) -> Dezimal:
        """What turns a close in today's units into the price of a share as
        held on ``day``, from the same splits the holdings follow."""
        splits: dict[date, Dezimal] = {}
        if self._gains_timeline_port is not None:
            for split in await self._gains_timeline_port.get_split_ratios(
                [GainsAssetFilter(product_type=product_type, asset_keys=[asset_key])]
            ):
                if split.asset_key == asset_key and split.ratio > 0:
                    splits[split.day] = split.ratio
        if product_type == ProductType.STOCK_ETF:
            provider_splits = await self._history.splits(
                {asset_key: request},
                {asset_key: (day, today - timedelta(days=1))},
                today,
            )
            for split_day, ratio in provider_splits.get(asset_key, {}).items():
                if ratio > 0:
                    splits.setdefault(split_day, ratio)
        return split_factor_from(splits)(day)

    async def _convert(
        self, price: Dezimal, source: str, target: str, day: date
    ) -> Optional[Dezimal]:
        """``price`` in ``target`` at the reference rate of ``day``, never at
        today's rate."""
        if source == target:
            return price
        if self._fx is None:
            return None
        try:
            rates = await self._fx.get_historic_rates({source, target})
        except Exception:
            self._log.exception("Could not load historic exchange rates")
            return None
        if rates is None:
            return None
        source_units = rates.units_per_eur(source, day)
        target_units = rates.units_per_eur(target, day)
        if not source_units or not target_units:
            return None
        return price / source_units * target_units
