from datetime import datetime, timedelta, timezone
from typing import List
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from application.ports.config_port import ConfigPort
from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from application.ports.crypto_wallet_port import CryptoWalletPort
from application.ports.public_key_derivation import PublicKeyDerivation
from application.ports.tracked_updates_port import TrackedUpdatesPort
from application.use_cases.fetch_crypto_data import (
    FetchCryptoDataImpl,
    UNUSED_GAP,
    DERIVATION_BATCH_SIZE,
)
from domain import native_entities
from domain.crypto import (
    AddressSource,
    CryptoFetchedPosition,
    CryptoFetchRequest,
    CryptoFetchResult,
    CryptoFetchResults,
    CryptoCurrencyType,
    CryptoPositionType,
    CryptoWallet,
    HDAddress,
    HDWallet,
)
from domain.dezimal import Dezimal
from domain.entity import Feature
from domain.global_position import (
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    ProductType,
)
from domain.fetch_result import FetchOptions, FetchRequest, FetchResultCode
from domain.public_key import (
    AddressDerivationRequest,
    CoinType,
    DerivedAddress,
    DerivedAddressesResult,
    ScriptType,
)
from domain.settings import (
    DataConfig,
    PartialSettings,
    WalletDiscoveryConfig,
    WalletDiscoveryInterval,
)

BITCOIN_ENTITY = native_entities.BITCOIN
BITCOIN_ID = BITCOIN_ENTITY.id


class MockCryptoWalletPort(CryptoWalletPort):
    def __init__(self, wallets: list[CryptoWallet] = None):
        self._wallets = wallets or []
        self.inserted_hd_addresses: dict[UUID, list[HDAddress]] = {}
        self.updated_hd_balances: dict[UUID, dict[str, Dezimal]] = {}

    async def get_by_entity_id(
        self, entity_id: UUID, hd_addresses: bool
    ) -> List[CryptoWallet]:
        return [w for w in self._wallets if w.entity_id == entity_id]

    async def exists_by_entity_and_address(self, entity_id: UUID, address: str) -> bool:
        return False

    async def exists_by_entity_and_xpub(self, entity_id: UUID, xpub: str) -> bool:
        return False

    async def get_connected_entities(self) -> set[UUID]:
        return {w.entity_id for w in self._wallets}

    async def insert(self, connection: CryptoWallet):
        self._wallets.append(connection)

    async def insert_hd_wallet(self, wallet_id: UUID, hd_wallet: HDWallet):
        pass

    async def insert_hd_addresses(self, wallet_id: UUID, addresses: list[HDAddress]):
        self.inserted_hd_addresses[wallet_id] = addresses

    async def update_hd_address_balances(
        self, wallet_id: UUID, balances: dict[str, Dezimal]
    ):
        self.updated_hd_balances[wallet_id] = balances

    async def get_by_id(self, wallet_id: UUID):
        return next((w for w in self._wallets if w.id == wallet_id), None)

    async def rename(self, wallet_connection_id: UUID, name: str):
        pass

    async def delete(self, wallet_connection_id: UUID):
        pass


class MockCryptoEntityFetcher(CryptoEntityFetcher):
    def __init__(self, results_fn=None):
        self._results_fn = results_fn
        self.fetch_calls: list[CryptoFetchRequest] = []

    async def fetch(self, request: CryptoFetchRequest) -> CryptoFetchResults:
        self.fetch_calls.append(request)
        if self._results_fn:
            return self._results_fn(request)

        results = {}
        for addr in request.addresses:
            results[addr] = CryptoFetchResult(
                address=addr,
                has_txs=False,
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal("0.5"),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            )
        return CryptoFetchResults(results=results)


class MockPublicKeyDerivation(PublicKeyDerivation):
    def calculate(self, request: AddressDerivationRequest) -> DerivedAddressesResult:
        receiving = [
            DerivedAddress(
                index=i,
                path=f"m/84'/0'/0/{i}",
                address=f"recv_{i}",
                pubkey=f"pub_recv_{i}",
                change=0,
            )
            for i in range(request.receiving_range[0], request.receiving_range[1])
        ]
        change = [
            DerivedAddress(
                index=i,
                path=f"m/84'/0'/1/{i}",
                address=f"change_{i}",
                pubkey=f"pub_change_{i}",
                change=1,
            )
            for i in range(request.change_range[0], request.change_range[1])
        ]
        return DerivedAddressesResult(
            key_type="xpub",
            script_type=request.script_type or ScriptType.P2WPKH,
            coin=request.coin,
            receiving=receiving,
            change=change,
            base_path="m/84'/0'/0'",
        )


def _make_manual_wallet(
    entity_id=BITCOIN_ID, addresses=None, include_wallet_tokens=False
):
    return CryptoWallet(
        id=uuid4(),
        entity_id=entity_id,
        addresses=addresses or ["addr_manual_1"],
        name="Manual Wallet",
        address_source=AddressSource.MANUAL,
        hd_wallet=None,
        include_wallet_tokens=include_wallet_tokens,
    )


def _make_derived_wallet(entity_id=BITCOIN_ID, hd_addresses=None):
    wallet_id = uuid4()
    return CryptoWallet(
        id=wallet_id,
        entity_id=entity_id,
        addresses=[],
        name="Derived Wallet",
        address_source=AddressSource.DERIVED,
        hd_wallet=HDWallet(
            xpub="xpub_test",
            addresses=hd_addresses or [],
            script_type=ScriptType.P2WPKH,
            coin_type=CoinType.BITCOIN,
        ),
    )


@pytest.fixture
def position_port():
    saved_positions = []
    port = AsyncMock()
    port.save = AsyncMock(side_effect=lambda pos: saved_positions.append(pos))
    port.saved = saved_positions
    port.get_by_id = AsyncMock(return_value=None)
    port.get_last_grouped_by_entity = AsyncMock(return_value={})
    port.get_stock_detail = AsyncMock(return_value=None)
    port.get_fund_detail = AsyncMock(return_value=None)
    return port


@pytest.fixture
def crypto_asset_registry():
    port = AsyncMock()
    port.get_by_symbol = AsyncMock(return_value=None)
    return port


@pytest.fixture
def crypto_asset_info():
    async def _mock_prices(symbols, fiat_isos=None):
        return {s.upper(): {"EUR": Dezimal("50000")} for s in symbols}

    port = AsyncMock()
    port.get_by_symbol = AsyncMock(return_value=[])
    port.get_multiple_prices_by_symbol = AsyncMock(side_effect=_mock_prices)
    port.get_prices_by_addresses = AsyncMock(return_value={})
    port.get_price = AsyncMock(return_value=Dezimal(0))
    port.get_multiple_overview_by_addresses = AsyncMock(return_value={})
    port.asset_lookup = AsyncMock(return_value=[])
    port.get_asset_platforms = AsyncMock(return_value={})
    port.get_asset_details = AsyncMock(return_value=None)
    port.get_native_entity_by_platform = AsyncMock(return_value=None)
    return port


@pytest.fixture
def last_fetches_port():
    port = AsyncMock()
    port.get_by_entity_id = AsyncMock(return_value=None)
    return port


@pytest.fixture
def ext_int_port():
    port = AsyncMock()
    port.get_payloads_by_type = AsyncMock(return_value={})
    port.get_all = AsyncMock(return_value=[])
    port.get_payload = AsyncMock(return_value=None)
    return port


@pytest.fixture
def tx_handler():
    handler = MagicMock()
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=None)
    ctx.__aexit__ = AsyncMock(return_value=False)
    handler.start = MagicMock(return_value=ctx)
    return handler


@pytest.fixture
def public_key_derivation():
    return MockPublicKeyDerivation()


@pytest.fixture
def tracked_updates_port():
    port = AsyncMock(spec=TrackedUpdatesPort)
    port.get_last_executed.return_value = None
    return port


@pytest.fixture
def config_port():
    port = AsyncMock(spec=ConfigPort)
    port.load_sections.return_value = PartialSettings(data=DataConfig())
    return port


class TestFetchCryptoDataManualWallets:
    @pytest.mark.asyncio
    async def test_manual_wallet_fetch(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_manual_wallet()
        wallet_port = MockCryptoWalletPort([wallet])
        fetcher = MockCryptoEntityFetcher()

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        result = await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assert result.code == FetchResultCode.COMPLETED
        assert len(position_port.saved) == 1
        assert wallet_port.inserted_hd_addresses == {}

    @pytest.mark.asyncio
    async def test_manual_wallet_no_hd_addresses_inserted(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_manual_wallet(addresses=["a1", "a2"])
        wallet_port = MockCryptoWalletPort([wallet])
        fetcher = MockCryptoEntityFetcher()

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assert wallet_port.inserted_hd_addresses == {}


class TestFetchCryptoDataDerivedWallets:
    @pytest.mark.asyncio
    async def test_derived_wallet_first_fetch_no_txs(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()
        wallet_port = MockCryptoWalletPort([wallet])

        def no_txs_fetcher(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=False,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=no_txs_fetcher)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assert (
            wallet.id not in wallet_port.inserted_hd_addresses
            or wallet_port.inserted_hd_addresses.get(wallet.id) == []
        )

    @pytest.mark.asyncio
    async def test_derived_wallet_discovers_used_addresses(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()
        wallet_port = MockCryptoWalletPort([wallet])

        used_recv_indices = {0, 1, 2, 3, 4}
        used_change_indices = {0, 1}

        def selective_fetcher(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = False
                if addr.startswith("recv_"):
                    idx = int(addr.split("_")[1])
                    has_txs = idx in used_recv_indices
                elif addr.startswith("change_"):
                    idx = int(addr.split("_")[1])
                    has_txs = idx in used_change_indices

                balance = Dezimal("1.0") if has_txs else Dezimal(0)
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=balance,
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=selective_fetcher)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        stored = wallet_port.inserted_hd_addresses.get(wallet.id, [])
        stored_addrs = {a.address for a in stored}

        for i in used_recv_indices:
            assert f"recv_{i}" in stored_addrs
        for i in used_change_indices:
            assert f"change_{i}" in stored_addrs

        assert len(stored) == len(used_recv_indices) + len(used_change_indices)

    @pytest.mark.asyncio
    async def test_derived_wallet_gap_stops_discovery(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()
        wallet_port = MockCryptoWalletPort([wallet])

        def only_first_used(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr == "recv_0"
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal("1.0") if has_txs else Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=only_first_used)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        stored = wallet_port.inserted_hd_addresses.get(wallet.id, [])
        stored_recv = [a for a in stored if a.change == 0]
        assert len(stored_recv) == 1
        assert stored_recv[0].address == "recv_0"

    @pytest.mark.asyncio
    async def test_derived_wallet_with_existing_addresses_continues_from_last(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        existing_hd = [
            HDAddress(
                address=f"recv_{i}",
                index=i,
                change=0,
                path=f"m/84'/0'/0'/0/{i}",
                pubkey=f"pub_recv_{i}",
            )
            for i in range(5)
        ]
        wallet = _make_derived_wallet(hd_addresses=existing_hd)
        wallet_port = MockCryptoWalletPort([wallet])

        used_at_5 = True

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = False
                if addr == "recv_5":
                    has_txs = used_at_5
                elif addr.startswith("recv_"):
                    idx = int(addr.split("_")[1])
                    has_txs = idx < 5
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal("0.1") if has_txs else Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        stored = wallet_port.inserted_hd_addresses.get(wallet.id, [])
        new_recv = [a for a in stored if a.change == 0]
        assert any(a.address == "recv_5" for a in new_recv)
        assert all(a.index >= 5 for a in new_recv)

    @pytest.mark.asyncio
    async def test_derived_wallet_merges_balances(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        existing_hd = [
            HDAddress(
                address="recv_0",
                index=0,
                change=0,
                path="m/84'/0'/0'/0/0",
                pubkey="pub_recv_0",
            ),
            HDAddress(
                address="recv_1",
                index=1,
                change=0,
                path="m/84'/0'/0'/0/1",
                pubkey="pub_recv_1",
            ),
        ]
        wallet = _make_derived_wallet(hd_addresses=existing_hd)
        wallet_port = MockCryptoWalletPort([wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr in ("recv_0", "recv_1")
                balance = (
                    Dezimal("1.5")
                    if addr == "recv_0"
                    else (Dezimal("0.5") if addr == "recv_1" else Dezimal(0))
                )
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=balance,
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        saved_position = position_port.saved[0]
        crypto_wallets = saved_position.products["CRYPTO"].entries
        target_wallet = next(w for w in crypto_wallets if w.id == wallet.id)
        btc_asset = next(a for a in target_wallet.assets if a.symbol == "BTC")
        assert btc_asset.amount == Dezimal("2.0")

    @pytest.mark.asyncio
    async def test_updates_balances_for_existing_addresses(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        existing_hd = [
            HDAddress(
                address="recv_0",
                index=0,
                change=0,
                path="m/84'/0'/0'/0/0",
                pubkey="pub_recv_0",
                balance=Dezimal("0"),
            ),
            HDAddress(
                address="recv_1",
                index=1,
                change=0,
                path="m/84'/0'/0'/0/1",
                pubkey="pub_recv_1",
                balance=Dezimal("0"),
            ),
        ]
        wallet = _make_derived_wallet(hd_addresses=existing_hd)
        wallet_port = MockCryptoWalletPort([wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr in ("recv_0", "recv_1")
                balance = (
                    Dezimal("2.5")
                    if addr == "recv_0"
                    else (Dezimal("0.3") if addr == "recv_1" else Dezimal(0))
                )
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=balance,
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        updated = wallet_port.updated_hd_balances.get(wallet.id, {})
        assert updated["recv_0"] == Dezimal("2.5")
        assert updated["recv_1"] == Dezimal("0.3")

    @pytest.mark.asyncio
    async def test_new_derived_addresses_stored_with_balance(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()
        wallet_port = MockCryptoWalletPort([wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr == "recv_0"
                balance = Dezimal("0.75") if has_txs else Dezimal(0)
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=balance,
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        stored = wallet_port.inserted_hd_addresses.get(wallet.id, [])
        recv_0 = next((a for a in stored if a.address == "recv_0"), None)
        assert recv_0 is not None
        assert recv_0.balance == Dezimal("0.75")


class TestFetchCryptoDataMixed:
    @pytest.mark.asyncio
    async def test_mixed_manual_and_derived_wallets(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        manual_wallet = _make_manual_wallet(addresses=["manual_addr"])
        derived_wallet = _make_derived_wallet()
        wallet_port = MockCryptoWalletPort([manual_wallet, derived_wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr == "manual_addr" or addr == "recv_0"
                balance = Dezimal("1.0") if has_txs else Dezimal(0)
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=balance,
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assert len(position_port.saved) == 1
        saved = position_port.saved[0]
        crypto_wallets = saved.products["CRYPTO"].entries
        assert len(crypto_wallets) == 2

        assert manual_wallet.id not in wallet_port.inserted_hd_addresses

        derived_stored = wallet_port.inserted_hd_addresses.get(derived_wallet.id, [])
        assert any(a.address == "recv_0" for a in derived_stored)

    @pytest.mark.asyncio
    async def test_single_upfront_fetch_for_manual_and_known_derived(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        existing_hd = [
            HDAddress(
                address="recv_0",
                index=0,
                change=0,
                path="m/84'/0'/0'/0/0",
                pubkey="pub_recv_0",
            ),
            HDAddress(
                address="recv_1",
                index=1,
                change=0,
                path="m/84'/0'/0'/0/1",
                pubkey="pub_recv_1",
            ),
        ]
        manual_wallet = _make_manual_wallet(addresses=["manual_addr"])
        derived_wallet = _make_derived_wallet(hd_addresses=existing_hd)
        wallet_port = MockCryptoWalletPort([manual_wallet, derived_wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr in ("manual_addr", "recv_0", "recv_1")
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal("1.0") if has_txs else Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        first_call = fetcher.fetch_calls[0]
        assert "manual_addr" in first_call.addresses
        assert "recv_0" in first_call.addresses
        assert "recv_1" in first_call.addresses


class TestDiscoverWalletAddresses:
    @pytest.mark.asyncio
    async def test_stops_after_gap_with_no_txs(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()

        def no_txs(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=False,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=no_txs)
        wallet_port = MockCryptoWalletPort([wallet])

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        used, results = await use_case._discover_wallet_addresses(
            wallet,
            CoinType.BITCOIN,
            fetcher=fetcher,
            integrations={},
        )

        assert len(used) == 0
        total_fetched = sum(len(c.addresses) for c in fetcher.fetch_calls)
        assert total_fetched <= (UNUSED_GAP + DERIVATION_BATCH_SIZE) * 2

    @pytest.mark.asyncio
    async def test_finds_used_addresses_across_both_chains(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()
        used_recv = {0, 5, 10, 15, 19}
        used_change = {0, 2}

        def selective(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                parts = addr.split("_")
                idx = int(parts[1]) if len(parts) == 2 else -1
                has_txs = (addr.startswith("recv_") and idx in used_recv) or (
                    addr.startswith("change_") and idx in used_change
                )
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal("0.1") if has_txs else Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=selective)
        wallet_port = MockCryptoWalletPort([wallet])

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        used, results = await use_case._discover_wallet_addresses(
            wallet,
            CoinType.BITCOIN,
            fetcher=fetcher,
            integrations={},
        )

        found_addrs = {da.address for da in used}
        for i in used_recv:
            assert f"recv_{i}" in found_addrs
        for i in used_change:
            assert f"change_{i}" in found_addrs

    @pytest.mark.asyncio
    async def test_combined_fetch_sends_both_chains_together(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()

        def no_txs(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=False,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=no_txs)
        wallet_port = MockCryptoWalletPort([wallet])

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case._discover_wallet_addresses(
            wallet,
            CoinType.BITCOIN,
            fetcher=fetcher,
            integrations={},
        )

        for call in fetcher.fetch_calls:
            has_recv = any(a.startswith("recv_") for a in call.addresses)
            has_change = any(a.startswith("change_") for a in call.addresses)
            assert has_recv and has_change

    @pytest.mark.asyncio
    async def test_returns_accumulated_fetch_results(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_derived_wallet()

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                has_txs = addr == "recv_0"
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=has_txs,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="BTC",
                            balance=Dezimal("1.5") if has_txs else Dezimal(0),
                            type=CryptoCurrencyType.NATIVE,
                        )
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)
        wallet_port = MockCryptoWalletPort([wallet])

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        used, results = await use_case._discover_wallet_addresses(
            wallet,
            CoinType.BITCOIN,
            fetcher=fetcher,
            integrations={},
        )

        assert "recv_0" in results
        assert results["recv_0"].assets[0].balance == Dezimal("1.5")


class TestProcessDiscoveryBatch:
    def test_all_used_resets_gap(self):
        batch = [
            DerivedAddress(
                index=i, path=f"m/0/{i}", address=f"a_{i}", pubkey=f"p_{i}", change=0
            )
            for i in range(5)
        ]
        fetch_results = {
            f"a_{i}": CryptoFetchResult(
                address=f"a_{i}",
                has_txs=True,
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal("0.1"),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            )
            for i in range(5)
        }
        gap, used = FetchCryptoDataImpl._process_discovery_batch(
            batch, fetch_results, 0
        )
        assert gap == 0
        assert len(used) == 5

    def test_no_used_increments_gap(self):
        batch = [
            DerivedAddress(
                index=i, path=f"m/0/{i}", address=f"a_{i}", pubkey=f"p_{i}", change=0
            )
            for i in range(5)
        ]
        fetch_results = {
            f"a_{i}": CryptoFetchResult(
                address=f"a_{i}",
                has_txs=False,
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal(0),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            )
            for i in range(5)
        }
        gap, used = FetchCryptoDataImpl._process_discovery_batch(
            batch, fetch_results, 0
        )
        assert gap == 5
        assert len(used) == 0

    def test_stops_at_gap_threshold(self):
        batch = [
            DerivedAddress(
                index=i, path=f"m/0/{i}", address=f"a_{i}", pubkey=f"p_{i}", change=0
            )
            for i in range(UNUSED_GAP + 5)
        ]
        fetch_results = {
            f"a_{i}": CryptoFetchResult(
                address=f"a_{i}",
                has_txs=False,
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal(0),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            )
            for i in range(UNUSED_GAP + 5)
        }
        gap, used = FetchCryptoDataImpl._process_discovery_batch(
            batch, fetch_results, 0
        )
        assert gap == UNUSED_GAP
        assert len(used) == 0


class TestMapDerivedToHDAddresses:
    def test_mapping(self):
        derived = [
            DerivedAddress(
                index=0,
                path="m/84'/0'/0'/0/0",
                address="addr_0",
                pubkey="pub_0",
                change=0,
            ),
            DerivedAddress(
                index=1,
                path="m/84'/0'/0'/1/1",
                address="addr_1",
                pubkey="pub_1",
                change=1,
            ),
        ]
        data_by_address = {
            "addr_0": CryptoFetchResult(
                address="addr_0",
                assets=[
                    CryptoFetchedPosition(
                        id=uuid4(),
                        symbol="BTC",
                        balance=Dezimal("1.5"),
                        type=CryptoCurrencyType.NATIVE,
                    )
                ],
            ),
            "addr_1": None,
        }
        result = FetchCryptoDataImpl._map_derived_to_hd_addresses(
            derived, data_by_address
        )

        assert len(result) == 2
        assert result[0].address == "addr_0"
        assert result[0].index == 0
        assert result[0].change == 0
        assert result[0].path == "m/84'/0'/0'/0/0"
        assert result[0].pubkey == "pub_0"
        assert result[0].balance == Dezimal("1.5")
        assert result[1].address == "addr_1"
        assert result[1].change == 1
        assert result[1].balance == Dezimal("0")


class TestMergeAddressAssets:
    def test_merge_same_native(self):
        r1 = CryptoFetchResult(
            address="a1",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="BTC",
                    balance=Dezimal("1.0"),
                    type=CryptoCurrencyType.NATIVE,
                )
            ],
        )
        r2 = CryptoFetchResult(
            address="a2",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="BTC",
                    balance=Dezimal("2.0"),
                    type=CryptoCurrencyType.NATIVE,
                )
            ],
        )
        merged = FetchCryptoDataImpl._merge_address_assets([r1, r2])
        assert len(merged) == 1
        assert merged[0].amount == Dezimal("3.0")

    def test_merge_token_by_contract(self):
        r1 = CryptoFetchResult(
            address="a1",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="USDT",
                    balance=Dezimal("100"),
                    type=CryptoCurrencyType.TOKEN,
                    contract_address="0xdac17",
                )
            ],
        )
        r2 = CryptoFetchResult(
            address="a2",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="USDT",
                    balance=Dezimal("50"),
                    type=CryptoCurrencyType.TOKEN,
                    contract_address="0xDAC17",
                )
            ],
        )
        merged = FetchCryptoDataImpl._merge_address_assets([r1, r2])
        assert len(merged) == 1
        assert merged[0].amount == Dezimal("150")

    def test_native_and_contractless_token_with_same_symbol_do_not_merge(self):
        # Unmapped Zerion rows are TOKEN with no contract; they must not be
        # summed into the NATIVE row that shares their symbol and chain.
        r1 = CryptoFetchResult(
            address="a1",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="ETH",
                    balance=Dezimal("1.0"),
                    type=CryptoCurrencyType.NATIVE,
                    chain="ethereum",
                )
            ],
        )
        r2 = CryptoFetchResult(
            address="a2",
            assets=[
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="ETH",
                    balance=Dezimal("2.0"),
                    type=CryptoCurrencyType.NATIVE,
                    chain="ethereum",
                ),
                CryptoFetchedPosition(
                    id=uuid4(),
                    symbol="ETH",
                    balance=Dezimal("5.0"),
                    type=CryptoCurrencyType.TOKEN,
                    chain="ethereum",
                ),
            ],
        )
        merged = FetchCryptoDataImpl._merge_address_assets([r1, r2])

        assert len(merged) == 2
        by_type = {p.type: p for p in merged}
        assert by_type[CryptoCurrencyType.NATIVE].amount == Dezimal("3.0")
        assert by_type[CryptoCurrencyType.TOKEN].amount == Dezimal("5.0")


class TestCollectAssetIdentifiers:
    def test_fetcher_priced_assets_are_skipped(self):
        wallet = CryptoCurrencyWallet(
            id=uuid4(),
            assets=[
                CryptoCurrencyPosition(
                    id=uuid4(),
                    symbol="ETH",
                    amount=Dezimal("1"),
                    type=CryptoCurrencyType.NATIVE,
                ),
                CryptoCurrencyPosition(
                    id=uuid4(),
                    symbol="USDC",
                    amount=Dezimal("1"),
                    type=CryptoCurrencyType.TOKEN,
                    contract_address="0xUSDC",
                ),
                CryptoCurrencyPosition(
                    id=uuid4(),
                    symbol="ZNATIVE",
                    amount=Dezimal("1"),
                    type=CryptoCurrencyType.NATIVE,
                    market_value=Dezimal("50"),
                ),
                CryptoCurrencyPosition(
                    id=uuid4(),
                    symbol="ZTOKEN",
                    amount=Dezimal("1"),
                    type=CryptoCurrencyType.TOKEN,
                    contract_address="0xZTOKEN",
                    market_value=Dezimal("50"),
                ),
            ],
        )

        addresses, symbols = FetchCryptoDataImpl._collect_asset_identifiers([wallet])

        assert symbols == {"ETH"}
        assert addresses == {"0xusdc"}


class TestFetcherSuppliedValueAndDedup:
    @staticmethod
    def _saved_wallet_assets(position_port, wallet_id):
        saved_position = position_port.saved[0]
        crypto_wallets = saved_position.products["CRYPTO"].entries
        target_wallet = next(w for w in crypto_wallets if w.id == wallet_id)
        return target_wallet.assets

    @pytest.mark.asyncio
    async def test_fetcher_supplied_value_bypasses_pricing(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_manual_wallet(addresses=["addr_1"])
        wallet_port = MockCryptoWalletPort([wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=True,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="aUSDC",
                            balance=Dezimal("100"),
                            type=CryptoCurrencyType.TOKEN,
                            contract_address="0xausdc",
                            chain="ethereum",
                            protocol="Aave V3",
                            position_type=CryptoPositionType.SUPPLIED,
                            market_value=Dezimal("100.10"),
                            currency="EUR",
                        ),
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="OTHER",
                            balance=Dezimal("10"),
                            type=CryptoCurrencyType.TOKEN,
                            contract_address="0xother",
                            chain="ethereum",
                        ),
                    ],
                )
            return CryptoFetchResults(results=results)

        # The provider prices the fetcher-priced contract too, at a value that
        # would give 200 EUR if the pipeline re-priced it from the map.
        crypto_asset_info.get_prices_by_addresses = AsyncMock(
            return_value={
                "0xausdc": {"EUR": Dezimal("2")},
                "0xother": {"EUR": Dezimal("3")},
            }
        )

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assets = self._saved_wallet_assets(position_port, wallet.id)
        by_symbol = {a.symbol: a for a in assets}
        supplied = by_symbol["aUSDC"]
        other = by_symbol["OTHER"]

        assert supplied.market_value == Dezimal("100.10")
        assert supplied.currency == "EUR"
        assert supplied.protocol == "Aave V3"
        assert supplied.chain == "ethereum"
        assert supplied.position_type == CryptoPositionType.SUPPLIED
        assert supplied.crypto_asset is None

        # The map-priced sibling proves the price map was live and applied.
        assert other.market_value == Dezimal("30")

        crypto_asset_info.get_prices_by_addresses.assert_awaited_once_with(
            ["0xother"], fiat_isos=["EUR"]
        )
        crypto_asset_registry.get_by_symbol.assert_awaited_once_with("OTHER")
        crypto_asset_info.get_by_symbol.assert_awaited_once_with("OTHER")

    @pytest.mark.asyncio
    async def test_supplied_and_borrowed_legs_do_not_merge(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet = _make_manual_wallet(addresses=["addr_1"])
        wallet_port = MockCryptoWalletPort([wallet])

        def fetcher_fn(request: CryptoFetchRequest):
            results = {}
            for addr in request.addresses:
                results[addr] = CryptoFetchResult(
                    address=addr,
                    has_txs=True,
                    assets=[
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="USDC",
                            balance=Dezimal("100"),
                            type=CryptoCurrencyType.TOKEN,
                            contract_address="0xusdc",
                            chain="ethereum",
                            protocol="Aave V3",
                            position_type=CryptoPositionType.SUPPLIED,
                            market_value=Dezimal("100"),
                            currency="EUR",
                        ),
                        CryptoFetchedPosition(
                            id=uuid4(),
                            symbol="USDC",
                            balance=Dezimal("-40"),
                            type=CryptoCurrencyType.TOKEN,
                            contract_address="0xusdc",
                            chain="ethereum",
                            protocol="Aave V3",
                            position_type=CryptoPositionType.BORROWED,
                            market_value=Dezimal("-40"),
                            currency="EUR",
                        ),
                    ],
                )
            return CryptoFetchResults(results=results)

        fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assets = self._saved_wallet_assets(position_port, wallet.id)
        usdc_assets = [a for a in assets if a.symbol == "USDC"]

        assert len(usdc_assets) == 2
        assert {a.position_type for a in usdc_assets} == {
            CryptoPositionType.SUPPLIED,
            CryptoPositionType.BORROWED,
        }


class TestIncludeWalletTokensGrouping:
    @pytest.mark.asyncio
    async def test_partitions_manual_addresses_by_wallet_flag(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet_true = _make_manual_wallet(
            addresses=["addr_true"], include_wallet_tokens=True
        )
        wallet_false = _make_manual_wallet(
            addresses=["addr_false"], include_wallet_tokens=False
        )
        wallet_port = MockCryptoWalletPort([wallet_true, wallet_false])
        fetcher = MockCryptoEntityFetcher()

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        flag_by_address = {}
        for call in fetcher.fetch_calls:
            for addr in call.addresses:
                flag_by_address[addr] = call.include_wallet_tokens

        assert flag_by_address["addr_true"] is True
        assert flag_by_address["addr_false"] is False

        # One request per distinct flag value, not needlessly split further.
        assert {call.include_wallet_tokens for call in fetcher.fetch_calls} == {
            True,
            False,
        }

    @pytest.mark.asyncio
    async def test_single_request_when_all_wallets_share_flag_value(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet_a = _make_manual_wallet(addresses=["addr_a"], include_wallet_tokens=True)
        wallet_b = _make_manual_wallet(addresses=["addr_b"], include_wallet_tokens=True)
        wallet_port = MockCryptoWalletPort([wallet_a, wallet_b])
        fetcher = MockCryptoEntityFetcher()

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
        )

        await use_case.execute(
            FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
        )

        assert len(fetcher.fetch_calls) == 1
        first_call = fetcher.fetch_calls[0]
        assert first_call.include_wallet_tokens is True
        assert set(first_call.addresses) == {"addr_a", "addr_b"}


class TestFetchCryptoDataErrorReporting:
    @pytest.mark.asyncio
    async def test_partial_failure_is_reported(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        ethereum = native_entities.ETHEREUM
        wallet_port = MockCryptoWalletPort(
            [
                _make_manual_wallet(),
                _make_manual_wallet(entity_id=ethereum.id),
            ]
        )
        error = RuntimeError("eth boom")
        failing_fetcher = MockCryptoEntityFetcher(
            results_fn=lambda request: (_ for _ in ()).throw(error)
        )
        reporter = MagicMock()

        use_case = FetchCryptoDataImpl(
            position_port,
            {
                BITCOIN_ENTITY: MockCryptoEntityFetcher(),
                ethereum: failing_fetcher,
            },
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
            reporter,
        )

        result = await use_case.execute(FetchRequest(features=[Feature.POSITION]))

        assert result.code == FetchResultCode.PARTIALLY_COMPLETED
        reporter.capture_exception.assert_called_once()
        assert reporter.capture_exception.call_args.args[0] is error
        tags = reporter.capture_exception.call_args.kwargs["tags"]
        assert tags["use_case"] == "fetch_crypto_data"
        assert tags["entity"] == ethereum.name

    @pytest.mark.asyncio
    async def test_single_entity_failure_is_not_reported(
        self,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        wallet_port = MockCryptoWalletPort([_make_manual_wallet()])
        failing_fetcher = MockCryptoEntityFetcher(
            results_fn=lambda request: (_ for _ in ()).throw(RuntimeError("btc boom"))
        )
        reporter = MagicMock()

        use_case = FetchCryptoDataImpl(
            position_port,
            {BITCOIN_ENTITY: failing_fetcher},
            wallet_port,
            crypto_asset_registry,
            crypto_asset_info,
            last_fetches_port,
            ext_int_port,
            tx_handler,
            public_key_derivation,
            tracked_updates_port,
            config_port,
            reporter,
        )

        with pytest.raises(RuntimeError):
            await use_case.execute(
                FetchRequest(entity_id=BITCOIN_ID, features=[Feature.POSITION])
            )

        reporter.capture_exception.assert_not_called()


def _hd_address(index, change=0, balance="0"):
    kind = "change" if change else "recv"
    return HDAddress(
        address=f"{kind}_{index}",
        index=index,
        change=change,
        path=f"m/84'/0'/{change}/{index}",
        pubkey=f"pub_{kind}_{index}",
        balance=Dezimal(balance),
    )


class TestWalletDiscoveryInterval:
    KNOWN = {"recv_0": "1.5", "change_0": "0"}

    @pytest.fixture
    def wallet(self):
        return _make_derived_wallet(
            hd_addresses=[_hd_address(0, balance="1.5"), _hd_address(0, change=1)]
        )

    @pytest.fixture
    def run(
        self,
        wallet,
        position_port,
        crypto_asset_registry,
        crypto_asset_info,
        last_fetches_port,
        ext_int_port,
        tx_handler,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    ):
        async def _run(
            interval=None, hours_since_search=None, balances=None, deep=False
        ):
            if interval:
                config_port.load_sections.return_value = PartialSettings(
                    data=DataConfig(walletDiscovery=WalletDiscoveryConfig(interval))
                )
            if hours_since_search is not None:
                tracked_updates_port.get_last_executed.return_value = datetime.now(
                    timezone.utc
                ) - timedelta(hours=hours_since_search)
            used = balances or self.KNOWN

            def fetcher_fn(request: CryptoFetchRequest):
                return CryptoFetchResults(
                    results={
                        addr: CryptoFetchResult(
                            address=addr,
                            has_txs=addr in used,
                            assets=[
                                CryptoFetchedPosition(
                                    id=uuid4(),
                                    symbol="BTC",
                                    balance=Dezimal(used.get(addr, "0")),
                                    type=CryptoCurrencyType.NATIVE,
                                )
                            ],
                        )
                        for addr in request.addresses
                    }
                )

            fetcher = MockCryptoEntityFetcher(results_fn=fetcher_fn)
            self.wallet_port = MockCryptoWalletPort([wallet])
            use_case = FetchCryptoDataImpl(
                position_port,
                {BITCOIN_ENTITY: fetcher},
                self.wallet_port,
                crypto_asset_registry,
                crypto_asset_info,
                last_fetches_port,
                ext_int_port,
                tx_handler,
                public_key_derivation,
                tracked_updates_port,
                config_port,
            )
            await use_case.execute(
                FetchRequest(
                    entity_id=BITCOIN_ID,
                    features=[Feature.POSITION],
                    fetch_options=FetchOptions(deep=deep),
                )
            )
            return [call.addresses for call in fetcher.fetch_calls]

        return _run

    @staticmethod
    def _saved_amount(position_port):
        wallet = position_port.saved[0].products[ProductType.CRYPTO].entries[0]
        return sum((asset.amount for asset in wallet.assets), Dezimal(0))

    @pytest.mark.asyncio
    async def test_searches_40_addresses_the_first_time(
        self, run, wallet, tracked_updates_port
    ):
        known, searched = await run()

        assert known == ["recv_0", "change_0"]
        assert len(searched) == 40
        key, _ = tracked_updates_port.update_last_executed.await_args.args
        assert key == f"WALLET_DISCOVERY:{wallet.id}"

    @pytest.mark.asyncio
    async def test_only_checks_the_next_addresses_within_the_default_interval(
        self, run, position_port, tracked_updates_port
    ):
        calls = await run(hours_since_search=11)

        assert calls == [["recv_0", "change_0"], ["recv_1", "change_1"]]
        assert self._saved_amount(position_port) == Dezimal("1.5")
        assert self.wallet_port.inserted_hd_addresses == {}
        tracked_updates_port.update_last_executed.assert_not_awaited()

    @pytest.mark.parametrize(
        "interval,hours_since_search,expected",
        [
            (None, 13, True),
            (WalletDiscoveryInterval.EVERY_UPDATE, 0.1, True),
            (WalletDiscoveryInterval.SIX_HOURS, 5, False),
            (WalletDiscoveryInterval.SIX_HOURS, 7, True),
            (WalletDiscoveryInterval.TWELVE_HOURS, 11, False),
            (WalletDiscoveryInterval.DAY, 13, False),
            (WalletDiscoveryInterval.DAY, 25, True),
            (WalletDiscoveryInterval.DAY, -100, True),
        ],
    )
    @pytest.mark.asyncio
    async def test_searches_again_after_the_interval(
        self, run, interval, hours_since_search, expected
    ):
        calls = await run(interval, hours_since_search)

        assert (len(calls[-1]) == 40) is expected

    @pytest.mark.asyncio
    async def test_searches_when_the_next_address_was_used(self, run, position_port):
        calls = await run(
            hours_since_search=1, balances={**self.KNOWN, "recv_1": "0.5"}
        )

        assert len(calls[-1]) == 40
        assert self._saved_amount(position_port) == Dezimal("2")
        [inserted] = self.wallet_port.inserted_hd_addresses.values()
        assert [a.address for a in inserted] == ["recv_1"]

    @pytest.mark.asyncio
    async def test_finds_the_change_of_a_payment_at_once(self, run, position_port):
        calls = await run(
            hours_since_search=1,
            balances={"recv_0": "0", "change_0": "0", "change_4": "1.2"},
        )

        assert len(calls[1]) == 40
        assert self._saved_amount(position_port) == Dezimal("1.2")

    @pytest.mark.asyncio
    async def test_deep_fetch_always_searches(self, run):
        calls = await run(hours_since_search=1, deep=True)

        assert len(calls[-1]) == 40

    @pytest.mark.asyncio
    async def test_uses_the_default_interval_when_settings_fail(self, run, config_port):
        config_port.load_sections.side_effect = RuntimeError("no settings")

        assert len((await run(hours_since_search=11))[-1]) == 2
        assert len((await run(hours_since_search=13))[-1]) == 40

    @pytest.mark.asyncio
    async def test_does_not_ask_twice_for_the_same_address(self):
        fetcher = MockCryptoEntityFetcher()

        await FetchCryptoDataImpl._fetch_addresses(["a", "b", "a"], fetcher, {})

        assert fetcher.fetch_calls[0].addresses == ["a", "b"]
