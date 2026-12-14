from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from dateutil.tz import tzlocal

from application.use_cases.get_commodity_price import GetCommodityPriceImpl
from domain.commodity import CommodityType, WeightUnit
from domain.commodity_price import CommodityPriceRequest
from domain.dezimal import Dezimal
from domain.exchange_rate import (
    HistoricExchangeRates,
    HistoricExchangeRateSeries,
    HistoricMetalRates,
)

RATES = HistoricMetalRates(
    unit=WeightUnit.TROY_OUNCE,
    days=(date(2020, 3, 12), date(2020, 3, 13), date(2020, 3, 16)),
    prices={
        "EUR": (Dezimal("1400"), Dezimal("1410"), Dezimal("1420")),
        "USD": (Dezimal("1560"), Dezimal("1570"), Dezimal("1580")),
    },
)
GBP = HistoricExchangeRates(
    series={
        "GBP": HistoricExchangeRateSeries(
            days=(date(2020, 3, 12), date(2020, 3, 13)),
            units_per_eur=(Dezimal("0.88"), Dezimal("0.9")),
        )
    }
)


def _use_case(rates=RATES, fx=GBP, metal_error=None):
    metals = AsyncMock()
    if metal_error:
        metals.get_price_history.side_effect = metal_error
    else:
        metals.get_price_history.return_value = rates
    history = AsyncMock()
    history.get_historic_rates.return_value = fx
    return GetCommodityPriceImpl(metals, history), metals


def _request(day=date(2020, 3, 14), currency="EUR"):
    return CommodityPriceRequest(
        commodity=CommodityType.GOLD, day=day, currency=currency
    )


class TestGetCommodityPrice:
    @pytest.mark.asyncio
    async def test_uses_the_last_trading_day(self):
        use_case, metals = _use_case()

        answer = await use_case.execute(_request())
        suggestion = answer.suggestion

        assert answer.available is True
        assert answer.history_from == date(2020, 3, 12)
        assert suggestion.quote_date == date(2020, 3, 13)
        assert suggestion.price == Dezimal("1410")
        assert suggestion.currency == "EUR"
        assert suggestion.unit == WeightUnit.TROY_OUNCE
        metals.get_price_history.assert_awaited_once_with(CommodityType.GOLD)

    @pytest.mark.asyncio
    async def test_reads_a_published_currency_directly(self):
        use_case, _ = _use_case()

        suggestion = (await use_case.execute(_request(currency="usd"))).suggestion

        assert suggestion.price == Dezimal("1570")
        assert suggestion.currency == "USD"

    @pytest.mark.asyncio
    async def test_converts_other_currencies_at_that_days_rate(self):
        use_case, _ = _use_case()

        suggestion = (await use_case.execute(_request(currency="GBP"))).suggestion

        assert suggestion.price == Dezimal("1410") * Dezimal("0.9")
        assert suggestion.currency == "GBP"

    @pytest.mark.asyncio
    async def test_without_that_days_rate_the_price_is_unavailable(self):
        use_case, _ = _use_case(fx=HistoricExchangeRates())

        answer = await use_case.execute(_request(currency="GBP"))

        assert answer.suggestion is None
        assert answer.available is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "request_",
        [
            _request(day=date(2020, 1, 2)),
            _request(day=date(2020, 4, 30)),
            _request(currency="EURO"),
            _request(day=datetime.now(tzlocal()).date()),
            _request(day=datetime.now(tzlocal()).date() + timedelta(days=3)),
        ],
    )
    async def test_says_nothing_rather_than_something_wrong(self, request_):
        use_case, _ = _use_case()

        answer = await use_case.execute(request_)

        assert answer.suggestion is None
        assert answer.available is True

    @pytest.mark.asyncio
    async def test_an_unloaded_history_is_told_apart_from_a_missing_day(self):
        use_case, _ = _use_case(rates=None)
        assert (await use_case.execute(_request())).available is False

        failing, _ = _use_case(metal_error=RuntimeError("offline"))
        assert (await failing.execute(_request())).available is False

        before, _ = _use_case()
        answer = await before.execute(_request(day=date(2020, 1, 2)))
        assert answer.available is True
        assert answer.history_from == date(2020, 3, 12)
