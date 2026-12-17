from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from application.use_cases.get_crypto_asset_details import GetCryptoAssetDetailsImpl
from application.use_cases.search_crypto_assets import SearchCryptoAssetsImpl
from domain.crypto import (
    AvailableCryptoAsset,
    AvailableCryptoAssetsRequest,
    CryptoAsset,
    CryptoAssetDetails,
    CryptoCurrencyType,
    normalize_contract_address,
)
from domain.dezimal import Dezimal
from domain.external_integration import ExternalIntegrationId
from domain.global_position import CryptoCurrencyPosition, same_coin
from infrastructure.client.rates.crypto.crypto_price_client import (
    CryptoAssetInfoClient,
)

GECKO = ExternalIntegrationId.COINGECKO
CMC = ExternalIntegrationId.COINMARKETCAP


class TestSearch:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("provider", [GECKO, CMC])
    async def test_says_which_provider_answered(self, provider):
        info = AsyncMock()
        info.asset_lookup.return_value = [
            AvailableCryptoAsset("Bitcoin", "BTC", [], provider, "1")
        ]

        result = await SearchCryptoAssetsImpl(info).execute(
            AvailableCryptoAssetsRequest(symbol="BTC", name=None)
        )

        assert result.provider == provider


class TestDetails:
    @pytest.mark.asyncio
    async def test_asks_the_provider_the_id_belongs_to(self):
        info = AsyncMock()
        info.get_asset_details.return_value = CryptoAssetDetails(
            name="Bitcoin",
            symbol="BTC",
            platforms=[],
            provider=CMC,
            provider_id="1",
            price={},
            type=CryptoCurrencyType.NATIVE,
            icon_url=None,
        )
        info.get_native_entity_by_platform.return_value = None
        entities = AsyncMock()
        entities.get_by_natural_id.return_value = None

        await GetCryptoAssetDetailsImpl(info, entities).execute("1", CMC)

        assert info.get_asset_details.await_args.kwargs["provider"] == CMC
        entities.get_by_natural_id.assert_awaited_once_with("coinmarketcap:1")

    @pytest.mark.asyncio
    async def test_refuses_what_is_not_a_market_provider(self):
        with pytest.raises(ValueError):
            await GetCryptoAssetDetailsImpl(AsyncMock(), AsyncMock()).execute(
                "1", ExternalIntegrationId.ETHERSCAN
            )

    @pytest.mark.asyncio
    async def test_networks_are_only_known_by_one_provider(self):
        assert (
            await CryptoAssetInfoClient().get_native_entity_by_platform("1", CMC)
            is None
        )


def test_letter_case_only_counts_where_it_means_something():
    assert normalize_contract_address(" 0xABcd ") == "0xabcd"
    assert normalize_contract_address("EQAAm9c") == "EQAAm9c"
    assert normalize_contract_address("") is None
    assert normalize_contract_address(None) is None


class TestSameCoin:
    @staticmethod
    def _coin(symbol="PEPE", contract=None, **external_ids):
        return CryptoCurrencyPosition(
            id=uuid4(),
            symbol=symbol,
            amount=Dezimal(1),
            type=CryptoCurrencyType.NATIVE,
            contract_address=contract,
            crypto_asset=CryptoAsset(symbol, symbol, None, external_ids),
        )

    def test_by_contract(self):
        assert same_coin(self._coin("A", "0xAB"), self._coin("B", "0xab"))
        assert not same_coin(self._coin(contract="0xAB"), self._coin(contract="0xAC"))
        assert not same_coin(self._coin(contract="0xAB"), self._coin())

    def test_by_the_id_of_a_provider_both_have(self):
        assert same_coin(
            self._coin("TON", COINGECKO="ton"), self._coin("GRAM", COINGECKO="ton")
        )
        assert not same_coin(self._coin(COINGECKO="pepe"), self._coin(COINGECKO="pep"))

    def test_by_symbol_when_nothing_else_is_known(self):
        assert same_coin(self._coin("btc"), self._coin("BTC", COINGECKO="bitcoin"))
        assert not same_coin(self._coin("BTC"), self._coin("ETH"))
