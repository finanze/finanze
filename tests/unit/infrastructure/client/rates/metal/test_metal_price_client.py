from unittest.mock import AsyncMock

import httpx
import pytest

from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import CommodityExchangeRate
from infrastructure.client.rates.metal.metal_price_client import MetalPriceClient

PRICE = CommodityExchangeRate(
    unit=WeightUnit.TROY_OUNCE, currency="EUR", price=Dezimal("3486.97")
)


def _http_status_error() -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.gold-api.com/price/XAU/EUR")
    return httpx.HTTPStatusError(
        "404 Not Found", request=request, response=httpx.Response(404, request=request)
    )


def _client(commodity: CommodityType, *results) -> tuple[MetalPriceClient, list]:
    client = MetalPriceClient()
    providers = [
        AsyncMock(get_price=AsyncMock(side_effect=[result])) for result in results
    ]
    client.SYMBOL_MAPPINGS[commodity] = providers
    return client, providers


class TestMetalPriceClientFallback:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "failure",
        [_http_status_error(), ValueError("No chart data available"), None],
        ids=["http-error", "bad-body", "no-price"],
    )
    async def test_uses_next_provider_when_one_fails(self, failure):
        client, providers = _client(CommodityType.GOLD, failure, PRICE)

        assert await client.get_price(CommodityType.GOLD) == PRICE
        providers[1].get_price.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_returns_none_when_every_provider_fails(self):
        client, _ = _client(
            CommodityType.SILVER, _http_status_error(), _http_status_error()
        )

        assert await client.get_price(CommodityType.SILVER) is None

    @pytest.mark.asyncio
    async def test_does_not_call_the_fallback_when_the_first_succeeds(self):
        client, providers = _client(CommodityType.GOLD, PRICE, PRICE)

        assert await client.get_price(CommodityType.GOLD) == PRICE
        providers[1].get_price.assert_not_awaited()
