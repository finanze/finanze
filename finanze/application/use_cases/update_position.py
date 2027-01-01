import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional, Set
from uuid import uuid4

from dateutil.tz import tzlocal

from application.mixins.atomic_use_case import AtomicUCMixin
from application.ports.alternative_valuation_port import AlternativeValuationPort
from application.ports.crypto_asset_port import CryptoAssetRegistryPort
from application.ports.crypto_price_provider import CryptoAssetInfoProvider
from application.ports.entity_port import EntityPort
from application.ports.position_port import PositionPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_historic_common import ManualHistoricWriter
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from application.use_cases.manual_position_snapshot import (
    ManualPositionSnapshotWriter,
)
from domain.alternative_capital import AlternativeEdit, check_movement_day
from domain.alternative_valuation import apply_valuations
from domain.constants import SUPPORTED_CURRENCIES
from domain.crypto import CryptoAsset
from domain.entity import Entity, EntityOrigin, EntityType, Feature
from domain.exception.exceptions import (
    EntityNameAlreadyExists,
    EntityNotFound,
    MissingFieldsError,
    RelatedAccountNotFound,
    RelatedFundPortfolioNotFound,
)
from domain.external_integration import ExternalIntegrationId
from domain.fetch_record import DataSource
from domain.manual_entry_options import AmountChangeKind
from domain.manual_holding_entries import container_entries
from domain.global_position import (
    AccountType,
    AlternativeStructure,
    AlternativeValuation,
    AlternativeValueSource,
    CryptoCurrencyPosition,
    GlobalPosition,
    ManualTransactionChanges,
    PositionQueryRequest,
    ProductType,
    UpdatePositionRequest,
    UpdatePositionResult,
)
from domain.use_cases.update_position import UpdatePosition
from domain.virtual_data import VirtualDataSource


class UpdatePositionImpl(UpdatePosition, AtomicUCMixin):
    def __init__(
        self,
        entity_port: EntityPort,
        position_port: PositionPort,
        crypto_asset_registry_port: CryptoAssetRegistryPort,
        crypto_asset_info_provider: CryptoAssetInfoProvider,
        transaction_handler_port: TransactionHandlerPort,
        virtual_import_registry: VirtualImportRegistry,
        snapshot_writer: ManualPositionSnapshotWriter,
        historic_writer: ManualHistoricWriter,
        deposit_ledger: ManualDepositLedger,
        holding_ledger: Optional[ManualHoldingLedger] = None,
        valuation_port: Optional[AlternativeValuationPort] = None,
    ):
        AtomicUCMixin.__init__(self, transaction_handler_port)
        self._entity_port = entity_port
        self._position_port = position_port
        self._crypto_asset_registry_port = crypto_asset_registry_port
        self._crypto_asset_info_provider = crypto_asset_info_provider
        self._virtual_import_registry = virtual_import_registry
        self._snapshot_writer = snapshot_writer
        self._historic_writer = historic_writer
        self._deposit_ledger = deposit_ledger
        self._holding_ledger = holding_ledger
        self._valuation_port = valuation_port

        self._log = logging.getLogger(__name__)

    @staticmethod
    def _build_base_position(
        entity,
        prior_position,
        now: datetime,
        request: UpdatePositionRequest,
    ) -> GlobalPosition:
        if prior_position is None:
            base_position = GlobalPosition(
                id=uuid4(),
                entity=entity,
                date=now,
                products={},
                source=DataSource.MANUAL,
            )
        else:
            base_position = GlobalPosition(
                id=uuid4(),
                entity=prior_position.entity,
                date=now,
                products=dict(prior_position.products),
                source=DataSource.MANUAL,
            )
        for product_type, product_value in request.products.items():
            base_position.products[product_type] = product_value
        return base_position

    @staticmethod
    def _collect_real_account_ids(real_position: GlobalPosition | None) -> Set:
        ids: Set = set()
        if not (real_position and real_position.products):
            return ids
        accounts_container = real_position.products.get(ProductType.ACCOUNT)
        if accounts_container and hasattr(accounts_container, "entries"):
            for acc in accounts_container.entries:
                acc_id = getattr(acc, "id", None)
                if acc_id:
                    ids.add(acc_id)
        return ids

    @staticmethod
    def _collect_real_portfolio_ids(real_position: GlobalPosition | None) -> Set:
        ids: Set = set()
        if not (real_position and real_position.products):
            return ids
        portfolios_container = real_position.products.get(ProductType.FUND_PORTFOLIO)
        if portfolios_container and hasattr(portfolios_container, "entries"):
            for pf in portfolios_container.entries:
                pf_id = getattr(pf, "id", None)
                if pf_id:
                    ids.add(pf_id)
        return ids

    def _collect_real_relationship_ids(
        self, real_position: GlobalPosition | None
    ) -> tuple[Set, Set]:
        return (
            self._collect_real_account_ids(real_position),
            self._collect_real_portfolio_ids(real_position),
        )

    @staticmethod
    def _index_container_entries(container) -> dict:
        index: dict = {}
        if container and hasattr(container, "entries"):
            for entry in container.entries:
                entry_id = getattr(entry, "id", None)
                if entry_id:
                    index[entry_id] = entry
        return index

    async def _prepare_relationship_mappings(
        self,
        entity: Entity,
        base_position: GlobalPosition,
        request: UpdatePositionRequest,
    ) -> tuple[dict, dict]:
        ctx = await self._build_relationship_context(entity, base_position, request)

        new_account_id_map: dict = {}
        new_portfolio_id_map: dict = {}

        unresolved_card_accs = self._process_card_account_links(ctx, new_account_id_map)
        unresolved_pf_accs = self._process_portfolio_account_links(
            ctx, new_account_id_map
        )
        unresolved_fund_pfs = self._process_fund_portfolio_links(
            ctx, new_portfolio_id_map
        )

        for acc_id in unresolved_card_accs + unresolved_pf_accs:
            if not await self._position_port.account_exists(acc_id):
                raise RelatedAccountNotFound(acc_id)

        for pf_id in unresolved_fund_pfs:
            if not await self._position_port.fund_portfolio_exists(pf_id):
                raise RelatedFundPortfolioNotFound(pf_id)

        if new_account_id_map:
            self._apply_new_account_ids(ctx, base_position, new_account_id_map)
        if new_portfolio_id_map:
            self._apply_new_portfolio_ids(ctx, new_portfolio_id_map)
        return new_account_id_map, new_portfolio_id_map

    @dataclass
    class _RelCtx:
        accounts_container_req: Any | None
        portfolios_container_req: Any | None
        funds_container: Any | None
        cards_container: Any | None
        real_position: GlobalPosition | None
        real_account_ids: Set
        real_portfolio_ids: Set
        req_accounts_by_id: dict
        req_portfolios_by_id: dict
        validation_accounts: dict
        validation_portfolios: dict

    async def _build_relationship_context(
        self,
        entity: Entity,
        base_position: GlobalPosition,
        request: UpdatePositionRequest,
    ) -> "UpdatePositionImpl._RelCtx":
        accounts_container_req = request.products.get(ProductType.ACCOUNT)
        portfolios_container_req = request.products.get(ProductType.FUND_PORTFOLIO)
        funds_container = request.products.get(ProductType.FUND)
        cards_container = request.products.get(ProductType.CARD)

        real_position = (
            await self._position_port.get_last_grouped_by_entity(
                PositionQueryRequest(entities=[entity.id], real=True)
            )
        ).get(entity)

        real_account_ids, real_portfolio_ids = self._collect_real_relationship_ids(
            real_position
        )

        req_accounts_by_id = self._index_container_entries(accounts_container_req)
        req_portfolios_by_id = self._index_container_entries(portfolios_container_req)
        base_accounts_by_id = self._index_container_entries(
            base_position.products.get(ProductType.ACCOUNT)
        )
        base_portfolios_by_id = self._index_container_entries(
            base_position.products.get(ProductType.FUND_PORTFOLIO)
        )

        validation_accounts = {**base_accounts_by_id, **req_accounts_by_id}
        validation_portfolios = {**base_portfolios_by_id, **req_portfolios_by_id}

        return UpdatePositionImpl._RelCtx(
            accounts_container_req=accounts_container_req,
            portfolios_container_req=portfolios_container_req,
            funds_container=funds_container,
            cards_container=cards_container,
            real_position=real_position,
            real_account_ids=real_account_ids,
            real_portfolio_ids=real_portfolio_ids,
            req_accounts_by_id=req_accounts_by_id,
            req_portfolios_by_id=req_portfolios_by_id,
            validation_accounts=validation_accounts,
            validation_portfolios=validation_portfolios,
        )

    @staticmethod
    def _process_card_account_links(
        ctx: "UpdatePositionImpl._RelCtx", new_account_id_map: dict
    ) -> list:
        unresolved = []
        if not (ctx.cards_container and hasattr(ctx.cards_container, "entries")):
            return unresolved
        for card in ctx.cards_container.entries:
            rel_acc_id = getattr(card, "related_account", None)
            if not rel_acc_id:
                continue
            if rel_acc_id in ctx.real_account_ids:
                continue
            if rel_acc_id in ctx.validation_accounts:
                if (
                    rel_acc_id in ctx.req_accounts_by_id
                    and rel_acc_id not in new_account_id_map
                ):
                    new_account_id_map[rel_acc_id] = uuid4()
            else:
                unresolved.append(rel_acc_id)
        return unresolved

    @staticmethod
    def _process_portfolio_account_links(
        ctx: "UpdatePositionImpl._RelCtx", new_account_id_map: dict
    ) -> list:
        unresolved = []
        if not (
            ctx.portfolios_container_req
            and hasattr(ctx.portfolios_container_req, "entries")
        ):
            return unresolved
        for pf in ctx.portfolios_container_req.entries:
            acc_id = getattr(pf, "account_id", None)
            if not acc_id:
                continue
            acc_obj = ctx.validation_accounts.get(acc_id)
            if acc_id in ctx.real_account_ids and acc_obj is None and ctx.real_position:
                real_accounts_container = ctx.real_position.products.get(
                    ProductType.ACCOUNT
                )
                if real_accounts_container and hasattr(
                    real_accounts_container, "entries"
                ):
                    for a in real_accounts_container.entries:
                        if getattr(a, "id", None) == acc_id:
                            acc_obj = a
                            break
            if not acc_obj and acc_id in ctx.validation_accounts:
                acc_obj = ctx.validation_accounts[acc_id]
            if (
                acc_obj is None
                and acc_id not in ctx.validation_accounts
                and acc_id not in ctx.real_account_ids
            ):
                unresolved.append(acc_id)
                continue
            if acc_obj and acc_obj.type != AccountType.FUND_PORTFOLIO:
                raise ValueError(
                    f"Account {acc_id} linked to portfolio {pf.id} is not of type FUND_PORTFOLIO"
                )
            if acc_id in ctx.real_account_ids:
                continue
            if (
                acc_id in ctx.validation_accounts
                and acc_id in ctx.req_accounts_by_id
                and acc_id not in new_account_id_map
            ):
                new_account_id_map[acc_id] = uuid4()
        return unresolved

    @staticmethod
    def _process_fund_portfolio_links(
        ctx: "UpdatePositionImpl._RelCtx", new_portfolio_id_map: dict
    ) -> list:
        unresolved = []
        if not (
            ctx.funds_container
            and hasattr(ctx.funds_container, "entries")
            and ctx.portfolios_container_req
        ):
            return unresolved
        for fund in ctx.funds_container.entries:
            portfolio = getattr(fund, "portfolio", None)
            port_id = getattr(portfolio, "id", None) if portfolio else None
            if not port_id:
                continue
            if port_id in ctx.real_portfolio_ids:
                continue
            if (
                port_id in ctx.validation_portfolios
                and port_id in ctx.req_portfolios_by_id
                and port_id not in new_portfolio_id_map
            ):
                new_portfolio_id_map[port_id] = uuid4()
            elif port_id not in ctx.validation_portfolios:
                unresolved.append(port_id)
        return unresolved

    @staticmethod
    def _apply_new_account_ids(
        ctx: "UpdatePositionImpl._RelCtx",
        base_position: GlobalPosition,
        new_account_id_map: dict,
    ):
        for old_id, new_id in new_account_id_map.items():
            acc = ctx.req_accounts_by_id.get(old_id)
            if acc:
                acc.id = new_id
        cards_container = base_position.products.get(ProductType.CARD)
        if cards_container and hasattr(cards_container, "entries"):
            for card in cards_container.entries:
                if getattr(card, "related_account", None) in new_account_id_map:
                    card.related_account = new_account_id_map[card.related_account]
        portfolios_container = base_position.products.get(ProductType.FUND_PORTFOLIO)
        if portfolios_container and hasattr(portfolios_container, "entries"):
            for pf in portfolios_container.entries:
                if getattr(pf, "account_id", None) in new_account_id_map:
                    pf.account_id = new_account_id_map[pf.account_id]

    @staticmethod
    def _unlink_removed_accounts(
        prior_position: GlobalPosition | None,
        base_position: GlobalPosition,
        request: UpdatePositionRequest,
    ):
        req_accounts = request.products.get(ProductType.ACCOUNT)
        if prior_position is None or req_accounts is None:
            return
        removed = set(
            UpdatePositionImpl._index_container_entries(
                prior_position.products.get(ProductType.ACCOUNT)
            )
        ) - set(UpdatePositionImpl._index_container_entries(req_accounts))
        if not removed:
            return
        if ProductType.CARD not in request.products:
            cards_container = base_position.products.get(ProductType.CARD)
            if cards_container and hasattr(cards_container, "entries"):
                for card in cards_container.entries:
                    if getattr(card, "related_account", None) in removed:
                        card.related_account = None
        if ProductType.FUND_PORTFOLIO not in request.products:
            portfolios_container = base_position.products.get(
                ProductType.FUND_PORTFOLIO
            )
            if portfolios_container and hasattr(portfolios_container, "entries"):
                for pf in portfolios_container.entries:
                    if getattr(pf, "account_id", None) in removed:
                        pf.account_id = None
                        pf.account = None

    @staticmethod
    def _apply_new_portfolio_ids(
        ctx: "UpdatePositionImpl._RelCtx", new_portfolio_id_map: dict
    ):
        for old_id, new_id in new_portfolio_id_map.items():
            pf = ctx.req_portfolios_by_id.get(old_id)
            if pf:
                pf.id = new_id
        if ctx.funds_container and hasattr(ctx.funds_container, "entries"):
            for fund in ctx.funds_container.entries:
                portfolio = getattr(fund, "portfolio", None)
                if portfolio and getattr(portfolio, "id", None) in new_portfolio_id_map:
                    portfolio.id = new_portfolio_id_map[portfolio.id]

    async def _process_crypto_assets_in_position(self, position: GlobalPosition):
        crypto_container = position.products.get(ProductType.CRYPTO)
        if not (crypto_container and hasattr(crypto_container, "entries")):
            return
        for crypto_wallet in crypto_container.entries:
            if not hasattr(crypto_wallet, "assets"):
                continue
            for asset in crypto_wallet.assets:
                asset_details = await self._registered_crypto_asset(asset)
                if asset_details is None:
                    continue
                asset.crypto_asset = asset_details

    async def _registered_crypto_asset(
        self, asset: CryptoCurrencyPosition
    ) -> Optional[CryptoAsset]:
        """The recorded coin the entry refers to, recording it the first time.
        Its provider and the id there tell which one it is: several coins share
        the same symbol."""
        requested = asset.crypto_asset
        identifiers: list[tuple[ExternalIntegrationId, str]] = []
        for provider, external_id in (requested.external_ids or {}).items():
            if not external_id:
                continue
            try:
                identifiers.append(
                    (ExternalIntegrationId(provider.upper()), external_id)
                )
            except ValueError:
                self._log.warning(
                    f"Ignoring id of crypto asset {asset.symbol} from unknown provider '{provider}'."
                )
        if not identifiers:
            self._log.warning(
                f"Crypto asset {asset.symbol} comes without a known external id, looking it up by symbol."
            )
            return await self._crypto_asset_registry_port.get_by_symbol(asset.symbol)

        for provider, external_id in identifiers:
            registered = await self._crypto_asset_registry_port.get_by_external_id(
                provider, external_id, asset.symbol
            )
            if registered is not None:
                return registered

        provider, external_id = identifiers[0]
        registered = CryptoAsset(
            id=uuid4(),
            name=requested.name or asset.name or asset.symbol,
            symbol=requested.symbol or asset.symbol,
            icon_urls=requested.icon_urls,
            external_ids={
                provider.value: external_id for provider, external_id in identifiers
            },
        )
        try:
            details = await self._crypto_asset_info_provider.get_asset_details(
                provider_id=external_id,
                currencies=SUPPORTED_CURRENCIES,
                provider=provider,
            )
            registered.name = details.name
            registered.symbol = details.symbol
            registered.icon_urls = [details.icon_url] if details.icon_url else []
        except Exception as e:
            # the entry already says which coin it is, so it can be saved
            # without the provider
            self._log.warning(
                f"Could not fetch details of crypto asset {external_id} from {provider.value}: {e}"
            )
        await self._crypto_asset_registry_port.save(registered)
        return registered

    async def _value_alternatives(
        self,
        entity: Entity,
        prior_position: Optional[GlobalPosition],
        request: UpdatePositionRequest,
        now: datetime,
    ) -> set[str]:
        """Follows each investment through the edits and values the stakes: a
        value that came with the entry is what it is worth today, and without
        one it keeps what is already known. Returns the keys of the ones that
        came with a new value."""
        entries = container_entries(request.products.get(ProductType.ALTERNATIVE))
        valued = set()
        if not entries:
            return valued
        prior = prior_position.products if prior_position else {}
        known_keys = {
            entry.key for entry in container_entries(prior.get(ProductType.ALTERNATIVE))
        }
        stored = await self._valuation_port.get_by_entity(entity.id)
        for entry in entries:
            if entry.key in known_keys and entry.key:
                known_keys.discard(entry.key)
            else:
                entry.key = str(uuid4())
            told = (
                entry.market_value
                if entry.value_source == AlternativeValueSource.VALUATION
                else None
            )
            valuations = stored.get(entry.key, [])
            apply_valuations(entry, valuations)
            if (
                told is None
                or told == entry.market_value
                or entry.structure != AlternativeStructure.EQUITY
            ):
                continue
            valuation = AlternativeValuation(
                id=uuid4(),
                entity_id=entity.id,
                asset_key=entry.key,
                date=now.date(),
                value=told,
                pending_amount=entry.pending_amount,
            )
            await self._valuation_port.save(valuation)
            apply_valuations(
                entry,
                [known for known in valuations if known.date != valuation.date]
                + [valuation],
            )
            valued.add(entry.key)
        return valued

    async def _alternative_edits(
        self,
        entity: Entity,
        prior_position: Optional[GlobalPosition],
        request: UpdatePositionRequest,
        valued: set[str],
        now: datetime,
    ) -> dict[str, AlternativeEdit]:
        """The alternatives that were already saved, by their key."""
        prior = prior_position.products if prior_position else {}
        known = {
            entry.key: entry
            for entry in container_entries(prior.get(ProductType.ALTERNATIVE))
        }
        edits = {}
        entries = container_entries(request.products.get(ProductType.ALTERNATIVE))
        for index, entry in enumerate(entries):
            before = known.get(entry.key)
            if before is None:
                continue
            edit = edits[entry.key] = AlternativeEdit(
                before, valued_on=now.date() if entry.key in valued else None
            )
            # only a larger amount can be more capital
            if entry.currency != before.currency or entry.amount <= before.amount:
                continue
            options = request.options_for(ProductType.ALTERNATIVE, index)
            change = options.amount_change if options else None
            if change is None:
                if await self._is_written_today(entity, entry.key, now):
                    continue
            elif change.kind == AmountChangeKind.CORRECTION:
                continue
            day = (change.date if change else None) or now.date()
            check_movement_day(entry, day, now.date())
            edit.contributed_on = day
        return edits

    async def _is_written_today(
        self, entity: Entity, asset_key: str, now: datetime
    ) -> bool:
        """No other day tells what it cost, so a new amount was a mistake."""
        snapshots = await self._valuation_port.get_snapshots(entity.id, None, asset_key)
        return all(snapshot.date >= now.date() for snapshot in snapshots)

    async def execute(self, request: UpdatePositionRequest) -> UpdatePositionResult:
        if request.entity_id:
            entity = await self._entity_port.get_by_id(request.entity_id)
            if entity is None:
                raise EntityNotFound(request.entity_id)

        elif request.new_entity_name:
            name = request.new_entity_name.strip()
            if not name:
                raise MissingFieldsError(["new_entity_name"])
            existing = await self._entity_port.get_by_name(name)
            if existing:
                raise EntityNameAlreadyExists(name)

            natural_id = None
            entity_icon_url = None
            entity_type = EntityType.FINANCIAL_INSTITUTION
            is_crypto = ProductType.CRYPTO in request.products
            if is_crypto and request.net_crypto_entity_details:
                entity_type = EntityType.CRYPTO_WALLET
                entity_icon_url = request.new_entity_icon_url
                integration_prefix = (
                    request.net_crypto_entity_details.provider.value.lower()
                )
                natural_id = f"{integration_prefix}:{request.net_crypto_entity_details.provider_asset_id.lower()}"

            entity = Entity(
                id=uuid4(),
                name=name,
                natural_id=natural_id,
                type=entity_type,
                origin=EntityOrigin.MANUAL,
                icon_url=entity_icon_url,
            )
            await self._entity_port.insert(entity)
        else:
            raise MissingFieldsError(["entity_id", "new_entity_name"])

        req_entity_id = entity.id
        now = datetime.now(tzlocal())
        last_manual_imports = (
            await self._virtual_import_registry.get_last_import_records(
                source=VirtualDataSource.MANUAL
            )
        )

        prior_position_entry = None
        for entry in last_manual_imports:
            if entry.feature == Feature.POSITION and entry.entity_id == req_entity_id:
                prior_position_entry = entry
                break

        prior_position = None
        if prior_position_entry:
            prior_position = await self._position_port.get_by_id(
                prior_position_entry.global_position_id
            )

        base_position = self._build_base_position(entity, prior_position, now, request)
        self._unlink_removed_accounts(prior_position, base_position, request)
        await self._prepare_relationship_mappings(entity, base_position, request)
        await self._process_crypto_assets_in_position(base_position)
        valued = await self._value_alternatives(entity, prior_position, request, now)
        alternative_edits = await self._alternative_edits(
            entity, prior_position, request, valued, now
        )

        deposit_edits, removed_deposits = (
            ManualDepositLedger.pair_edits(prior_position, base_position)
            if ProductType.DEPOSIT in request.products
            else ([], [])
        )
        creates_transactions = self._transaction_choice(request)
        holding_changes = (
            await self._holding_ledger.prepare(
                entity, prior_position, request, creates_transactions
            )
            if self._holding_ledger is not None
            else None
        )
        await self._snapshot_writer.write(entity, base_position)
        changes = ManualTransactionChanges.empty()
        created = await self._historic_writer.sync_position(
            entity,
            base_position,
            create_investment_txs=creates_transactions,
            edits=alternative_edits,
        )
        changes.created.extend(tx.id for tx in created)
        changes.extend(
            await self._deposit_ledger.sync(
                entity,
                deposit_edits,
                removed_deposits,
                create_investment_txs=creates_transactions,
                discard_transactions_of=set(request.discard_transactions_of),
                added_by_mistake=set(request.entries_added_by_mistake),
            )
        )
        if holding_changes is not None:
            changes.extend(await self._holding_ledger.apply(entity, holding_changes))
        return UpdatePositionResult(entity_id=entity.id, transactions=changes)

    @staticmethod
    def _transaction_choice(request: UpdatePositionRequest) -> Callable[[Any], bool]:
        """Whether each saved entry records the transactions it implies: the
        request wide flag, narrowed by the choice sent with each entry."""
        declined: set[int] = set()
        for product_type, container in request.products.items():
            for index, entry in enumerate(container_entries(container)):
                options = request.options_for(product_type, index)
                if options is not None and not options.create_transactions:
                    declined.add(id(entry))

        def creates_transactions(entry) -> bool:
            return request.create_investment_txs and id(entry) not in declined

        return creates_transactions
