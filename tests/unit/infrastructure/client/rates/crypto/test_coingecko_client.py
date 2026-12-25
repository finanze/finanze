from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import CryptoAssetsUnavailable
from infrastructure.client.rates.crypto import coingecko_client
from infrastructure.client.rates.crypto.coingecko_client import CoinGeckoClient
from infrastructure.client.rates.crypto.crypto_dataset_client import (
    CryptoDataset,
    CryptoDatasetClient,
    CryptoDatasetCoin,
    CryptoDatasetPlatform,
)


class _StubDatasetClient:
    def __init__(self, dataset):
        self._dataset = dataset

    async def load_coingecko(self, searching=False, retry=True):
        return self._dataset


def _dataset() -> CryptoDataset:
    coins = [
        CryptoDatasetCoin(
            id="ethereum",
            symbol="eth",
            name="Ethereum",
            icon_url=None,
            platforms={},
            prices={"EUR": Dezimal("1701.79")},
        ),
        CryptoDatasetCoin(
            id="bridged-wbtc",
            symbol="wbtc",
            name="Bridged WBTC",
            icon_url=None,
            platforms={},
            prices={},
        ),
    ]
    platforms = {
        "ethereum": CryptoDatasetPlatform(
            provider_id="ethereum", name="Ethereum", icon_url="https://icon.png"
        )
    }
    return CryptoDataset(
        updated_at=datetime.now(timezone.utc), coins=coins, platforms=platforms
    )


def _build_client() -> CoinGeckoClient:
    client = CoinGeckoClient(dataset_client=_StubDatasetClient(_dataset()))
    client._fetch = AsyncMock(side_effect=AssertionError("live API must not be called"))
    return client


class TestLazyCloudCache:
    @pytest.mark.asyncio
    async def test_get_asset_platforms_uses_dataset_without_initialize(self):
        client = _build_client()

        platforms = await client.get_asset_platforms()

        assert "ethereum" in platforms
        assert platforms["ethereum"].name == "Ethereum"
        client._fetch.assert_not_called()

    @pytest.mark.asyncio
    async def test_asset_lookup_uses_dataset_without_initialize(self):
        client = _build_client()

        results = await client.asset_lookup(symbol="eth")

        assert len(results) == 1
        assert results[0].symbol == "ETH"
        client._fetch.assert_not_called()


class TestAssetLookupWithOutdatedList:
    @staticmethod
    def _client(new_coin: str | None = None) -> CoinGeckoClient:
        old, new = _dataset(), _dataset()
        old.updated_at -= timedelta(days=10)
        if new_coin:
            new.coins[0].symbol = new_coin
        client = _build_client()
        client._dataset_client = AsyncMock()
        client._dataset_client.load_coingecko.side_effect = (
            lambda searching=False, retry=True: old if searching else new
        )
        return client

    @pytest.mark.asyncio
    async def test_answers_without_waiting_for_the_new_one(self):
        client = self._client()

        results = await client.asset_lookup(symbol="eth")

        assert [r.symbol for r in results] == ["ETH"]
        for call in client._dataset_client.load_coingecko.await_args_list:
            assert call.kwargs["searching"] is True

    @pytest.mark.asyncio
    async def test_waits_for_the_new_one_when_nothing_matches(self):
        client = self._client(new_coin="new")

        results = await client.asset_lookup(symbol="new")

        assert [r.symbol for r in results] == ["NEW"]

    @pytest.mark.asyncio
    async def test_says_when_there_is_no_list_at_all(self):
        client = _build_client()
        client._dataset_client = _StubDatasetClient(None)

        with pytest.raises(CryptoAssetsUnavailable):
            await client.asset_lookup(name="ether")

    @pytest.mark.asyncio
    async def test_does_not_retry_the_live_api_while_someone_waits(self, monkeypatch):
        http_get = AsyncMock(side_effect=httpx.ConnectError("offline"))
        monkeypatch.setattr(coingecko_client, "http_get_with_backoff", http_get)
        outdated = _dataset()
        outdated.updated_at -= timedelta(days=30)

        client = CoinGeckoClient(dataset_client=_StubDatasetClient(outdated))
        assert await client.asset_lookup(symbol="new") == []
        client = CoinGeckoClient(dataset_client=_StubDatasetClient(None))
        with pytest.raises(CryptoAssetsUnavailable):
            await client.asset_lookup(symbol="new")

        assert {call.kwargs["max_retries"] for call in http_get.await_args_list} == {0}

    @pytest.mark.asyncio
    async def test_a_failed_list_is_asked_for_once_per_search(self):
        dataset_client = CryptoDatasetClient()
        dataset_client._session = AsyncMock()
        dataset_client._session.get.side_effect = httpx.ConnectError("down")
        client = CoinGeckoClient(dataset_client=dataset_client)
        client._fetch = AsyncMock(
            side_effect=lambda path, **_: (
                [{"id": "ethereum", "symbol": "eth", "name": "Ethereum"}]
                if path == "/coins/list"
                else [{"id": "ethereum", "name": "Ethereum"}]
            )
        )

        results = await client.asset_lookup(symbol="eth")

        assert [r.symbol for r in results] == ["ETH"]
        dataset_client._session.get.assert_awaited_once()


class TestGetPrices:
    @pytest.mark.asyncio
    async def test_known_symbols_are_priced_by_id(self):
        client = _build_client()
        client._fetch = AsyncMock(return_value={"ethereum": {"eur": 1701.79}})

        prices = await client.get_prices(["eth"], ["EUR"])

        assert prices == {"ETH": {"EUR": Dezimal("1701.79")}}
        params = client._fetch.await_args.kwargs["params"]
        assert params["ids"] == "ethereum"
        assert "symbols" not in params

    @pytest.mark.asyncio
    async def test_unknown_symbols_keep_the_symbols_param(self):
        client = _build_client()
        client._fetch = AsyncMock(return_value={"tok": {"eur": 1.5}})

        prices = await client.get_prices(["tok"], ["EUR"])

        assert prices == {"TOK": {"EUR": Dezimal("1.5")}}
        params = client._fetch.await_args.kwargs["params"]
        assert params["symbols"] == "tok"
        assert "ids" not in params

    @pytest.mark.asyncio
    async def test_symbols_without_dataset_price_keep_the_symbols_param(self):
        client = _build_client()
        client._fetch = AsyncMock(return_value={"wbtc": {"eur": 57000}})

        prices = await client.get_prices(["wbtc"], ["EUR"])

        assert prices == {"WBTC": {"EUR": Dezimal("57000")}}
        assert client._fetch.await_args.kwargs["params"]["symbols"] == "wbtc"

    @pytest.mark.asyncio
    async def test_mixed_symbols_use_both_paths(self):
        client = _build_client()
        client._fetch = AsyncMock(
            side_effect=[
                {"ethereum": {"eur": 1701.79}},
                {"tok": {"eur": 1.5}},
            ]
        )

        prices = await client.get_prices(["eth", "tok"], ["EUR"])

        assert prices == {
            "ETH": {"EUR": Dezimal("1701.79")},
            "TOK": {"EUR": Dezimal("1.5")},
        }
        used = [call.kwargs["params"] for call in client._fetch.await_args_list]
        assert used[0]["ids"] == "ethereum"
        assert used[1]["symbols"] == "tok"

    @pytest.mark.asyncio
    async def test_falls_back_to_symbols_without_dataset(self):
        client = CoinGeckoClient(dataset_client=_StubDatasetClient(None))
        client._fetch = AsyncMock(return_value={"eth": {"eur": 1701.79}})

        prices = await client.get_prices(["eth"], ["EUR"])

        assert prices == {"ETH": {"EUR": Dezimal("1701.79")}}
        assert client._fetch.await_args.kwargs["params"]["symbols"] == "eth"


class TestGetMarketChart:
    @pytest.mark.asyncio
    async def test_get_market_chart_by_address_uses_range_endpoint(self):
        client = _build_client()
        response = {
            "prices": [[1735689600000, 1.0005]],
            "market_caps": [[1735689600000, 1000000]],
            "total_volumes": [[1735689600000, 50000]],
        }
        client._fetch = AsyncMock(return_value=response)

        result = await client.get_market_chart_by_address(
            " ethereum ",
            " 0xA0b86991c6218b36c1d19d4a2e9eb0ce3606eb48 ",
            " EUR ",
            date(2025, 1, 1),
            date(2025, 1, 31),
        )

        assert result is response
        client._fetch.assert_awaited_once_with(
            "/coins/ethereum/contract/0xA0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
            "/market_chart/range",
            params={
                "vs_currency": "eur",
                "from": "2025-01-01",
                "to": "2025-01-31",
                "precision": "full",
            },
            timeout=client.TIMEOUT,
        )

    @pytest.mark.asyncio
    async def test_get_market_chart_by_address_can_omit_precision(self):
        client = _build_client()
        client._fetch = AsyncMock(return_value={})

        await client.get_market_chart_by_address(
            "ethereum",
            "0xabc",
            "usd",
            date(2025, 1, 1),
            date(2025, 1, 2),
            precision=None,
            timeout=3,
        )

        assert client._fetch.await_args.kwargs == {
            "params": {
                "vs_currency": "usd",
                "from": "2025-01-01",
                "to": "2025-01-02",
            },
            "timeout": 3,
        }
