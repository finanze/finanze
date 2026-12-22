from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from infrastructure.client.entity.financial.wecity.wecity_fetcher import WecityFetcher


def _make_fetcher(investments):
    bodies = {
        "/customers/me/wallet": {"return": {"LW": {"balance": 12345}}},
        "/customers/me/invests-all": {"return": {"data": investments}},
        "/customers/me/transactions": {"return": []},
    }

    async def request(_method, url):
        response = MagicMock(ok=True)
        path = url.removeprefix(fetcher._client.BASE_URL)
        response.json = AsyncMock(return_value=bodies[path])
        return response

    fetcher = WecityFetcher()
    fetcher._client._session = MagicMock(request=request)
    return fetcher


@pytest_asyncio.fixture(autouse=True)
async def _clear_client_cache():
    yield
    await WecityFetcher()._client.get_investments.cache.clear()


class TestUserWhoNeverInvested:
    @pytest.mark.asyncio
    async def test_position_keeps_the_wallet(self):
        position = await _make_fetcher([]).global_position()

        assert position.products[ProductType.ACCOUNT].entries[0].total == Dezimal(
            "123.45"
        )
        assert position.products[ProductType.REAL_ESTATE_CF].entries == []

    @pytest.mark.asyncio
    async def test_historic_is_empty(self):
        fetcher = _make_fetcher([])

        transactions = await fetcher.transactions(set(), FetchOptions())
        historical = await fetcher.historical_position()

        assert transactions.investment == []
        assert historical.positions[ProductType.REAL_ESTATE_CF].entries == []


@pytest.mark.asyncio
async def test_populated_list_is_not_taken_as_no_investments():
    with pytest.raises(AttributeError):
        await _make_fetcher([{"id": 1}]).historical_position()
