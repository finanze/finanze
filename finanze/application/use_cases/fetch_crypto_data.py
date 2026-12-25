import asyncio
import logging
import os
from asyncio import Lock
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID, uuid4

from dateutil.tz import tzlocal

from application.ports.config_port import ConfigPort
from application.ports.crypto_asset_port import CryptoAssetRegistryPort
from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from application.ports.crypto_price_provider import CryptoAssetInfoProvider
from application.ports.crypto_wallet_port import CryptoWalletPort
from application.ports.error_reporter_port import ErrorReporterPort
from application.ports.external_integration_port import ExternalIntegrationPort
from application.ports.last_fetches_port import LastFetchesPort
from application.ports.position_port import PositionPort
from application.ports.public_key_derivation import PublicKeyDerivation
from application.ports.tracked_updates_port import TrackedUpdatesPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.use_cases.derive_crypto_addresses import get_coin_type_from_entity_id
from application.use_cases.fetch_financial_data import handle_cooldown
from domain import native_entities
from domain.crypto import (
    CryptoFetchRequest,
    CryptoCurrencyType,
    AddressSource,
    CryptoFetchResult,
    CryptoFetchedPosition,
    CryptoWallet,
    HDAddress,
    crypto_rate_key,
)
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityType, Feature
from domain.exception.exceptions import (
    EntityNotFound,
    ExecutionConflict,
    IncompleteFetchData,
)
from domain.external_integration import (
    EnabledExternalIntegrations,
    ExternalIntegrationType,
)
from domain.fetch_record import FetchRecord
from domain.fetch_result import (
    FetchedData,
    FetchOptions,
    FetchRequest,
    FetchResult,
    FetchResultCode,
)
from domain.global_position import (
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    GlobalPosition,
    ProductType,
)
from domain.public_key import AddressDerivationRequest, DerivedAddress
from domain.settings import DEFAULT_WALLET_DISCOVERY_INTERVAL, SettingsSection
from domain.use_cases.fetch_crypto_data import FetchCryptoData

TARGET_FIAT = "EUR"
CRYPTO_POSITION_UPDATE_COOLDOWN = int(
    os.environ.get("CRYPTO_POSITION_UPDATE_COOLDOWN", 120)
)
UNUSED_GAP = 15
DERIVATION_BATCH_SIZE = 20


def _discovery_key(wallet_id: UUID) -> str:
    return f"WALLET_DISCOVERY:{wallet_id}"


class FetchCryptoDataImpl(FetchCryptoData):
    def __init__(
        self,
        position_port: PositionPort,
        entity_fetchers: dict[Entity, CryptoEntityFetcher],
        crypto_wallet_port: CryptoWalletPort,
        crypto_asset_registry_port: CryptoAssetRegistryPort,
        crypto_asset_info_provider: CryptoAssetInfoProvider,
        last_fetches_port: LastFetchesPort,
        external_integration_port: ExternalIntegrationPort,
        transaction_handler_port: TransactionHandlerPort,
        public_key_derivation: PublicKeyDerivation,
        tracked_updates_port: TrackedUpdatesPort,
        config_port: ConfigPort,
        error_reporter: Optional[ErrorReporterPort] = None,
    ):
        self._position_port = position_port
        self._entity_fetchers = entity_fetchers
        self._crypto_wallet_port = crypto_wallet_port
        self._crypto_asset_info_provider = crypto_asset_info_provider
        self._crypto_asset_registry_port = crypto_asset_registry_port
        self._last_fetches_port = last_fetches_port
        self._external_integration_port = external_integration_port
        self._transaction_handler_port = transaction_handler_port
        self._public_key_derivation = public_key_derivation
        self._tracked_updates_port = tracked_updates_port
        self._config_port = config_port
        self._error_reporter = error_reporter

        self._locks: dict[UUID, Lock] = {}

        self._log = logging.getLogger(__name__)

    def _get_lock(self, entity_id: UUID) -> Lock:
        if entity_id not in self._locks:
            self._locks[entity_id] = asyncio.Lock()
        return self._locks[entity_id]

    async def execute(self, fetch_request: FetchRequest) -> FetchResult:
        entity_id = fetch_request.entity_id

        connected_entities = await self._crypto_wallet_port.get_connected_entities()

        if entity_id:
            entity = native_entities.get_native_by_id(
                entity_id, EntityType.CRYPTO_WALLET
            )
            if not entity:
                raise EntityNotFound(entity_id)
            if entity_id not in connected_entities:
                return FetchResult(FetchResultCode.NOT_CONNECTED)
            entities = [entity]
        else:
            entities = [
                e for e in native_entities.NATIVE_ENTITIES if e.id in connected_entities
            ]

        for entity in entities:
            last_fetch = await self._last_fetches_port.get_by_entity_id(entity.id)
            result = handle_cooldown(last_fetch, CRYPTO_POSITION_UPDATE_COOLDOWN)
            if result:
                return result

        enabled_integrations = (
            await self._external_integration_port.get_payloads_by_type(
                ExternalIntegrationType.CRYPTO_PROVIDER
            )
        )

        fetched_data = []
        exception = None
        failures: List[tuple[Entity, Exception]] = []
        incomplete: list[dict] = []
        for entity in entities:
            lock = self._get_lock(entity.id)

            if lock.locked():
                raise ExecutionConflict()

            async with lock:
                specific_fetcher = self._entity_fetchers[entity]

                try:
                    fetched_data.append(
                        await self.get_data(
                            entity,
                            specific_fetcher,
                            fetch_request.fetch_options,
                            enabled_integrations,
                        )
                    )
                except IncompleteFetchData as e:
                    self._log.warning("%s: %s", entity.name, e)
                    incomplete.append(await self._describe_incomplete(entity, e))
                except Exception as e:
                    self._log.exception(e)
                    exception = e
                    failures.append((entity, e))

        details = {"incomplete": incomplete} if incomplete else None
        if incomplete and len(entities) == 1:
            return FetchResult(FetchResultCode.INCOMPLETE_DATA, details=details)

        code = (
            FetchResultCode.COMPLETED
            if not exception and not incomplete
            else FetchResultCode.PARTIALLY_COMPLETED
        )
        # Surfaced as an unexpected error response, which is reported there.
        if exception and len(entities) == 1:
            raise exception

        if self._error_reporter:
            for entity, error in failures:
                self._error_reporter.capture_exception(
                    error,
                    tags={
                        "use_case": "fetch_crypto_data",
                        "entity": entity.name,
                    },
                )

        return FetchResult(code, data=fetched_data, details=details)

    async def _describe_incomplete(
        self, entity: Entity, error: IncompleteFetchData
    ) -> dict:
        records = await self._last_fetches_port.get_by_entity_id(entity.id)
        last_complete = max(
            (r.date for r in records if r.feature == Feature.POSITION), default=None
        )
        return {
            "entity": entity.name,
            "affected": error.affected,
            "last_complete": last_complete.isoformat() if last_complete else None,
        }

    async def get_data(
        self,
        entity: Entity,
        specific_fetcher: CryptoEntityFetcher,
        options: FetchOptions,
        integrations: EnabledExternalIntegrations,
    ) -> FetchedData:
        entity_wallets = await self._crypto_wallet_port.get_by_entity_id(
            entity.id, hd_addresses=True
        )

        manual_wallets = [
            w for w in entity_wallets if w.address_source == AddressSource.MANUAL
        ]
        derived_wallets = [
            w for w in entity_wallets if w.address_source == AddressSource.DERIVED
        ]

        _, address_wallet_id = self._collect_manual_addresses(manual_wallets)
        known_derived_addresses = self._collect_known_derived_addresses(derived_wallets)

        address_groups = self._group_addresses_by_include_wallet_tokens(
            manual_wallets, known_derived_addresses
        )
        data_by_address: dict[str, CryptoFetchResult | None] = {}
        for include_wallet_tokens, addresses in address_groups.items():
            if not addresses:
                continue
            group_results = await self._fetch_addresses(
                addresses, specific_fetcher, integrations, include_wallet_tokens
            )
            data_by_address.update(group_results)

        known_results_by_wallet = self._split_results_by_wallet(
            data_by_address, derived_wallets
        )

        started_at = datetime.now(tzlocal())
        (
            derived_new_addresses,
            derived_results,
            searched_wallets,
        ) = await self._resolve_derived_addresses(
            entity,
            derived_wallets,
            specific_fetcher,
            integrations,
            known_results_by_wallet,
            options,
        )
        data_by_address.update(derived_results)

        for wallet in derived_wallets:
            if not wallet.hd_wallet:
                continue
            all_wallet_addrs = {a.address for a in wallet.hd_wallet.addresses}
            all_wallet_addrs |= {
                da.address for da in derived_new_addresses.get(wallet.id, [])
            }
            for addr in all_wallet_addrs:
                address_wallet_id[addr] = wallet.id

        address_data_by_wallet_id = self._group_results_by_wallet(
            data_by_address, address_wallet_id
        )

        candidate_wallets = self._build_candidate_wallets(
            entity_wallets, address_data_by_wallet_id
        )

        contract_addresses, native_symbols = self._collect_asset_identifiers(
            candidate_wallets
        )

        price_map = await self._get_price_map(contract_addresses, native_symbols)

        wallets = []
        for w in candidate_wallets:
            wallet = await self._process_wallet_data(w, price_map)
            wallets.append(wallet)

        products = {ProductType.CRYPTO: CryptoCurrencies(wallets)}

        position = GlobalPosition(
            id=uuid4(),
            entity=entity,
            products=products,
        )

        async with self._transaction_handler_port.start():
            await self._position_port.save(position)

            for wallet_id, new_derived in derived_new_addresses.items():
                hd_addresses = self._map_derived_to_hd_addresses(
                    new_derived, data_by_address
                )
                if hd_addresses:
                    await self._crypto_wallet_port.insert_hd_addresses(
                        wallet_id, hd_addresses
                    )

            for wallet in derived_wallets:
                if not wallet.hd_wallet:
                    continue
                balances = self._extract_address_balances(
                    [a.address for a in wallet.hd_wallet.addresses],
                    data_by_address,
                )
                if balances:
                    await self._crypto_wallet_port.update_hd_address_balances(
                        wallet.id, balances
                    )

            for wallet_id in searched_wallets:
                await self._tracked_updates_port.update_last_executed(
                    _discovery_key(wallet_id), started_at
                )

            await self._update_last_fetch(entity.id, [Feature.POSITION])

            return FetchedData(
                position=position,
            )

    @staticmethod
    def _collect_asset_identifiers(
        wallets: list[CryptoCurrencyWallet],
    ) -> tuple[set[str], set[str]]:
        contract_addresses = set()
        native_symbols = set()
        for wallet in wallets:
            for asset in wallet.assets:
                if asset.market_value is not None:
                    continue
                if asset.type == CryptoCurrencyType.TOKEN and asset.contract_address:
                    contract_addresses.add(asset.contract_address.lower())
                elif asset.type == CryptoCurrencyType.NATIVE:
                    native_symbols.add(asset.symbol)
        return contract_addresses, native_symbols

    @staticmethod
    def _collect_manual_addresses(
        manual_wallets: list[CryptoWallet],
    ) -> tuple[list[str], dict[str, UUID]]:
        addresses = []
        address_wallet_id = {}
        for w in manual_wallets:
            for address in w.addresses:
                addresses.append(address)
                address_wallet_id[address] = w.id
        return addresses, address_wallet_id

    @staticmethod
    def _collect_known_derived_addresses(
        derived_wallets: list[CryptoWallet],
    ) -> list[str]:
        addresses = []
        for w in derived_wallets:
            if w.hd_wallet:
                addresses.extend(a.address for a in w.hd_wallet.addresses)
        return addresses

    @staticmethod
    def _group_addresses_by_include_wallet_tokens(
        manual_wallets: list[CryptoWallet],
        known_derived_addresses: list[str],
    ) -> dict[bool, list[str]]:
        groups: dict[bool, list[str]] = {}
        for w in manual_wallets:
            group = groups.setdefault(w.include_wallet_tokens, [])
            group.extend(w.addresses)

        # Derived/HD addresses are not (yet) subject to this flag; they stay
        # on the default group, merging into it to keep the common case
        # (a single flag value across an entity's manual wallets) as one
        # request instead of needlessly splitting it.
        if known_derived_addresses:
            group = groups.setdefault(False, [])
            group.extend(known_derived_addresses)

        return groups

    @staticmethod
    def _split_results_by_wallet(
        results: dict[str, CryptoFetchResult | None],
        derived_wallets: list[CryptoWallet],
    ) -> dict[UUID, dict[str, CryptoFetchResult | None]]:
        by_wallet: dict[UUID, dict[str, CryptoFetchResult | None]] = {}
        for wallet in derived_wallets:
            if not wallet.hd_wallet:
                continue
            wallet_results = {}
            for hd_addr in wallet.hd_wallet.addresses:
                if hd_addr.address in results:
                    wallet_results[hd_addr.address] = results[hd_addr.address]
            by_wallet[wallet.id] = wallet_results
        return by_wallet

    async def _resolve_derived_addresses(
        self,
        entity: Entity,
        derived_wallets: list[CryptoWallet],
        fetcher: CryptoEntityFetcher,
        integrations: EnabledExternalIntegrations,
        known_results_by_wallet: dict[UUID, dict[str, CryptoFetchResult | None]],
        options: FetchOptions,
    ) -> tuple[
        dict[UUID, list[DerivedAddress]],
        dict[str, CryptoFetchResult | None],
        list[UUID],
    ]:
        new_derived_by_wallet: dict[UUID, list[DerivedAddress]] = {}
        all_results: dict[str, CryptoFetchResult | None] = {}
        searched_wallets: list[UUID] = []
        interval = await self._get_discovery_interval() if derived_wallets else None

        for wallet in derived_wallets:
            if not wallet.hd_wallet:
                continue

            coin_type = get_coin_type_from_entity_id(entity.id)
            pre_fetched = known_results_by_wallet.get(wallet.id, {})
            if not options.deep and not await self._needs_discovery(
                wallet, coin_type, fetcher, integrations, pre_fetched, interval
            ):
                continue

            new_derived, wallet_results = await self._discover_wallet_addresses(
                wallet, coin_type, fetcher, integrations, pre_fetched
            )
            new_derived_by_wallet[wallet.id] = new_derived
            all_results.update(wallet_results)
            searched_wallets.append(wallet.id)

        return new_derived_by_wallet, all_results, searched_wallets

    async def _get_discovery_interval(self) -> timedelta:
        try:
            settings = await self._config_port.load_sections({SettingsSection.DATA})
            return settings.data.walletDiscovery.interval.duration
        except Exception:
            self._log.warning(
                "Could not load the wallet discovery interval, using the default",
                exc_info=True,
            )
            return DEFAULT_WALLET_DISCOVERY_INTERVAL.duration

    async def _needs_discovery(
        self,
        wallet: CryptoWallet,
        coin_type,
        fetcher: CryptoEntityFetcher,
        integrations: EnabledExternalIntegrations,
        known_results: dict[str, CryptoFetchResult | None],
        interval: timedelta,
    ) -> bool:
        last_search = await self._tracked_updates_port.get_last_executed(
            _discovery_key(wallet.id)
        )
        if last_search is None:
            return True
        elapsed = datetime.now(tzlocal()) - last_search
        if not timedelta(0) <= elapsed < interval:
            return True

        # Spending sends the change to an address that may still be unknown, and
        # until it is found the wallet would look emptier than it is.
        if any(
            self._get_native_balance(known_results.get(a.address)) != a.balance
            for a in wallet.hd_wallet.addresses
        ):
            return True

        return await self._next_addresses_used(wallet, coin_type, fetcher, integrations)

    async def _next_addresses_used(
        self,
        wallet: CryptoWallet,
        coin_type,
        fetcher: CryptoEntityFetcher,
        integrations: EnabledExternalIntegrations,
    ) -> bool:
        next_receiving = self._next_index(wallet, change=0)
        next_change = self._next_index(wallet, change=1)
        derived = self._public_key_derivation.calculate(
            AddressDerivationRequest(
                xpub=wallet.hd_wallet.xpub,
                coin=coin_type,
                receiving_range=(next_receiving, next_receiving + 1),
                change_range=(next_change, next_change + 1),
                script_type=wallet.hd_wallet.script_type,
            )
        )
        addresses = [da.address for da in [*derived.receiving, *derived.change]]
        results = await self._fetch_addresses(addresses, fetcher, integrations)
        return any(result and result.has_txs for result in results.values())

    @staticmethod
    def _next_index(wallet: CryptoWallet, change: int) -> int:
        return (
            max(
                (a.index for a in wallet.hd_wallet.addresses if a.change == change),
                default=-1,
            )
            + 1
        )

    async def _discover_wallet_addresses(
        self,
        wallet: CryptoWallet,
        coin_type,
        fetcher: CryptoEntityFetcher,
        integrations: EnabledExternalIntegrations,
        known_results: dict[str, CryptoFetchResult | None] = None,
    ) -> tuple[list[DerivedAddress], dict[str, CryptoFetchResult | None]]:
        accumulated_results: dict[str, CryptoFetchResult | None] = dict(
            known_results or {}
        )

        recv_gap = 0
        change_gap = 0
        recv_idx = self._next_index(wallet, change=0)
        change_idx = self._next_index(wallet, change=1)
        used_derived: list[DerivedAddress] = []

        while recv_gap < UNUSED_GAP or change_gap < UNUSED_GAP:
            recv_batch = []
            change_batch = []
            recv_range = (0, 0)
            change_range = (0, 0)

            if recv_gap < UNUSED_GAP:
                recv_range = (recv_idx, recv_idx + DERIVATION_BATCH_SIZE)
            if change_gap < UNUSED_GAP:
                change_range = (change_idx, change_idx + DERIVATION_BATCH_SIZE)

            result = self._public_key_derivation.calculate(
                AddressDerivationRequest(
                    xpub=wallet.hd_wallet.xpub,
                    coin=coin_type,
                    receiving_range=recv_range,
                    change_range=change_range,
                    script_type=wallet.hd_wallet.script_type,
                )
            )
            recv_batch = result.receiving
            change_batch = result.change

            all_batch_addresses = [da.address for da in recv_batch] + [
                da.address for da in change_batch
            ]
            if not all_batch_addresses:
                break

            fetch_results = await self._fetch_addresses(
                all_batch_addresses, fetcher, integrations
            )
            accumulated_results.update(fetch_results)

            if recv_gap < UNUSED_GAP:
                recv_gap, new_recv_used = self._process_discovery_batch(
                    recv_batch, fetch_results, recv_gap
                )
                used_derived.extend(new_recv_used)
                recv_idx += DERIVATION_BATCH_SIZE

            if change_gap < UNUSED_GAP:
                change_gap, new_change_used = self._process_discovery_batch(
                    change_batch, fetch_results, change_gap
                )
                used_derived.extend(new_change_used)
                change_idx += DERIVATION_BATCH_SIZE

        return used_derived, accumulated_results

    @staticmethod
    def _process_discovery_batch(
        batch: list[DerivedAddress],
        fetch_results: dict[str, CryptoFetchResult | None],
        current_gap: int,
    ) -> tuple[int, list[DerivedAddress]]:
        used: list[DerivedAddress] = []
        gap = current_gap
        for da in batch:
            if gap >= UNUSED_GAP:
                break
            addr_result = fetch_results.get(da.address)
            if addr_result and addr_result.has_txs:
                used.append(da)
                gap = 0
            else:
                gap += 1
        return gap, used

    @staticmethod
    async def _fetch_addresses(
        addresses: list[str],
        fetcher: CryptoEntityFetcher,
        integrations: EnabledExternalIntegrations,
        include_wallet_tokens: bool = False,
    ) -> dict[str, CryptoFetchResult | None]:
        request = CryptoFetchRequest(
            addresses=list(dict.fromkeys(addresses)),
            integrations=integrations,
            txs=True,
            include_wallet_tokens=include_wallet_tokens,
        )
        return (await fetcher.fetch(request)).results

    @staticmethod
    def _group_results_by_wallet(
        data_by_address: dict[str, CryptoFetchResult | None],
        address_wallet_id: dict[str, UUID],
    ) -> dict[UUID, list[CryptoFetchResult]]:
        address_data_by_wallet_id: dict[UUID, list[CryptoFetchResult]] = {}
        for address, data in data_by_address.items():
            if data is None:
                continue
            wallet_id = address_wallet_id.get(address)
            if wallet_id:
                if wallet_id not in address_data_by_wallet_id:
                    address_data_by_wallet_id[wallet_id] = []
                address_data_by_wallet_id[wallet_id].append(data)
        return address_data_by_wallet_id

    @staticmethod
    def _build_candidate_wallets(
        entity_wallets: list[CryptoWallet],
        address_data_by_wallet_id: dict[UUID, list[CryptoFetchResult]],
    ) -> list[CryptoCurrencyWallet]:
        candidate_wallets = []
        for wallet in entity_wallets:
            addresses_data = address_data_by_wallet_id.get(wallet.id, [])
            merged_assets = FetchCryptoDataImpl._merge_address_assets(addresses_data)

            candidate_wallets.append(
                CryptoCurrencyWallet(
                    id=wallet.id,
                    name=wallet.name,
                    addresses=wallet.addresses,
                    assets=merged_assets,
                )
            )
        return candidate_wallets

    @staticmethod
    def _map_derived_to_hd_addresses(
        derived_addresses: list[DerivedAddress],
        data_by_address: dict[str, CryptoFetchResult | None],
    ) -> list[HDAddress]:
        return [
            HDAddress(
                address=da.address,
                index=da.index,
                change=da.change,
                path=da.path,
                pubkey=da.pubkey,
                balance=FetchCryptoDataImpl._get_native_balance(
                    data_by_address.get(da.address)
                ),
            )
            for da in derived_addresses
        ]

    @staticmethod
    def _get_native_balance(result: CryptoFetchResult | None) -> Dezimal:
        if not result:
            return Dezimal("0")
        total = Dezimal("0")
        for asset in result.assets:
            if asset.type == CryptoCurrencyType.NATIVE:
                total += asset.balance
        return total

    @staticmethod
    def _extract_address_balances(
        addresses: list[str],
        data_by_address: dict[str, CryptoFetchResult | None],
    ) -> dict[str, Dezimal]:
        balances = {}
        for addr in addresses:
            balances[addr] = FetchCryptoDataImpl._get_native_balance(
                data_by_address.get(addr)
            )
        return balances

    @staticmethod
    def _asset_merge_key(asset: CryptoFetchedPosition) -> tuple:
        if asset.type == CryptoCurrencyType.TOKEN and asset.contract_address:
            base = (asset.type, asset.contract_address.lower())
        else:
            base = (asset.type, asset.symbol)
        return base + (asset.position_type, asset.chain, asset.protocol)

    @staticmethod
    def _sum_optional(a: Optional[Dezimal], b: Optional[Dezimal]) -> Optional[Dezimal]:
        if a is None and b is None:
            return None
        if a is None:
            return b
        if b is None:
            return a
        return a + b

    @staticmethod
    def _merge_address_assets(
        addresses_data: list[CryptoFetchResult],
    ) -> list[CryptoCurrencyPosition]:
        merged: dict[tuple, CryptoCurrencyPosition] = {}

        for result in addresses_data:
            for asset in result.assets:
                key = FetchCryptoDataImpl._asset_merge_key(asset)
                existing = merged.get(key)
                if existing:
                    existing.amount += asset.balance
                    existing.market_value = FetchCryptoDataImpl._sum_optional(
                        existing.market_value, asset.market_value
                    )
                else:
                    merged[key] = CryptoCurrencyPosition(
                        id=asset.id,
                        symbol=asset.symbol,
                        amount=asset.balance,
                        type=asset.type,
                        name=asset.name,
                        contract_address=asset.contract_address,
                        chain=asset.chain,
                        protocol=asset.protocol,
                        position_type=asset.position_type,
                        market_value=asset.market_value,
                        currency=asset.currency,
                        icon_url=asset.icon_url,
                    )

        return list(merged.values())

    async def _process_wallet_data(
        self, wallet: CryptoCurrencyWallet, price_map: dict[str, Dezimal]
    ) -> CryptoCurrencyWallet:
        assets = []
        if wallet.assets:
            for asset in wallet.assets:
                asset_dict = asdict(asset)
                asset_info = None

                if asset.market_value is not None:
                    market_value = asset.market_value
                    fetcher_priced = True
                else:
                    market_value = self._get_market_value(price_map, asset)
                    fetcher_priced = False

                if market_value is not None:
                    asset_dict["market_value"] = market_value
                    asset_dict["currency"] = asset.currency or TARGET_FIAT
                    if not fetcher_priced:
                        asset_info = (
                            await self._crypto_asset_registry_port.get_by_symbol(
                                asset.symbol
                            )
                        )
                        if asset.amount > 0 and not asset_info:
                            candidate_assets = (
                                await self._crypto_asset_info_provider.get_by_symbol(
                                    asset.symbol
                                )
                            )
                            if candidate_assets:
                                asset_info = candidate_assets[0]
                                asset_info.id = uuid4()
                                await self._crypto_asset_registry_port.save(asset_info)

                        if asset_info:
                            asset_dict["name"] = asset_info.name

                asset_dict["crypto_asset"] = asset_info
                position = CryptoCurrencyPosition(**asset_dict)
                if position.name:
                    position.name = position.name[:150]
                if position.symbol:
                    position.symbol = position.symbol[:30]
                assets.append(position)

        wallet_dict = asdict(wallet)
        wallet_dict["assets"] = assets
        return CryptoCurrencyWallet(**wallet_dict)

    async def _get_price_map(
        self,
        contract_addresses: set[str],
        native_symbols: set[str],
    ) -> dict[str, Dezimal]:
        price_map: dict[str, Dezimal] = {}
        if native_symbols:
            symbol_prices = (
                await self._crypto_asset_info_provider.get_multiple_prices_by_symbol(
                    list(native_symbols), fiat_isos=[TARGET_FIAT]
                )
            )
            for symbol in native_symbols:
                upper = symbol.upper()
                fiat_prices = symbol_prices.get(upper)
                if fiat_prices and TARGET_FIAT in fiat_prices:
                    price_map[upper] = fiat_prices[TARGET_FIAT]

        if contract_addresses:
            address_prices = (
                await self._crypto_asset_info_provider.get_prices_by_addresses(
                    list(contract_addresses), fiat_isos=[TARGET_FIAT]
                )
            )
            for addr, fiat_prices in address_prices.items():
                fiat_price = fiat_prices.get(TARGET_FIAT)
                if fiat_price is not None:
                    price_map[addr.lower()] = fiat_price

        return price_map

    def _get_market_value(
        self, price_map: dict[str, Dezimal], crypto_currency: CryptoCurrencyPosition
    ) -> Optional[Dezimal]:
        price_key = crypto_rate_key(
            crypto_currency.type,
            crypto_currency.symbol,
            crypto_currency.contract_address,
        )
        price = price_map.get(price_key) if price_key else None
        if price is None:
            return None
        return round(crypto_currency.amount * price, 2)

    async def _update_last_fetch(self, entity_id: UUID, features: List[Feature]):
        now = datetime.now(tzlocal())
        records = []
        for feature in features:
            records.append(FetchRecord(entity_id=entity_id, feature=feature, date=now))
        await self._last_fetches_port.save(records)
