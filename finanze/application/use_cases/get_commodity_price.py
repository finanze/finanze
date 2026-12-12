import logging
from datetime import datetime
from typing import Optional

from application.ports.historic_exchange_rate_provider import (
    HistoricExchangeRateProvider,
)
from application.ports.metal_price_history_provider import MetalPriceHistoryProvider
from dateutil.tz import tzlocal
from domain.commodity_price import (
    CommodityPriceAnswer,
    CommodityPriceRequest,
    CommodityPriceSuggestion,
)
from domain.exchange_rate import FX_HISTORY_BASE
from domain.use_cases.get_commodity_price import GetCommodityPrice


class GetCommodityPriceImpl(GetCommodityPrice):
    """The price of a metal on a past day from the published history, to
    suggest what a piece bought that day cost. A currency the history is not
    published in is converted from euros at that day's reference rate, never
    at today's."""

    def __init__(
        self,
        metal_price_history_provider: MetalPriceHistoryProvider,
        historic_exchange_rate_provider: Optional[HistoricExchangeRateProvider],
    ):
        self._metals = metal_price_history_provider
        self._fx = historic_exchange_rate_provider
        self._log = logging.getLogger(__name__)

    async def execute(self, request: CommodityPriceRequest) -> CommodityPriceAnswer:
        currency = (request.currency or "").strip().upper()
        if len(currency) != 3:
            return CommodityPriceAnswer()
        # today's price is the current one, which the app already has
        if request.day >= datetime.now(tzlocal()).date():
            return CommodityPriceAnswer()
        try:
            rates = await self._metals.get_price_history(request.commodity)
        except Exception:
            self._log.exception("Could not load the %s history", request.commodity)
            rates = None
        if rates is None or not rates.days:
            return CommodityPriceAnswer(available=False)
        history_from = rates.days[0]
        quote_date = rates.quote_day(request.day)
        if quote_date is None:
            return CommodityPriceAnswer(history_from=history_from)

        price = rates.price_on(request.day, currency)
        if price is None:
            base = rates.price_on(request.day, FX_HISTORY_BASE)
            units = await self._units_per_eur(currency, quote_date)
            if base is None:
                return CommodityPriceAnswer(history_from=history_from)
            if units is None:
                # the reference rate of the day could not be loaded
                return CommodityPriceAnswer(available=False, history_from=history_from)
            price = base * units
        return CommodityPriceAnswer(
            suggestion=CommodityPriceSuggestion(
                day=request.day,
                quote_date=quote_date,
                price=price,
                currency=currency,
                unit=rates.unit,
            ),
            history_from=history_from,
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
