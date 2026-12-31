import asyncio
import logging
import os
from asyncio import Lock
from dataclasses import asdict, replace
from datetime import datetime
from typing import List, Optional
from uuid import UUID, uuid4

from application.ports.auto_contributions_port import AutoContributionsPort
from application.ports.config_port import ConfigPort
from application.ports.credentials_port import CredentialsPort
from application.ports.crypto_asset_port import CryptoAssetRegistryPort
from application.ports.crypto_price_provider import CryptoAssetInfoProvider
from application.ports.entity_account_port import EntityAccountPort
from application.ports.error_reporter_port import ErrorReporterPort
from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from application.ports.feature_flag_port import FeatureFlagPort
from application.ports.fetch_pointers_port import FetchPointersPort
from application.ports.historic_port import HistoricPort
from application.ports.last_fetches_port import LastFetchesPort
from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.position_port import PositionPort
from application.ports.public_keychain_loader import PublicKeychainLoader
from application.ports.real_estate_port import RealEstatePort
from application.ports.sessions_port import SessionsPort
from application.ports.stock_identity_port import StockIdentityPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.transaction_label_port import TransactionLabelPort
from application.ports.transaction_labeler import TransactionLabeler
from application.ports.transaction_port import TransactionPort
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from dateutil.tz import tzlocal
from domain import native_entities
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityType, Feature
from domain.native_entity import CredentialType, InternalFeature
from domain.entity_login import EntityLoginParams, LoginResultCode, TwoFactor
from domain.exception.exceptions import (
    EntityAccessBlocked,
    EntityNotFound,
    ExecutionConflict,
)
from domain.fetch_record import DataSource, FetchRecord
from domain.fetch_exclusions import FetchExclusions
from domain.fetch_pointer import FetchPointerContext
from domain.fetch_result import (
    FETCH_BAD_LOGIN_CODES,
    FetchedData,
    FetchOptions,
    FetchRequest,
    FetchResult,
    FetchResultCode,
    FetchStage,
)
from domain.global_position import (
    AlternativeDetail,
    AlternativeState,
    FactoringDetail,
    GlobalPosition,
    HistoricalPosition,
    PartialPosition,
    ProductType,
    RealEstateCFDetail,
    UnreadProduct,
)
from domain.investment_returns import compute_return_values as _compute_return_values
from domain.loan_calculator import LoanCalculationParams
from domain.historic import (
    AlternativeEntry,
    BaseHistoricEntry,
    FactoringEntry,
    Historic,
    HistoricState,
    RealEstateCFEntry,
)
from domain.stock_identity import stock_corrections
from domain.transactions import AccountTxSelection, TxType
from domain.labeling import LabelingTrigger
from domain.settlement import settlement_window
from domain.settings import SettingsSection
from domain.use_cases.fetch_financial_data import FetchFinancialData

DEFAULT_FEATURES = [Feature.POSITION]
FETCH_POINTER_SUPPORTED_ENTITIES = [
    native_entities.MY_INVESTOR,
    native_entities.UNICAJA,
    native_entities.CAJAMAR,
    native_entities.TRADE_REPUBLIC,
    native_entities.B100,
    native_entities.ING,
    native_entities.KRAKEN,
]
POSITION_UPDATE_COOLDOWN_SECONDS = int(
    os.environ.get("POSITION_UPDATE_COOLDOWN_SECONDS", 60)
)


def compute_return_values(related_inv_txs):
    return _compute_return_values(related_inv_txs)


def _historic_inv_by_name(historical_position):
    investments_by_name = {}
    for product_type, position in historical_position.positions.items():
        position = asdict(position)
        if not position or "entries" not in position:
            continue
        investments = position["entries"]
        for inv in investments:
            inv_name = inv["name"]
            if inv_name in investments_by_name:
                investments_by_name[inv_name]["amount"] += inv["amount"]
                investments_by_name[inv_name]["last_invest_date"] = max(
                    investments_by_name[inv_name]["last_invest_date"],
                    inv["last_invest_date"],
                )
            else:
                investments_by_name[inv_name] = inv

    return investments_by_name


def _is_blocked(error: Optional[Exception]) -> bool:
    return isinstance(error, EntityAccessBlocked)


def handle_cooldown(last_fetches, update_cooldown) -> Optional[FetchResult]:
    last_fetch = None
    if last_fetches:
        last_fetch = last_fetches[0].date

    if not last_fetch:
        return None

    elapsed = (datetime.now(tzlocal()) - last_fetch).total_seconds()
    if elapsed < update_cooldown:
        details = {
            "lastUpdate": last_fetch.astimezone(tzlocal()).isoformat(),
            "wait": int(update_cooldown - elapsed),
        }
        return FetchResult(FetchResultCode.COOLDOWN, details=details)

    return None


def split_features_by_cooldown(
    last_fetches,
    features: List[Feature],
    update_cooldown: int,
) -> tuple[List[Feature], Optional[FetchResult]]:
    now = datetime.now(tzlocal())
    last_by_feature: dict[Feature, datetime] = {}
    for record in last_fetches or []:
        existing = last_by_feature.get(record.feature)
        if existing is None or record.date > existing:
            last_by_feature[record.feature] = record.date

    pending: List[Feature] = []
    cooled_waits: List[int] = []
    cooled_last = None
    for feature in features:
        last_fetch = last_by_feature.get(feature)
        elapsed = (now - last_fetch).total_seconds() if last_fetch else None
        if elapsed is not None and elapsed < update_cooldown:
            cooled_waits.append(int(update_cooldown - elapsed))
            if cooled_last is None or last_fetch > cooled_last:
                cooled_last = last_fetch
        else:
            pending.append(feature)

    if features and not pending:
        details = {
            "lastUpdate": cooled_last.astimezone(tzlocal()).isoformat(),
            "wait": min(cooled_waits),
        }
        return [], FetchResult(FetchResultCode.COOLDOWN, details=details)

    return pending, None


class FetchFinancialDataImpl(FetchFinancialData):
    def __init__(
        self,
        position_port: PositionPort,
        auto_contr_port: AutoContributionsPort,
        transaction_port: TransactionPort,
        historic_port: HistoricPort,
        entity_fetchers: dict[Entity, FinancialEntityFetcher],
        config_port: ConfigPort,
        credentials_port: CredentialsPort,
        sessions_port: SessionsPort,
        last_fetches_port: LastFetchesPort,
        crypto_asset_registry_port: CryptoAssetRegistryPort,
        crypto_asset_info_provider: CryptoAssetInfoProvider,
        transaction_handler_port: TransactionHandlerPort,
        keychain_loader: PublicKeychainLoader,
        entity_account_port: EntityAccountPort,
        loan_calculator: LoanCalculatorPort,
        real_estate_port: RealEstatePort,
        feature_flag_port: FeatureFlagPort,
        fetch_pointers_port: FetchPointersPort,
        transaction_label_port: TransactionLabelPort,
        transaction_labeler: TransactionLabeler,
        stock_identity_port: StockIdentityPort,
        error_reporter: Optional[ErrorReporterPort] = None,
        valuation_ledger: Optional[AlternativeValuationLedger] = None,
    ):
        self._position_port = position_port
        self._auto_contr_repository = auto_contr_port
        self._transaction_port = transaction_port
        self._historic_port = historic_port
        self._entity_fetchers = entity_fetchers
        self._config_port = config_port
        self._credentials_port = credentials_port
        self._sessions_port = sessions_port
        self._last_fetches_port = last_fetches_port
        self._crypto_asset_info_provider = crypto_asset_info_provider
        self._crypto_asset_registry_port = crypto_asset_registry_port
        self._transaction_handler_port = transaction_handler_port
        self._keychain_loader = keychain_loader
        self._entity_account_port = entity_account_port
        self._loan_calculator = loan_calculator
        self._real_estate_port = real_estate_port
        self._feature_flag_port = feature_flag_port
        self._error_reporter = error_reporter
        self._fetch_pointers_port = fetch_pointers_port
        self._transaction_label_port = transaction_label_port
        self._transaction_labeler = transaction_labeler
        self._stock_identity_port = stock_identity_port
        self._valuation_ledger = valuation_ledger

        self._locks: dict[UUID, Lock] = {}

        self._log = logging.getLogger(__name__)

    def _report(
        self,
        exc: BaseException,
        entity: Entity,
        tags: Optional[dict[str, str]] = None,
    ):
        if not self._error_reporter:
            return

        self._error_reporter.capture_exception(
            exc,
            tags={
                "use_case": "fetch_financial_data",
                "entity": entity.name,
                **(tags or {}),
            },
        )

    def _get_lock(self, entity_account_id: UUID) -> Lock:
        if entity_account_id not in self._locks:
            self._locks[entity_account_id] = asyncio.Lock()
        return self._locks[entity_account_id]

    async def execute(self, fetch_request: FetchRequest) -> FetchResult:
        entity_account_id = fetch_request.entity_account_id

        account = await self._entity_account_port.get_by_id(entity_account_id)
        if not account:
            return FetchResult(FetchResultCode.NOT_CONNECTED)

        entity = native_entities.get_native_by_id(
            account.entity_id,
            EntityType.FINANCIAL_INSTITUTION,
            EntityType.CRYPTO_EXCHANGE,
            EntityType.MARKET_FORECAST_PLATFORM,
        )
        if not entity:
            raise EntityNotFound(account.entity_id)

        features = fetch_request.features

        if features and not all(f in entity.features for f in features):
            return FetchResult(FetchResultCode.FEATURE_NOT_SUPPORTED)

        lock = self._get_lock(entity_account_id)

        if lock.locked():
            raise ExecutionConflict()

        async with lock:
            fetch_options = fetch_request.fetch_options or FetchOptions()
            if fetch_options.stage == FetchStage.TWO_FACTOR_OLD_TXS:
                return await self._fetch_two_factor_old_txs(
                    entity,
                    fetch_request.two_factor,
                    fetch_options,
                    entity_account_id,
                )

            if not features:
                features = DEFAULT_FEATURES

            last_fetch = await self._last_fetches_port.get_by_entity_account_id(
                entity_account_id
            )
            features, cooldown_result = split_features_by_cooldown(
                last_fetch, features, POSITION_UPDATE_COOLDOWN_SECONDS
            )
            if cooldown_result:
                return cooldown_result

            credentials = await self._credentials_port.get(entity_account_id)
            # Incorporate any extra credentials from the request (e.g., for manual login)
            extra_credentials = fetch_request.credentials or {}
            for cred_name, cred_value in extra_credentials.items():
                credentials[cred_name] = cred_value

            if credentials is None:
                return FetchResult(FetchResultCode.NO_CREDENTIALS_AVAILABLE)

            for cred_name, cred_type in entity.credentials_template.items():
                if (
                    cred_type != CredentialType.INTERNAL
                    and cred_type != CredentialType.INTERNAL_TEMP
                    and cred_name not in credentials
                ):
                    return FetchResult(FetchResultCode.INVALID_CREDENTIALS)

            specific_fetcher = self._entity_fetchers[entity]

            keychain = await self._keychain_loader.load()

            stored_session = await self._sessions_port.get(entity_account_id)
            login_request = EntityLoginParams(
                credentials=credentials,
                two_factor=fetch_request.two_factor,
                options=fetch_request.login_options,
                session=stored_session,
                keychain=keychain,
                feature_flags=self._feature_flag_port.get_all(),
            )
            login_result = await specific_fetcher.login(login_request)
            login_result_code = login_result.code
            login_message = login_result.message
            details = login_result.details or {}

            if login_result_code == LoginResultCode.CODE_REQUESTED:
                details = {"message": login_message}
                if login_result.process_id:
                    details["processId"] = login_result.process_id
                if login_result.challenge_type:
                    details["challengeType"] = login_result.challenge_type
                login_details = login_result.details or {}
                if "challenge_domain" in login_details:
                    details["challengeDomain"] = login_details["challenge_domain"]
                if "pinLength" in login_details:
                    details["pinLength"] = login_details["pinLength"]
                return FetchResult(
                    FetchResultCode.CODE_REQUESTED,
                    details=details,
                    confirmation_type=login_result.confirmation_type,
                )

            elif login_result_code == LoginResultCode.MANUAL_LOGIN:
                return FetchResult(
                    FETCH_BAD_LOGIN_CODES[login_result_code],
                    details={"credentials": login_result.details},
                )

            elif login_result_code == LoginResultCode.LOGIN_REQUIRED:
                await self._sessions_port.delete(entity_account_id)
                await self._credentials_port.update_expiration(
                    entity_account_id, datetime.now(tzlocal())
                )
                return FetchResult(
                    FETCH_BAD_LOGIN_CODES[login_result_code],
                    details={"message": login_message},
                )

            elif login_result_code not in [
                LoginResultCode.CREATED,
                LoginResultCode.RESUMED,
            ]:
                return FetchResult(
                    FETCH_BAD_LOGIN_CODES[login_result_code],
                    details={"message": login_message, **details},
                )

            elif login_result_code == LoginResultCode.CREATED:
                await self._credentials_port.update_last_usage(entity_account_id)
                await self._credentials_port.update_expiration(entity_account_id, None)

                session = login_result.session
                if session:
                    await self._sessions_port.delete(entity_account_id)
                    await self._sessions_port.save(
                        entity_account_id, entity.id, session
                    )

            if fetch_options.two_factor_old_txs and (
                Feature.TRANSACTIONS not in features
                or not self._supports_two_factor_old_txs(entity)
            ):
                fetch_options.two_factor_old_txs = False

            if (
                Feature.TRANSACTIONS in features
                and entity in FETCH_POINTER_SUPPORTED_ENTITIES
            ):
                pointers = []
                if not fetch_options.deep:
                    pointers = await self._fetch_pointers_port.get_by_entity_account_id(
                        entity_account_id
                    )
                fetch_options.pointer_context = FetchPointerContext(
                    entity_id=entity.id,
                    entity_account_id=entity_account_id,
                    pointers={pointer.key: pointer for pointer in pointers},
                )

            return await self.get_data(
                entity,
                features,
                specific_fetcher,
                fetch_options,
                entity_account_id=entity_account_id,
            )

    async def get_data(
        self,
        entity: Entity,
        features: List[Feature],
        specific_fetcher: FinancialEntityFetcher,
        options: FetchOptions,
        entity_account_id: UUID,
    ) -> FetchResult:
        completed: List[Feature] = []
        failed: List[Feature] = []
        failures: List[tuple[Feature, Exception]] = []
        last_error: Optional[Exception] = None

        position = None
        auto_contributions = None
        transactions = None
        historic = None
        transactions_ok = False
        unread: List[tuple[Feature, UnreadProduct]] = []

        try:
            exclusions = await self._load_exclusions()
            if Feature.POSITION in features:
                try:
                    position = await self._fetch_and_store_position(
                        entity, specific_fetcher, entity_account_id, exclusions
                    )
                    completed.append(Feature.POSITION)
                    if isinstance(position, PartialPosition):
                        unread += [(Feature.POSITION, p) for p in position.unread]
                except Exception as e:
                    self._log.exception(e)
                    failed.append(Feature.POSITION)
                    failures.append((Feature.POSITION, e))
                    last_error = e

            if Feature.AUTO_CONTRIBUTIONS in features and not _is_blocked(last_error):
                try:
                    auto_contributions = await self._fetch_and_store_auto_contributions(
                        entity, specific_fetcher, entity_account_id
                    )
                    completed.append(Feature.AUTO_CONTRIBUTIONS)
                except Exception as e:
                    self._log.exception(e)
                    failed.append(Feature.AUTO_CONTRIBUTIONS)
                    failures.append((Feature.AUTO_CONTRIBUTIONS, e))
                    last_error = e

            if Feature.TRANSACTIONS in features and not _is_blocked(last_error):
                try:
                    transactions = await self._fetch_and_store_transactions(
                        entity, specific_fetcher, options, entity_account_id, exclusions
                    )
                    completed.append(Feature.TRANSACTIONS)
                    transactions_ok = True
                    if transactions:
                        unread += [
                            (Feature.TRANSACTIONS, p) for p in transactions.unread
                        ]
                except Exception as e:
                    self._log.exception(e)
                    failed.append(Feature.TRANSACTIONS)
                    failures.append((Feature.TRANSACTIONS, e))
                    last_error = e

            if Feature.HISTORIC in features and transactions_ok and transactions:
                try:
                    historic, unread_historic = await self._fetch_and_store_historic(
                        entity, specific_fetcher, entity_account_id
                    )
                    completed.append(Feature.HISTORIC)
                    unread += [(Feature.HISTORIC, p) for p in unread_historic]
                except Exception as e:
                    self._log.exception(e)
                    failed.append(Feature.HISTORIC)
                    failures.append((Feature.HISTORIC, e))
                    last_error = e

            if position or transactions:
                await self._correct_stock_identities(entity)

            blocked = _is_blocked(last_error)
            if blocked:
                failed = [feature for feature in features if feature not in completed]
                if not completed:
                    return FetchResult(
                        FetchResultCode.BLOCKED, details={"message": str(last_error)}
                    )

            if failed and not completed:
                # Surfaced as an unexpected error response, which is reported there.
                if last_error is None:
                    raise RuntimeError("All requested features failed")
                raise last_error

            data = FetchedData(
                position=position,
                auto_contributions=auto_contributions,
                transactions=transactions,
                historic=historic,
            )
            details = {
                "completedFeatures": [feature.value for feature in completed],
            }
            if failed:
                for feature, error in failures:
                    if not _is_blocked(error):
                        self._report(error, entity, tags={"feature": feature.value})
                details["failedFeatures"] = [feature.value for feature in failed]
            if unread:
                for feature, product in unread:
                    self._report(
                        product.error,
                        entity,
                        tags={
                            "feature": feature.value,
                            "product": product.product_type.value,
                        },
                    )
                details["failedProducts"] = list(
                    dict.fromkeys(product.product_type.value for _, product in unread)
                )
            if blocked:
                details["blocked"] = True

            if transactions_ok and options.two_factor_old_txs and not blocked:
                old_txs_result = await self._request_old_txs_code(
                    entity, specific_fetcher, data, details
                )
                if old_txs_result:
                    return old_txs_result

            if failed or unread:
                return FetchResult(
                    FetchResultCode.PARTIALLY_COMPLETED, data=data, details=details
                )
            return FetchResult(FetchResultCode.COMPLETED, data=data, details=details)
        finally:
            await self._close_fetcher(specific_fetcher)

    @staticmethod
    def _supports_two_factor_old_txs(entity: Entity) -> bool:
        return Feature.TRANSACTIONS in entity.features and (
            InternalFeature.TWO_FACTOR_OLD_TXS in entity.internal_features
        )

    async def _request_old_txs_code(
        self,
        entity: Entity,
        specific_fetcher: FinancialEntityFetcher,
        data: FetchedData,
        details: dict,
    ) -> Optional[FetchResult]:
        try:
            result = await specific_fetcher.request_old_txs_code()
        except EntityAccessBlocked as e:
            self._log.warning(f"Older movements request blocked: {e}")
            return None
        except Exception as e:
            self._log.exception(e)
            self._report(e, entity, tags={"stage": FetchStage.TWO_FACTOR_OLD_TXS.value})
            return None

        if not result:
            return None
        if result.code != LoginResultCode.CODE_REQUESTED:
            if result.details:
                details.update(result.details)
            return None

        old_txs_details = {
            **details,
            **(result.details or {}),
            "stage": FetchStage.TWO_FACTOR_OLD_TXS.value,
            "message": result.message,
        }
        if result.process_id:
            old_txs_details["processId"] = result.process_id
        return FetchResult(
            FetchResultCode.CODE_REQUESTED,
            data=data,
            details=old_txs_details,
            confirmation_type=result.confirmation_type,
        )

    async def _fetch_two_factor_old_txs(
        self,
        entity: Entity,
        two_factor: Optional[TwoFactor],
        options: FetchOptions,
        entity_account_id: UUID,
    ) -> FetchResult:
        if not self._supports_two_factor_old_txs(entity):
            return FetchResult(FetchResultCode.FEATURE_NOT_SUPPORTED)

        if not two_factor or not (two_factor.code or two_factor.process_id):
            return FetchResult(FetchResultCode.INVALID_CODE)

        specific_fetcher = self._entity_fetchers[entity]
        try:
            confirm_result = await specific_fetcher.confirm_old_txs_code(two_factor)
            if confirm_result.code != LoginResultCode.CREATED:
                return FetchResult(
                    FETCH_BAD_LOGIN_CODES.get(
                        confirm_result.code, FetchResultCode.UNEXPECTED_LOGIN_ERROR
                    ),
                    details={
                        "message": confirm_result.message,
                        "stage": FetchStage.TWO_FACTOR_OLD_TXS.value,
                    },
                )

            options.deep = False
            options.pointer_context = None
            exclusions = await self._load_exclusions()
            transactions = await self._fetch_and_store_transactions(
                entity, specific_fetcher, options, entity_account_id, exclusions
            )

            await self._correct_stock_identities(entity)

            data = FetchedData(transactions=transactions)
            details = {"completedFeatures": [Feature.TRANSACTIONS.value]}
            old_txs_result = await self._request_old_txs_code(
                entity, specific_fetcher, data, details
            )
            if old_txs_result:
                return old_txs_result
            return FetchResult(FetchResultCode.COMPLETED, data=data, details=details)
        except EntityAccessBlocked as e:
            return FetchResult(
                FetchResultCode.BLOCKED,
                details={
                    "message": str(e),
                    "stage": FetchStage.TWO_FACTOR_OLD_TXS.value,
                },
            )
        finally:
            await self._close_fetcher(specific_fetcher)

    async def _close_fetcher(self, specific_fetcher: FinancialEntityFetcher):
        try:
            await specific_fetcher.close()
        except Exception:
            self._log.debug("Error closing financial entity fetcher", exc_info=True)

    async def _load_exclusions(self) -> FetchExclusions:
        settings = await self._config_port.load_sections({SettingsSection.ASSETS})
        if settings.assets is None:
            raise ValueError("Missing asset settings")
        return FetchExclusions(settings.assets.accounts.exclusions)

    async def _fetch_and_store_position(
        self,
        entity: Entity,
        specific_fetcher: FinancialEntityFetcher,
        entity_account_id: UUID,
        exclusions: FetchExclusions | None = None,
    ) -> Optional[GlobalPosition]:
        position = await specific_fetcher.global_position()
        if not position:
            async with self._transaction_handler_port.start():
                await self._update_last_fetch(
                    entity.id, [Feature.POSITION], entity_account_id
                )
            return None

        if exclusions is not None:
            exclusions.apply_to_position(position)
        position.entity_account_id = entity_account_id
        await self._enrich_crypto_assets(position)
        await self._enrich_loans(position)

        old_position_id = None
        if position.entity_account_id:
            old_position_id = await self._position_port.get_latest_real_position_id(
                position.entity_account_id
            )
        if old_position_id and isinstance(position, PartialPosition):
            await self._keep_unread_holdings(position, old_position_id)

        if self._valuation_ledger is not None:
            await self._valuation_ledger.apply(
                entity.id,
                entity_account_id,
                position.products.get(ProductType.ALTERNATIVE),
            )

        async with self._transaction_handler_port.start():
            await self._position_port.save(position)
            await self._migrate_stale_references(old_position_id, position)
            await self._sync_linked_loan_flows(position)
            await self._update_last_fetch(
                entity.id, [Feature.POSITION], entity_account_id
            )
        return position

    async def _keep_unread_holdings(
        self, position: PartialPosition, old_position_id: UUID
    ):
        if not position.unread:
            return
        old_position = await self._position_port.get_by_id(old_position_id)
        if not old_position:
            return
        for unread in position.unread:
            held = old_position.products.get(unread.product_type)
            kept = [
                replace(entry, id=uuid4())
                for entry in (held.entries if held else [])
                if entry.name not in unread.read
            ]
            if not kept:
                continue
            products = position.products.get(unread.product_type)
            if products:
                products.entries = [*products.entries, *kept]
            else:
                position.products[unread.product_type] = type(held)(kept)

    async def _correct_stock_identities(self, entity: Entity):
        """Not every fetch gets the ISIN of a stock or whether it is an ETF, and
        what is saved without them would count as another one."""
        try:
            corrections = stock_corrections(
                await self._stock_identity_port.get_by_entity(entity.id)
            )
            if corrections:
                self._log.info(
                    "Correcting the identity of %d stocks of %s",
                    len(corrections),
                    entity.name,
                )
                await self._stock_identity_port.correct(entity.id, corrections)
        except Exception as e:
            self._log.exception(e)
            self._report(e, entity, tags={"stage": "stock_identities"})

    async def _fetch_and_store_auto_contributions(
        self,
        entity: Entity,
        specific_fetcher: FinancialEntityFetcher,
        entity_account_id: UUID,
    ):
        auto_contributions = await specific_fetcher.auto_contributions()
        if auto_contributions:
            for contrib in auto_contributions.periodic:
                contrib.entity_account_id = entity_account_id

        async with self._transaction_handler_port.start():
            if auto_contributions:
                await self._auto_contr_repository.save(
                    entity.id, auto_contributions, DataSource.REAL
                )
            await self._update_last_fetch(
                entity.id, [Feature.AUTO_CONTRIBUTIONS], entity_account_id
            )
        return auto_contributions

    async def _fetch_and_store_transactions(
        self,
        entity: Entity,
        specific_fetcher: FinancialEntityFetcher,
        options: FetchOptions,
        entity_account_id: UUID,
        exclusions: FetchExclusions | None = None,
    ):
        registered_txs = {}
        if not options.deep:
            registered_txs = await self._transaction_port.get_refs_by_entity_account(
                entity_account_id
            )
            if specific_fetcher.uses_stored_investment_txs:
                stored = await self._transaction_port.get_by_entity(entity.id)
                options = replace(
                    options,
                    stored_investment_txs=[
                        tx
                        for tx in stored.investment or []
                        if tx.entity_account_id == entity_account_id
                    ],
                )

        transactions = await specific_fetcher.transactions(registered_txs, options)

        if transactions:
            if exclusions is not None:
                exclusions.apply_to_transactions(transactions)
            for tx in transactions.investment or []:
                tx.entity_account_id = entity_account_id
            for tx in transactions.account or []:
                tx.entity_account_id = entity_account_id

        account_txs = (transactions.account or []) if transactions else []
        investment_txs = (transactions.investment or []) if transactions else []
        previous = {}

        async with self._transaction_handler_port.start():
            if options.deep:
                previous = await self._transaction_label_port.get_classifications_by_entity_account(
                    entity_account_id
                )
                if transactions and transactions.incomplete:
                    self._log.warning(
                        "Some %s transactions could not be read, keeping the stored ones",
                        entity.name,
                    )
                    await self._transaction_port.delete_by_entity_account_id(
                        entity_account_id,
                        only_refs={tx.ref for tx in [*investment_txs, *account_txs]},
                    )
                elif transactions and transactions.unread:
                    await self._transaction_port.delete_by_entity_account_id(
                        entity_account_id, unread=transactions.unread
                    )
                else:
                    await self._transaction_port.delete_by_entity_account_id(
                        entity_account_id
                    )
                if options.pointer_context:
                    await self._fetch_pointers_port.delete_by_entity_account_id(
                        entity_account_id
                    )
            if transactions:
                await self._transaction_port.save(transactions)
                if transactions.renamed_investments:
                    await self._transaction_port.rename_investments(
                        entity_account_id, transactions.renamed_investments
                    )
            if previous and account_txs:
                await self._transaction_label_port.restore(
                    {
                        tx.id: previous[(tx.entity.id, tx.ref)]
                        for tx in account_txs
                        if (tx.entity.id, tx.ref) in previous
                    }
                )
            if account_txs:
                await self._transaction_labeler.classify(
                    AccountTxSelection(ids=[tx.id for tx in account_txs])
                )
            if investment_txs:
                await self._transaction_labeler.link_settlements(
                    settlement_window(investment_txs)
                )
            if options.pointer_context:
                await self._fetch_pointers_port.save(
                    list(options.pointer_context.pointers.values())
                )
            await self._update_last_fetch(
                entity.id, [Feature.TRANSACTIONS], entity_account_id
            )

        new_account_ids = [
            tx.id for tx in account_txs if (tx.entity.id, tx.ref) not in previous
        ]
        if new_account_ids:
            await self._transaction_labeler.classify_external(
                AccountTxSelection(ids=new_account_ids), LabelingTrigger.AUTO
            )
        return transactions

    async def _fetch_and_store_historic(
        self,
        entity: Entity,
        specific_fetcher: FinancialEntityFetcher,
        entity_account_id: UUID,
    ) -> tuple[Historic, list[UnreadProduct]]:
        historical_position = await specific_fetcher.historical_position()
        historic_entries = await self.build_historic(
            entity,
            historical_position,
            specific_fetcher,
            entity_account_id=entity_account_id,
        )
        historic = Historic(historic_entries)

        async with self._transaction_handler_port.start():
            await self._historic_port.delete_by_entity_account_id(
                entity_account_id, unread=historical_position.unread
            )
            await self._historic_port.save(historic.entries)
            await self._update_last_fetch(
                entity.id, [Feature.HISTORIC], entity_account_id
            )
        return historic, historical_position.unread

    def _compute_historic_entry(
        self, entity, inv, txs_by_name, entity_account_id: UUID = None
    ) -> Optional[BaseHistoricEntry]:
        inv_name = inv["name"]
        related_inv_txs = txs_by_name[inv_name]

        inv_txs = [tx for tx in related_inv_txs if tx.type == TxType.INVESTMENT]
        product_type = next((tx.product_type for tx in inv_txs), None)

        if product_type == ProductType.REAL_ESTATE_CF:
            inv = RealEstateCFDetail(**inv)
        elif product_type == ProductType.FACTORING:
            inv = FactoringDetail(**inv)
        elif product_type == ProductType.ALTERNATIVE:
            inv = AlternativeDetail(**inv)
        else:
            self._log.warning(
                f"Skipping investment with unsupported product type {product_type}"
            )
            return None

        fees, interests, net_return, repaid, retentions, returned, last_return_tx = (
            compute_return_values(related_inv_txs)
        )

        last_tx_date = max(related_inv_txs, key=lambda txx: txx.date).date
        effective_maturity = (
            last_return_tx
            if (not hasattr(inv, "pending_amount") or inv.pending_amount == 0)
            else None
        )
        state = inv.state
        if isinstance(inv, AlternativeDetail):
            if inv.ended and inv.state != AlternativeState.FAILED:
                effective_maturity = last_return_tx or inv.ended
            else:
                effective_maturity = inv.ended
            state = self._alternative_historic_state(inv)

        historic_entry_base = {
            "id": uuid4(),
            "name": inv_name,
            "invested": inv.amount,
            "repaid": repaid,
            "returned": returned,
            "currency": inv.currency,
            "last_invest_date": inv.last_invest_date,
            "last_tx_date": last_tx_date,
            "effective_maturity": effective_maturity,
            "net_return": net_return,
            "fees": fees,
            "retentions": retentions,
            "interests": interests,
            "state": state,
            "entity": entity,
            "product_type": product_type,
            "related_txs": related_inv_txs,
            "entity_account_id": entity_account_id,
        }

        if product_type == ProductType.REAL_ESTATE_CF:
            return RealEstateCFEntry(
                **historic_entry_base,
                interest_rate=Dezimal(inv.interest_rate),
                maturity=inv.maturity,
                extended_maturity=inv.extended_maturity,
                type=inv.type,
                business_type=inv.business_type,
            )

        elif product_type == ProductType.FACTORING:
            return FactoringEntry(
                **historic_entry_base,
                interest_rate=Dezimal(inv.interest_rate),
                gross_interest_rate=Dezimal(inv.gross_interest_rate),
                maturity=inv.maturity,
                type=inv.type,
            )

        elif product_type == ProductType.ALTERNATIVE:
            return AlternativeEntry(
                **historic_entry_base,
                structure=inv.structure,
                category=inv.category,
                interest_rate=inv.interest_rate,
                maturity=inv.maturity,
                info=inv.info,
            )

        return None

    @staticmethod
    def _alternative_historic_state(inv: AlternativeDetail) -> str:
        if inv.ended is None:
            return inv.state.value
        if inv.state == AlternativeState.FAILED:
            return HistoricState.DEFAULTED.value
        return HistoricState.COMPLETED.value

    async def build_historic(
        self,
        entity: Entity,
        historical_position: HistoricalPosition,
        specific_fetcher: FinancialEntityFetcher,
        entity_account_id: UUID = None,
    ) -> list[BaseHistoricEntry]:
        investments_by_name = _historic_inv_by_name(historical_position)

        investments = list(investments_by_name.values())

        related_txs = await self._transaction_port.get_by_entity(entity.id)
        txs_by_name = {}
        for tx in related_txs.investment:
            if tx.name in txs_by_name:
                txs_by_name[tx.name].append(tx)
            else:
                txs_by_name[tx.name] = [tx]

        historic_entries = []
        for inv in investments:
            inv_name = inv["name"]
            if inv_name not in txs_by_name:
                self._log.warning(f"No txs for investment {inv_name}")
                continue

            historic_entry = self._compute_historic_entry(
                entity, inv, txs_by_name, entity_account_id=entity_account_id
            )
            if historic_entry is None:
                continue

            historic_entries.append(historic_entry)

        return historic_entries

    async def _update_last_fetch(
        self,
        entity_id: UUID,
        features: List[Feature],
        entity_account_id: UUID,
    ):
        now = datetime.now(tzlocal())
        records = []
        for feature in features:
            records.append(
                FetchRecord(
                    entity_id=entity_id,
                    feature=feature,
                    date=now,
                    entity_account_id=entity_account_id,
                )
            )
        await self._last_fetches_port.save(records)

    async def _enrich_crypto_assets(self, position: GlobalPosition):
        crypto_entries = position.products.get(ProductType.CRYPTO)
        if not crypto_entries:
            return

        for wallet_entry in crypto_entries.entries:
            for crypto_entry in wallet_entry.assets:
                asset_details = await self._crypto_asset_registry_port.get_by_symbol(
                    crypto_entry.symbol
                )
                if asset_details is None:
                    candidate_assets = (
                        await self._crypto_asset_info_provider.get_by_symbol(
                            crypto_entry.symbol
                        )
                    )
                    if candidate_assets:
                        asset_info = candidate_assets[0]
                        asset_info.id = uuid4()
                        await self._crypto_asset_registry_port.save(asset_info)
                        crypto_entry.crypto_asset = asset_info
                else:
                    crypto_entry.crypto_asset = asset_details

    async def _enrich_loans(self, position: GlobalPosition):
        loan_container = position.products.get(ProductType.LOAN)
        if not loan_container or not loan_container.entries:
            return

        for loan in loan_container.entries:
            if loan.installment_interests is not None:
                continue
            try:
                params = LoanCalculationParams(
                    loan_amount=None,
                    interest_rate=loan.interest_rate,
                    interest_type=loan.interest_type,
                    euribor_rate=loan.euribor_rate,
                    fixed_years=loan.fixed_years,
                    start=loan.creation,
                    end=loan.maturity,
                    principal_outstanding=loan.principal_outstanding,
                    fixed_interest_rate=loan.fixed_interest_rate,
                    installment_frequency=loan.installment_frequency,
                )
                result = await self._loan_calculator.calculate(params)
                loan.installment_interests = result.current_installment_interests
            except Exception as e:
                self._log.error(
                    "Could not compute installment_interests for loan %s %s",
                    loan.name,
                    loan.id,
                )
                self._report(e, position.entity, tags={"phase": "enrich_loans"})

    async def _sync_linked_loan_flows(self, position: GlobalPosition):
        loans_container = position.products.get(ProductType.LOAN)
        if not loans_container:
            return
        for loan in loans_container.entries:
            await self._real_estate_port.sync_linked_loan_flows(loan)

    async def _migrate_stale_references(
        self,
        old_position_id,
        new_position: GlobalPosition,
    ):
        if old_position_id is None:
            return

        old_accounts = await self._position_port.get_account_iban_index(old_position_id)
        new_accounts_by_iban: dict[str, "UUID"] = {}
        accounts_container = new_position.products.get(ProductType.ACCOUNT)
        if accounts_container and hasattr(accounts_container, "entries"):
            for acc in accounts_container.entries:
                iban = getattr(acc, "iban", None)
                if iban and iban.strip():
                    new_accounts_by_iban[iban.strip()] = acc.id

        account_mapping = {}
        for old_id, old_iban in old_accounts.items():
            if not old_iban or not old_iban.strip():
                continue
            new_id = new_accounts_by_iban.get(old_iban.strip())
            if new_id and old_id != new_id:
                account_mapping[old_id] = new_id

        old_portfolios = await self._position_port.get_portfolio_name_index(
            old_position_id
        )
        new_portfolios_by_name: dict[str, "UUID"] = {}
        portfolios_container = new_position.products.get(ProductType.FUND_PORTFOLIO)
        if portfolios_container and hasattr(portfolios_container, "entries"):
            for pf in portfolios_container.entries:
                name = getattr(pf, "name", None)
                if name and name.strip():
                    new_portfolios_by_name[name.strip()] = pf.id

        portfolio_mapping = {}
        for old_id, old_name in old_portfolios.items():
            if not old_name or not old_name.strip():
                continue
            new_id = new_portfolios_by_name.get(old_name.strip())
            if new_id and old_id != new_id:
                portfolio_mapping[old_id] = new_id

        if account_mapping or portfolio_mapping:
            self._log.info(
                "Migrating stale references: %d account(s), %d portfolio(s)",
                len(account_mapping),
                len(portfolio_mapping),
            )
            await self._position_port.migrate_references(
                account_mapping, portfolio_mapping
            )
