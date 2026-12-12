import logging
from datetime import datetime
from typing import Optional

from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.historic_metal_price_provider import HistoricMetalPriceProvider
from dateutil.tz import tzlocal
from domain.commodity_price import CommodityPriceRequest, CommodityPriceSuggestion
from domain.exchange_rate import FX_HISTORY_BASE
from domain.use_cases.get_commodity_price import GetCommodityPrice


class GetCommodityPriceImpl(GetCommodityPrice):
    """The price of a metal on a past day from the published history, to
    suggest what a piece bought that day cost. A currency the history is not
    published in is converted from euros at that day's reference rate, never
    at today's."""

    def __init__(
        self,
        historic_metal_price_provider: HistoricMetalPriceProvider,
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider],
    ):
        self._metals = historic_metal_price_provider
        self._fx = historic_exchange_rate_provider
        self._log = logging.getLogger(__name__)

    async def execute(
        self, request: CommodityPriceRequest
    ) -> Optional[CommodityPriceSuggestion]:
        currency = (request.currency or "").strip().upper()
        if len(currency) != 3:
            return None
        # today's price is the current one, which the app already has
        if request.day >= datetime.now(tzlocal()).date():
            return None
        try:
            rates = await self._metals.get_partial_historic_rates(request.commodity)
        except Exception:
            self._log.exception("Could not load the %s history", request.commodity)
            return None
        if rates is None:
            return None
        quote_date = rates.quote_day(request.day)
        if quote_date is None:
            return None

        price = rates.price_on(request.day, currency)
        if price is None:
            base = rates.price_on(request.day, FX_HISTORY_BASE)
            units = await self._units_per_eur(currency, quote_date)
            if base is None or units is None:
                return None
            price = base * units
        return CommodityPriceSuggestion(
            day=request.day,
            quote_date=quote_date,
            price=price,
            currency=currency,
            unit=rates.unit,
        )

    async def _units_per_eur(self, currency: str, day):
        if self._fx is None:
            return None
        try:
            history = await self._fx.get_historic_rates({currency})
        except Exception:
            self._log.exception("Could not load historic exchange rates")
            return None
        if history is None:
            return None
        return history.units_per_eur(currency, day)
