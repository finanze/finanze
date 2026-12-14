from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from domain.commodity import CommodityType, WeightUnit
from domain.commodity_price import CommodityPriceAnswer, CommodityPriceSuggestion
from domain.dezimal import Dezimal
from infrastructure.controller.config import quart
from infrastructure.controller.routes.commodity_price import commodity_price
from infrastructure.controller.routes.save_commodities import save_commodities


def _app():
    return quart(Path("."))


def _register(**extra):
    return {
        "name": "Coin",
        "type": "GOLD",
        "amount": "1",
        "unit": "TROY_OUNCE",
        "initial_investment": "2000",
        "currency": "EUR",
        **extra,
    }


class TestCommodityPriceRoute:
    @pytest.mark.asyncio
    async def test_answers_the_price_of_the_day(self):
        use_case = AsyncMock()
        use_case.execute.return_value = CommodityPriceAnswer(
            suggestion=CommodityPriceSuggestion(
                day=date(2020, 3, 14),
                quote_date=date(2020, 3, 13),
                price=Dezimal("1412.123456789"),
                currency="EUR",
                unit=WeightUnit.TROY_OUNCE,
            ),
            history_from=date(2000, 8, 30),
        )

        async with _app().test_request_context(
            "/?type=GOLD&date=2020-03-14&currency=EUR"
        ):
            response, status = await commodity_price(use_case)

        assert status == 200
        assert await response.get_json() == {
            "suggestion": {
                "date": "2020-03-14",
                "quote_date": "2020-03-13",
                "price": 1412.123457,
                "currency": "EUR",
                "unit": "TROY_OUNCE",
            },
            "available": True,
            "history_from": "2000-08-30",
        }
        request = use_case.execute.await_args.args[0]
        assert request.commodity == CommodityType.GOLD
        assert request.day == date(2020, 3, 14)
        assert request.currency == "EUR"

    @pytest.mark.asyncio
    async def test_a_day_without_a_price_is_not_an_error(self):
        use_case = AsyncMock()
        use_case.execute.return_value = CommodityPriceAnswer(
            history_from=date(2000, 8, 30)
        )

        async with _app().test_request_context(
            "/?type=SILVER&date=1990-03-14&currency=EUR"
        ):
            response, status = await commodity_price(use_case)

        assert status == 200
        assert await response.get_json() == {
            "suggestion": None,
            "available": True,
            "history_from": "2000-08-30",
        }

    @pytest.mark.asyncio
    async def test_an_unavailable_history_says_so(self):
        use_case = AsyncMock()
        use_case.execute.return_value = CommodityPriceAnswer(available=False)

        async with _app().test_request_context(
            "/?type=GOLD&date=2020-03-14&currency=EUR"
        ):
            response, status = await commodity_price(use_case)

        assert status == 200
        assert await response.get_json() == {
            "suggestion": None,
            "available": False,
            "history_from": None,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "query",
        [
            "/?type=RHODIUM&date=2020-03-14&currency=EUR",
            "/?date=2020-03-14&currency=EUR",
            "/?type=GOLD&date=14/03/2020&currency=EUR",
            "/?type=GOLD&date=2020-03-14",
        ],
    )
    async def test_rejects_invalid_queries(self, query):
        use_case = AsyncMock()

        async with _app().test_request_context(query):
            _, status = await commodity_price(use_case)

        assert status == 400
        use_case.execute.assert_not_awaited()


class TestSaveCommoditiesRoute:
    @pytest.mark.asyncio
    async def test_saves_the_purchase_date(self):
        use_case = AsyncMock()

        async with _app().test_request_context(
            "/",
            method="POST",
            json={
                "registers": [
                    _register(purchase_date="2020-03-02"),
                    _register(name="Bar"),
                ]
            },
        ):
            _, status = await save_commodities(use_case)

        assert status == 204
        registers = use_case.execute.await_args.args[0].registers
        assert registers[0].purchase_date == date(2020, 3, 2)
        assert registers[1].purchase_date is None

    @pytest.mark.asyncio
    async def test_passes_the_piece_key_when_given(self):
        use_case = AsyncMock()
        kept = uuid4()

        async with _app().test_request_context(
            "/",
            method="POST",
            json={"registers": [_register(piece_key=str(kept)), _register()]},
        ):
            _, status = await save_commodities(use_case)

        assert status == 204
        registers = use_case.execute.await_args.args[0].registers
        assert registers[0].piece_key == kept
        assert registers[1].piece_key is None

    @pytest.mark.asyncio
    async def test_accepts_the_next_day_for_users_ahead_of_the_server(self):
        use_case = AsyncMock()
        tomorrow = datetime.now(tzlocal()).date() + timedelta(days=1)

        async with _app().test_request_context(
            "/",
            method="POST",
            json={"registers": [_register(purchase_date=tomorrow.isoformat())]},
        ):
            _, status = await save_commodities(use_case)

        assert status == 204

    @pytest.mark.asyncio
    async def test_rejects_a_purchase_in_the_future(self):
        use_case = AsyncMock()
        later = datetime.now(tzlocal()).date() + timedelta(days=2)

        async with _app().test_request_context(
            "/",
            method="POST",
            json={"registers": [_register(purchase_date=later.isoformat())]},
        ):
            response, status = await save_commodities(use_case)

        assert status == 400
        assert (await response.get_json())["code"] == "INVALID_REQUEST"
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_rejects_an_invalid_purchase_date(self):
        use_case = AsyncMock()

        async with _app().test_request_context(
            "/",
            method="POST",
            json={"registers": [_register(purchase_date="March 2020")]},
        ):
            _, status = await save_commodities(use_case)

        assert status == 400
