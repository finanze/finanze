from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from domain.dezimal import Dezimal
from domain.global_position import EquityType, ProductType
from domain.instrument_price import InstrumentPriceSuggestion
from infrastructure.controller.config import quart
from infrastructure.controller.routes.instrument_price import instrument_price


def _app():
    return quart(Path("."))


class TestInstrumentPriceRoute:
    @pytest.mark.asyncio
    async def test_answers_the_close_of_the_day(self):
        use_case = AsyncMock()
        use_case.execute.return_value = InstrumentPriceSuggestion(
            day=date(2023, 3, 12),
            quote_date=date(2023, 3, 10),
            price=Dezimal("34.123456789"),
            currency="EUR",
            quote_price=Dezimal("37.2"),
            quote_currency="USD",
            source="yfinance",
        )

        async with _app().test_request_context(
            "/?product_type=STOCK_ETF&date=2023-03-12&currency=EUR"
            "&isin=US0378331005&ticker=AAPL&name=Apple&equity_type=STOCK"
        ):
            response, status = await instrument_price(use_case)

        assert status == 200
        assert await response.get_json() == {
            "suggestion": {
                "date": "2023-03-12",
                "quote_date": "2023-03-10",
                "price": 34.123457,
                "currency": "EUR",
                "quote_price": 37.2,
                "quote_currency": "USD",
                "source": "yfinance",
                "approximate": False,
            }
        }
        request = use_case.execute.await_args.args[0]
        assert request.product_type == ProductType.STOCK_ETF
        assert request.day == date(2023, 3, 12)
        assert request.isin == "US0378331005"
        assert request.ticker == "AAPL"
        assert request.equity_type == EquityType.STOCK

    @pytest.mark.asyncio
    async def test_a_coin_goes_by_the_id_of_its_provider(self):
        use_case = AsyncMock()
        use_case.execute.return_value = InstrumentPriceSuggestion(
            day=date(2017, 12, 17),
            quote_date=date(2017, 12, 17),
            price=Dezimal("0.0000078123456789"),
            currency="EUR",
            quote_price=Dezimal("0.00001"),
            quote_currency="USD",
            source="defillama",
            approximate=True,
        )

        async with _app().test_request_context(
            "/?product_type=CRYPTO&date=2017-12-17&currency=EUR"
            "&provider=COINGECKO&provider_id=bitcoin"
        ):
            response, status = await instrument_price(use_case)

        assert status == 200
        suggestion = (await response.get_json())["suggestion"]
        assert suggestion["price"] == 0.0000078123457
        assert suggestion["approximate"] is True
        request = use_case.execute.await_args.args[0]
        assert request.external_ids == {"COINGECKO": "bitcoin"}

    @pytest.mark.asyncio
    async def test_no_trustworthy_price_is_not_an_error(self):
        use_case = AsyncMock()
        use_case.execute.return_value = None

        async with _app().test_request_context(
            "/?product_type=FUND&date=2023-03-12&currency=EUR&isin=LU0996182563"
        ):
            response, status = await instrument_price(use_case)

        assert status == 200
        assert await response.get_json() == {"suggestion": None}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "query",
        [
            "product_type=DEPOSIT&date=2023-03-12&currency=EUR",
            "product_type=FUND&date=12/03/2023&currency=EUR",
            "product_type=FUND&date=2023-03-12",
            "product_type=STOCK_ETF&date=2023-03-12&currency=EUR&equity_type=BOND",
            "product_type=CRYPTO&date=2023-03-12&currency=EUR&provider=X&provider_id=btc",
        ],
    )
    async def test_rejects_what_is_not_a_price_question(self, query):
        use_case = AsyncMock()

        async with _app().test_request_context(f"/?{query}"):
            _, status = await instrument_price(use_case)

        assert status == 400
        use_case.execute.assert_not_awaited()
