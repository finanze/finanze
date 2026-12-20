from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
from datetime import datetime, timedelta

import pytest
from dateutil.tz import tzlocal

from application.use_cases.get_exchange_rates import GetExchangeRatesImpl
from domain.constants import PUSD_CONTRACT_ADDRESS, PUSD_SYMBOL
from domain.crypto import CryptoCurrencyType
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.global_position import (
    Account,
    Accounts,
    AccountType,
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    GlobalPosition,
    ProductType,
)


def _make_entity():
    return Entity(
        id=uuid4(),
        name="Test",
        natural_id="test",
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.NATIVE,
        icon_url=None,
    )


def _make_crypto_position(symbol, contract_address=None):
    return CryptoCurrencyPosition(
        id=uuid4(),
        symbol=symbol,
        amount=Dezimal("1"),
        type=CryptoCurrencyType.NATIVE,
        contract_address=contract_address,
    )


def _make_token_position(symbol, contract_address):
    return CryptoCurrencyPosition(
        id=uuid4(),
        symbol=symbol,
        amount=Dezimal("1"),
        type=CryptoCurrencyType.TOKEN,
        contract_address=contract_address,
    )


def _make_pusd_account():
    return Account(
        id=uuid4(),
        total=Dezimal("100"),
        currency="pUSD",
        type=AccountType.VIRTUAL_WALLET,
    )


def _position_port_with(products):
    entity = _make_entity()
    gp = GlobalPosition(
        id=uuid4(),
        entity=entity,
        products=products,
    )
    position_port = AsyncMock()
    position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})
    return position_port


def _make_fetcher_priced_position(symbol, contract_address=None):
    # Mirrors a Zerion position: it carries its own market value and is not
    # linked to a crypto asset from the price provider (crypto_asset is None).
    return CryptoCurrencyPosition(
        id=uuid4(),
        symbol=symbol,
        amount=Dezimal("1"),
        type=(
            CryptoCurrencyType.TOKEN if contract_address else CryptoCurrencyType.NATIVE
        ),
        contract_address=contract_address,
        market_value=Dezimal("123"),
        currency="EUR",
    )


async def _run_jobs_sequentially(jobs, timeout):
    outcomes = []
    for job_factory, meta in jobs:
        try:
            result = await job_factory()
            outcomes.append((meta[0], meta[1], result, None))
        except Exception as e:
            outcomes.append((meta[0], meta[1], None, e))
    return outcomes


def _build_use_case(
    exchange_rates_provider=None,
    crypto_asset_info_provider=None,
    metal_price_provider=None,
    exchange_rates_storage=None,
    position_port=None,
    port_call_runner=None,
    job_scheduler=None,
):
    if exchange_rates_provider is None:
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(return_value={})
    if crypto_asset_info_provider is None:
        crypto_asset_info_provider = AsyncMock()
        crypto_asset_info_provider.set_base_fiat_rates = MagicMock()
    if metal_price_provider is None:
        metal_price_provider = AsyncMock()
    if exchange_rates_storage is None:
        exchange_rates_storage = AsyncMock()
        exchange_rates_storage.get = AsyncMock(return_value=None)
        exchange_rates_storage.get_last_saved = AsyncMock(return_value=None)
        exchange_rates_storage.save = AsyncMock()
    if position_port is None:
        position_port = AsyncMock()

    return GetExchangeRatesImpl(
        exchange_rates_provider=exchange_rates_provider,
        crypto_asset_info_provider=crypto_asset_info_provider,
        metal_price_provider=metal_price_provider,
        exchange_rates_storage=exchange_rates_storage,
        position_port=position_port,
        port_call_runner=port_call_runner,
        job_scheduler=job_scheduler,
    )


class TestIgnoredCryptoSymbols:
    @pytest.mark.asyncio
    async def test_ignored_symbol_is_not_sent_to_crypto_provider(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[
                _make_crypto_position("BTC"),
                _make_crypto_position("BNFCR"),
            ],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("50000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_called_once()
        symbols_arg = crypto_provider.get_multiple_prices_by_symbol.call_args[0][0]
        assert "BNFCR" not in symbols_arg
        assert "BTC" in symbols_arg

    @pytest.mark.asyncio
    async def test_only_ignored_symbols_results_in_no_symbol_fetch(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[_make_crypto_position("BNFCR")],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_not_called()
        crypto_provider.get_prices_by_addresses.assert_not_called()


class TestFetcherPricedPositions:
    @pytest.mark.asyncio
    async def test_fetcher_priced_positions_are_not_sent_to_crypto_provider(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[
                _make_crypto_position("BTC"),
                _make_fetcher_priced_position("GHO", "0xghocontract"),
                _make_fetcher_priced_position("ETH"),
            ],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("50000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_called_once()
        symbols_arg = crypto_provider.get_multiple_prices_by_symbol.call_args[0][0]
        assert "BTC" in symbols_arg
        # The fetcher-priced (Zerion-like) positions are skipped entirely.
        assert "GHO" not in symbols_arg
        assert "ETH" not in symbols_arg

        crypto_provider.get_prices_by_addresses.assert_not_called()


class TestCryptoRateKeying:
    @pytest.mark.asyncio
    async def test_native_coin_keyed_by_symbol(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[_make_crypto_position("BTC")],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("50000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        symbols_arg = crypto_provider.get_multiple_prices_by_symbol.call_args[0][0]
        assert "BTC" in symbols_arg
        assert matrix["EUR"]["BTC"] == Dezimal(1) / Dezimal("50000")

    @pytest.mark.asyncio
    async def test_token_keyed_by_contract_address(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[_make_token_position("BTCB", "0xAbC123")],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(return_value={})
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={"0xabc123": {"EUR": Dezimal("50000")}}
        )

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_not_called()
        addresses_arg = crypto_provider.get_prices_by_addresses.call_args[0][0]
        assert addresses_arg == ["0xabc123"]
        assert matrix["EUR"]["0xabc123"] == Dezimal(1) / Dezimal("50000")
        assert "BTCB" not in matrix["EUR"]

    @pytest.mark.asyncio
    async def test_two_tokens_same_symbol_do_not_collide(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[
                _make_token_position("BTCB", "0xAAA"),
                _make_token_position("BTCB", "0xBBB"),
            ],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(return_value={})
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={
                "0xaaa": {"EUR": Dezimal("50000")},
                "0xbbb": {"EUR": Dezimal("0.06")},
            }
        )

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        addresses_arg = crypto_provider.get_prices_by_addresses.call_args[0][0]
        assert set(addresses_arg) == {"0xaaa", "0xbbb"}
        assert matrix["EUR"]["0xaaa"] == Dezimal(1) / Dezimal("50000")
        assert matrix["EUR"]["0xbbb"] == Dezimal(1) / Dezimal("0.06")

    @pytest.mark.asyncio
    async def test_native_and_token_priced_separately(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[
                _make_crypto_position("BTC"),
                _make_token_position("BTCB", "0xAAA"),
            ],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )

        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("50000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={"0xaaa": {"EUR": Dezimal("0.06")}}
        )

        uc = _build_use_case(
            position_port=position_port,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        symbols_arg = crypto_provider.get_multiple_prices_by_symbol.call_args[0][0]
        addresses_arg = crypto_provider.get_prices_by_addresses.call_args[0][0]
        assert symbols_arg == ["BTC"]
        assert addresses_arg == ["0xaaa"]
        assert matrix["EUR"]["BTC"] == Dezimal(1) / Dezimal("50000")
        assert matrix["EUR"]["0xaaa"] == Dezimal(1) / Dezimal("0.06")


class TestPusdRate:
    def _empty_position_port(self):
        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={})
        return position_port

    def _pusd_account_position_port(self):
        return _position_port_with(
            {ProductType.ACCOUNT: Accounts(entries=[_make_pusd_account()])}
        )

    @pytest.mark.asyncio
    async def test_pusd_is_not_fetched_without_account(self):
        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()

        uc = _build_use_case(
            position_port=self._empty_position_port(),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_not_called()
        crypto_provider.get_prices_by_addresses.assert_not_called()

    @pytest.mark.asyncio
    async def test_pusd_aliases_usdc_from_base_matrix_without_account(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            return_value={
                "EUR": {"USD": Dezimal("1.15"), "USDC": Dezimal("1.158")},
                "USD": {"EUR": Dezimal("0.86"), "USDC": Dezimal("1.001")},
            }
        )

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            position_port=self._empty_position_port(),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        crypto_provider.get_prices_by_addresses.assert_not_called()
        assert matrix["EUR"][PUSD_SYMBOL] == Dezimal("1.158")
        assert matrix["USD"][PUSD_SYMBOL] == Dezimal("1.001")

    @pytest.mark.asyncio
    async def test_pusd_account_fetches_contract_price(self):
        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={
                PUSD_CONTRACT_ADDRESS: {
                    "EUR": Dezimal("0.86"),
                    "USD": Dezimal("0.999"),
                }
            }
        )

        uc = _build_use_case(
            position_port=self._pusd_account_position_port(),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        crypto_provider.get_multiple_prices_by_symbol.assert_not_called()
        addresses_arg = crypto_provider.get_prices_by_addresses.call_args[0][0]
        assert addresses_arg == [PUSD_CONTRACT_ADDRESS]
        assert matrix["EUR"][PUSD_SYMBOL] == Dezimal(1) / Dezimal("0.86")
        assert matrix["USD"][PUSD_SYMBOL] == Dezimal(1) / Dezimal("0.999")

    @pytest.mark.asyncio
    async def test_pusd_account_batches_with_other_token_addresses(self):
        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={
                "0xabc123": {"EUR": Dezimal("50000")},
                PUSD_CONTRACT_ADDRESS: {"EUR": Dezimal("0.86")},
            }
        )

        uc = _build_use_case(
            position_port=_position_port_with(
                {
                    ProductType.CRYPTO: CryptoCurrencies(
                        entries=[
                            CryptoCurrencyWallet(
                                id=uuid4(),
                                assets=[_make_token_position("BTCB", "0xAbC123")],
                            )
                        ]
                    ),
                    ProductType.ACCOUNT: Accounts(entries=[_make_pusd_account()]),
                }
            ),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        crypto_provider.get_prices_by_addresses.assert_called_once()
        addresses_arg = crypto_provider.get_prices_by_addresses.call_args[0][0]
        assert set(addresses_arg) == {"0xabc123", PUSD_CONTRACT_ADDRESS}
        assert matrix["EUR"]["0xabc123"] == Dezimal(1) / Dezimal("50000")
        assert matrix["EUR"][PUSD_SYMBOL] == Dezimal(1) / Dezimal("0.86")

    @pytest.mark.asyncio
    async def test_pusd_falls_back_to_usdc_when_price_is_missing(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            return_value={
                "EUR": {"USD": Dezimal("1.15"), "USDC": Dezimal("1.158")},
                "USD": {"EUR": Dezimal("0.86"), "USDC": Dezimal("1.001")},
            }
        )

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            position_port=self._pusd_account_position_port(),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        crypto_provider.get_prices_by_addresses.assert_called_once()
        assert matrix["EUR"][PUSD_SYMBOL] == Dezimal("1.158")
        assert matrix["USD"][PUSD_SYMBOL] == Dezimal("1.001")

    @pytest.mark.asyncio
    async def test_quoted_pusd_price_is_not_overwritten_by_fallback(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            return_value={"EUR": {"USD": Dezimal("1.15"), "USDC": Dezimal("1.158")}}
        )

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_prices_by_addresses = AsyncMock(
            return_value={PUSD_CONTRACT_ADDRESS: {"EUR": Dezimal("0.86")}}
        )

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            position_port=self._pusd_account_position_port(),
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        assert matrix["EUR"][PUSD_SYMBOL] == Dezimal(1) / Dezimal("0.86")


class TestPreviousRatesArePreserved:
    STORED_BTC = Dezimal("0.00002")

    def _stored_storage(self):
        storage = AsyncMock()
        storage.get = AsyncMock(
            return_value={
                "EUR": {"USD": Dezimal("1.1"), "BTC": self.STORED_BTC},
                "USD": {"EUR": Dezimal("0.9")},
            }
        )
        storage.get_last_saved = AsyncMock(
            return_value=datetime.now(tzlocal()) - timedelta(days=1)
        )
        storage.save = AsyncMock()
        return storage

    def _position_port_with_btc(self):
        entity = _make_entity()
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[_make_crypto_position("BTC")],
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products={ProductType.CRYPTO: CryptoCurrencies(entries=[wallet])},
        )
        position_port = AsyncMock()
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={entity: gp})
        return position_port

    @pytest.mark.asyncio
    async def test_zero_rate_from_base_matrix_does_not_override_stored_rate(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            return_value={"EUR": {"USD": Dezimal("1.2"), "BTC": Dezimal("0")}}
        )

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            side_effect=RuntimeError("network blocked")
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=self._stored_storage(),
            position_port=self._position_port_with_btc(),
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        assert matrix["EUR"]["BTC"] == self.STORED_BTC
        assert matrix["EUR"]["USD"] == Dezimal("1.2")

    @pytest.mark.asyncio
    async def test_failed_crypto_fetch_keeps_stored_rate(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(side_effect=RuntimeError("boom"))

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(return_value={})
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=self._stored_storage(),
            position_port=self._position_port_with_btc(),
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        assert matrix["EUR"]["BTC"] == self.STORED_BTC

    @pytest.mark.asyncio
    async def test_non_positive_crypto_price_keeps_stored_rate(self):
        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("0")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=self._stored_storage(),
            position_port=self._position_port_with_btc(),
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        assert matrix["EUR"]["BTC"] == self.STORED_BTC

    @pytest.mark.asyncio
    async def test_missing_crypto_price_keeps_stored_rate(self):
        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"USD": Dezimal("50000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})

        uc = _build_use_case(
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=self._stored_storage(),
            position_port=self._position_port_with_btc(),
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=False)

        assert matrix["EUR"]["BTC"] == self.STORED_BTC
        assert matrix["USD"]["BTC"] == Dezimal(1) / Dezimal("50000")


class TestInitialLoadCryptoWarmup:
    def _base_matrix(self):
        return {
            "EUR": {"USD": Dezimal("1.1")},
            "USD": {"EUR": Dezimal("0.9")},
        }

    @pytest.mark.asyncio
    async def test_syncs_fiat_matrix_before_crypto_and_batches_both_fiats(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(return_value=self._base_matrix())

        synced = []
        crypto_provider = AsyncMock()

        def _capture_sync(matrix):
            synced.append({base: dict(quotes) for base, quotes in matrix.items()})

        crypto_provider.set_base_fiat_rates = MagicMock(side_effect=_capture_sync)

        async def _prices(symbols, fiat_isos, **kwargs):
            assert synced
            assert synced[-1].get("USD", {}).get("EUR") == Dezimal("0.9")
            symbol = symbols[0]
            return {symbol: {"EUR": Dezimal("50000"), "USD": Dezimal("55000")}}

        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(side_effect=_prices)
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})
        crypto_provider.get_price = AsyncMock()

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        matrix = await uc.execute(initial_load=True)

        crypto_provider.get_price.assert_not_called()
        crypto_provider.get_prices_by_addresses.assert_not_called()
        assert crypto_provider.get_multiple_prices_by_symbol.await_count == len(
            GetExchangeRatesImpl.BASE_CRYPTO_SYMBOLS
        )
        called_symbols = [
            call.args[0][0]
            for call in crypto_provider.get_multiple_prices_by_symbol.await_args_list
        ]
        assert called_symbols == GetExchangeRatesImpl.BASE_CRYPTO_SYMBOLS
        for call in crypto_provider.get_multiple_prices_by_symbol.await_args_list:
            assert call.args[0] == [call.args[0][0]]
            assert list(call.args[1]) == ["EUR", "USD"]

        assert matrix["EUR"]["USD"] == Dezimal("1.1")
        assert matrix["USD"]["EUR"] == Dezimal("0.9")
        assert matrix["EUR"]["BTC"] == Dezimal(1) / Dezimal("50000")
        assert matrix["USD"]["BTC"] == Dezimal(1) / Dezimal("55000")

    @pytest.mark.asyncio
    async def test_failed_base_matrix_still_schedules_crypto(self):
        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            side_effect=RuntimeError("fiat down")
        )

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()
        crypto_provider.get_multiple_prices_by_symbol = AsyncMock(
            return_value={"BTC": {"EUR": Dezimal("50000"), "USD": Dezimal("55000")}}
        )
        crypto_provider.get_prices_by_addresses = AsyncMock(return_value={})
        crypto_provider.get_price = AsyncMock()

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            job_scheduler=_run_jobs_sequentially,
        )

        await uc.execute(initial_load=True)

        crypto_provider.get_price.assert_not_called()
        assert crypto_provider.get_multiple_prices_by_symbol.await_count == len(
            GetExchangeRatesImpl.BASE_CRYPTO_SYMBOLS
        )

    @pytest.mark.asyncio
    async def test_failed_base_matrix_refresh_with_stale_stored_rates_keeps_stored_rates(
        self,
    ):
        stored = {
            "EUR": {"USD": Dezimal("1.1"), "BTC": Dezimal("0.00002")},
            "USD": {"EUR": Dezimal("0.9")},
        }
        storage = AsyncMock()
        storage.get = AsyncMock(return_value=stored)
        storage.get_last_saved = AsyncMock(
            return_value=datetime.now(tzlocal()) - timedelta(hours=1)
        )

        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(
            side_effect=RuntimeError("network timeout")
        )

        runner_calls = 0

        async def _runner(coro):
            nonlocal runner_calls
            runner_calls += 1
            return await coro

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=storage,
            port_call_runner=_runner,
        )

        matrix = await uc.execute(initial_load=True)

        assert runner_calls == 1
        assert matrix == stored
        crypto_provider.set_base_fiat_rates.assert_called_once_with(stored)

    @pytest.mark.asyncio
    async def test_stored_rates_without_last_saved_date_refreshes_base_matrix(self):
        stored = {
            "EUR": {"USD": Dezimal("1.05"), "BTC": Dezimal("0.00002")},
            "USD": {"EUR": Dezimal("0.95")},
        }
        storage = AsyncMock()
        storage.get = AsyncMock(return_value=stored)
        storage.get_last_saved = AsyncMock(return_value=None)

        exchange_rates_provider = AsyncMock()
        exchange_rates_provider.get_matrix = AsyncMock(return_value=self._base_matrix())

        crypto_provider = AsyncMock()
        crypto_provider.set_base_fiat_rates = MagicMock()

        uc = _build_use_case(
            exchange_rates_provider=exchange_rates_provider,
            crypto_asset_info_provider=crypto_provider,
            exchange_rates_storage=storage,
        )

        matrix = await uc.execute(initial_load=True)

        exchange_rates_provider.get_matrix.assert_awaited_once_with(timeout=2)
        assert matrix["EUR"]["USD"] == Dezimal("1.1")
        assert matrix["EUR"]["BTC"] == Dezimal("0.00002")


class TestStoragePersistence:
    def _use_case(self, last_saved):
        storage = AsyncMock()
        storage.get_last_saved = AsyncMock(return_value=last_saved)
        storage.save = AsyncMock()
        uc = _build_use_case(exchange_rates_storage=storage)
        uc._fiat_matrix = {"EUR": {"USD": Dezimal("1.1")}}
        return uc, storage

    @pytest.mark.asyncio
    async def test_persists_rates_saved_over_fifteen_minutes_ago(self):
        uc, storage = self._use_case(datetime.now(tzlocal()) - timedelta(minutes=16))

        await uc._save_rates_to_storage()

        storage.save.assert_awaited_once_with({"EUR": {"USD": Dezimal("1.1")}})

    @pytest.mark.asyncio
    async def test_keeps_rates_saved_within_fifteen_minutes(self):
        uc, storage = self._use_case(datetime.now(tzlocal()) - timedelta(minutes=14))

        await uc._save_rates_to_storage()

        storage.save.assert_not_awaited()
