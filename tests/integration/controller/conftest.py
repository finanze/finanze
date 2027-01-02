import pytest_asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from infrastructure.controller.config import quart
from infrastructure.controller.routes.register_user import register_user
from infrastructure.controller.routes.user_login import user_login
from infrastructure.controller.routes.logout import logout
from infrastructure.controller.routes.change_user_password import change_user_password
from infrastructure.controller.routes.change_username import change_username
from infrastructure.controller.routes.get_status import status
from infrastructure.controller.routes.get_settings import get_settings
from infrastructure.controller.routes.update_settings import update_settings
from infrastructure.controller.routes.add_entity_login import add_entity_login
from infrastructure.controller.routes.fetch_financial_data import fetch_financial_data
from infrastructure.controller.routes.get_backups import get_backups
from infrastructure.controller.routes.upload_backup import upload_backup
from infrastructure.controller.routes.import_backup import import_backup
from infrastructure.controller.routes.connect_crypto_wallet import connect_crypto_wallet
from infrastructure.controller.routes.update_crypto_wallet import update_crypto_wallet
from infrastructure.controller.routes.delete_crypto_wallet import delete_crypto_wallet
from infrastructure.controller.routes.get_crypto_wallet_addresses import (
    get_crypto_wallet_addresses,
)
from infrastructure.controller.routes.fetch_crypto_data import (
    fetch_crypto_data as fetch_crypto_data_route,
)
from infrastructure.controller.routes.update_position import update_position
from infrastructure.controller.routes.add_manual_transaction import (
    add_manual_transaction,
)
from infrastructure.controller.routes.unsettle_manual_investment import (
    unsettle_manual_investment,
)
from infrastructure.controller.routes.delete_manual_historic_entry import (
    delete_manual_historic_entry,
)
from infrastructure.controller.routes.update_manual_transaction import (
    update_manual_transaction,
)
from infrastructure.controller.routes.delete_manual_transaction import (
    delete_manual_transaction,
)
from infrastructure.controller.routes.update_contributions import update_contributions
from infrastructure.controller.routes.positions import positions as positions_route
from infrastructure.controller.routes.transactions import (
    transactions as transactions_route,
)
from infrastructure.controller.routes.contributions import (
    contributions as contributions_route,
)
from infrastructure.controller.routes.get_available_sources import get_available_sources
from infrastructure.controller.routes.create_real_estate import (
    create_real_estate as create_real_estate_route,
)
from infrastructure.controller.routes.update_real_estate import (
    update_real_estate as update_real_estate_route,
)
from infrastructure.controller.routes.simulate_loan import (
    simulate_loan as simulate_loan_route,
)
from infrastructure.controller.routes.calculate_rental import (
    calculate_rental as calculate_rental_route,
)
from infrastructure.controller.routes.list_real_estate import (
    list_real_estate as list_real_estate_route,
)
from infrastructure.controller.routes.delete_real_estate import (
    delete_real_estate as delete_real_estate_route,
)
from infrastructure.controller.routes.save_periodic_flow import save_periodic_flow
from infrastructure.controller.routes.update_periodic_flow import update_periodic_flow
from infrastructure.controller.routes.delete_periodic_flow import delete_periodic_flow
from infrastructure.controller.routes.get_periodic_flows import (
    get_periodic_flows as get_periodic_flows_route,
)
from infrastructure.controller.routes.save_pending_flow import save_pending_flow
from infrastructure.controller.routes.update_pending_flow import update_pending_flow
from infrastructure.controller.routes.delete_pending_flow import delete_pending_flow
from infrastructure.controller.routes.settle_pending_flow import settle_pending_flow
from infrastructure.controller.routes.get_pending_flows import (
    get_pending_flows as get_pending_flows_route,
)
from infrastructure.controller.routes.get_money_events import (
    get_money_events as get_money_events_route,
)
from infrastructure.controller.routes.update_tracked_loans import (
    update_tracked_loans as update_tracked_loans_route,
)
from infrastructure.repository.earnings_expenses.periodic_flow_repository import (
    PeriodicFlowRepository,
)
from infrastructure.repository.earnings_expenses.pending_flow_repository import (
    PendingFlowRepository,
)
from infrastructure.repository.real_estate.real_estate_repository import (
    RealEstateRepository,
)
from infrastructure.repository.db.transaction_handler import TransactionHandler
from infrastructure.controller.exception_handler import register_exception_handlers

from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.manager import DBManager
from infrastructure.user_files.user_data_manager import UserDataManager
from infrastructure.config.file_legacy_config_source import FileLegacyConfigSource
from infrastructure.config.base_config import BASE_CONFIG
from infrastructure.repository.settings.settings_repository import SettingsRepository

from application.ports.sheets_initiator import SheetsInitiator
from application.ports.cloud_register import CloudRegister
from application.ports.server_details_port import ServerDetailsPort
from application.ports.feature_flag_port import FeatureFlagPort
from application.ports.credentials_port import CredentialsPort
from application.ports.sessions_port import SessionsPort
from application.ports.transaction_handler_port import TransactionHandlerPort
from application.ports.financial_entity_fetcher import FinancialEntityFetcher
from application.ports.position_port import PositionPort
from application.ports.exchange_rate_provider import ExchangeRateProvider
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.auto_contributions_port import AutoContributionsPort
from application.ports.transaction_port import TransactionPort
from application.ports.transaction_label_port import TransactionLabelPort
from application.ports.transaction_labeler import TransactionLabeler
from application.ports.label_port import LabelPort
from application.ports.historic_port import HistoricPort
from application.ports.last_fetches_port import LastFetchesPort
from application.ports.crypto_asset_port import CryptoAssetRegistryPort
from application.ports.crypto_price_provider import CryptoAssetInfoProvider
from application.ports.config_port import ConfigPort
from application.ports.backup_local_registry import BackupLocalRegistry
from application.ports.backup_repository import BackupRepository
from application.ports.backup_processor import BackupProcessor
from application.ports.datasource_backup_port import Backupable
from application.ports.datasource_initiator import DatasourceInitiator
from application.ports.public_keychain_loader import PublicKeychainLoader
from application.ports.entity_account_port import EntityAccountPort
from application.ports.crypto_wallet_port import CryptoWalletPort
from application.ports.crypto_entity_fetcher import CryptoEntityFetcher
from application.ports.external_integration_port import ExternalIntegrationPort
from application.ports.public_key_derivation import PublicKeyDerivation
from application.ports.entity_port import EntityPort
from application.ports.external_entity_port import ExternalEntityPort
from application.ports.fetch_pointers_port import FetchPointersPort
from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.manual_position_data_port import ManualPositionDataPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.ports.pending_flow_port import PendingFlowPort
from application.ports.file_storage_port import FileStoragePort
from domain.dezimal import Dezimal
from domain.public_keychain import PublicKeychain

from application.use_cases.register_user import RegisterUserImpl
from application.use_cases.user_login import UserLoginImpl
from application.use_cases.user_logout import UserLogoutImpl
from application.use_cases.change_user_password import ChangeUserPasswordImpl
from application.use_cases.change_username import ChangeUsernameImpl
from application.use_cases.get_status import GetStatusImpl
from application.use_cases.get_settings import GetSettingsImpl
from application.use_cases.update_settings import UpdateSettingsImpl
from application.use_cases.add_entity_credentials import AddEntityCredentialsImpl
from application.use_cases.fetch_financial_data import FetchFinancialDataImpl
from application.use_cases.get_backups import GetBackupsImpl
from application.use_cases.upload_backup import UploadBackupImpl
from application.use_cases.import_backup import ImportBackupImpl
from application.use_cases.connect_crypto_wallet import ConnectCryptoWalletImpl
from application.use_cases.update_crypto_wallet import UpdateCryptoWalletConnectionImpl
from application.use_cases.delete_crypto_wallet import DeleteCryptoWalletConnectionImpl
from application.use_cases.get_crypto_wallet_addresses import (
    GetCryptoWalletAddressesImpl,
)
from application.use_cases.fetch_crypto_data import FetchCryptoDataImpl
from application.use_cases.manual_account_balance import ManualAccountBalanceUpdater
from application.use_cases.manual_position_snapshot import ManualPositionSnapshotWriter
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_historic_common import ManualHistoricWriter
from application.use_cases.update_position import UpdatePositionImpl
from application.use_cases.add_manual_transaction import AddManualTransactionImpl
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.unsettle_manual_investment import (
    UnsettleManualInvestmentImpl,
)
from application.use_cases.delete_manual_historic_entry import (
    DeleteManualHistoricEntryImpl,
)
from application.use_cases.update_manual_transaction import UpdateManualTransactionImpl
from application.use_cases.delete_manual_transaction import DeleteManualTransactionImpl
from application.use_cases.update_contributions import UpdateContributionsImpl
from application.use_cases.get_position import GetPositionImpl
from application.use_cases.get_transactions import GetTransactionsImpl
from application.use_cases.get_contributions import GetContributionsImpl
from application.use_cases.get_available_entities import GetAvailableEntitiesImpl
from application.use_cases.create_real_estate import CreateRealEstateImpl
from application.use_cases.update_real_estate import UpdateRealEstateImpl
from application.use_cases.delete_real_estate import DeleteRealEstateImpl
from application.use_cases.calculate_rental import CalculateRentalImpl
from application.use_cases.simulate_loan import SimulateLoanImpl
from application.use_cases.list_real_estate import ListRealEstateImpl
from application.use_cases.save_periodic_flow import SavePeriodicFlowImpl
from application.use_cases.update_periodic_flow import UpdatePeriodicFlowImpl
from application.use_cases.delete_periodic_flow import DeletePeriodicFlowImpl
from application.use_cases.get_periodic_flows import GetPeriodicFlowsImpl
from application.use_cases.save_pending_flow import SavePendingFlowImpl
from application.use_cases.update_pending_flow import UpdatePendingFlowImpl
from application.use_cases.delete_pending_flow import DeletePendingFlowImpl
from application.use_cases.settle_pending_flow import SettlePendingFlowImpl
from application.use_cases.query_pending_flows import QueryPendingFlowsImpl
from application.use_cases.get_money_events import GetMoneyEventsImpl
from application.use_cases.update_tracked_loans import UpdateTrackedLoansImpl
from infrastructure.calculations.loan_calculator import LoanCalculator
from infrastructure.calculations.loan_simulator import LoanSimulator
from infrastructure.calculations.rental_calculator import RentalCalculator
from application.ports.tracked_updates_port import TrackedUpdatesPort

from domain.entity import Entity
from domain.backup import BackupFileType
from domain.platform import OS
from domain.status import BackendDetails, BackendOptions


@pytest_asyncio.fixture
async def app(tmp_path):
    db_client = DBClient()
    db_manager = DBManager(db_client)
    data_manager = UserDataManager(str(tmp_path))
    config_loader = SettingsRepository(db_client, FileLegacyConfigSource())

    sheets_initiator = MagicMock(spec=SheetsInitiator)

    cloud_register = MagicMock(spec=CloudRegister)
    cloud_register.connect = AsyncMock()
    cloud_register.disconnect = AsyncMock()

    server_details_port = MagicMock(spec=ServerDetailsPort)
    server_details_port.get_backend_details = AsyncMock(
        return_value=BackendDetails(
            version="0.0.0-test",
            platform_type=OS.MACOS,
            options=BackendOptions(),
        )
    )

    feature_flag_port = MagicMock(spec=FeatureFlagPort)
    feature_flag_port.get_all.return_value = {}

    credentials_port = AsyncMock(spec=CredentialsPort)
    sessions_port = AsyncMock(spec=SessionsPort)

    transaction_handler_port = MagicMock(spec=TransactionHandlerPort)
    transaction_ctx = MagicMock()
    transaction_ctx.__aenter__ = AsyncMock(return_value=None)
    transaction_ctx.__aexit__ = AsyncMock(return_value=None)
    transaction_handler_port.start = MagicMock(return_value=transaction_ctx)

    entity_fetchers: dict[Entity, FinancialEntityFetcher] = {}

    position_port = AsyncMock(spec=PositionPort)
    position_port.get_account_iban_index = AsyncMock(return_value={})
    position_port.get_portfolio_name_index = AsyncMock(return_value={})
    position_port.get_last_grouped_by_entity = AsyncMock(return_value={})
    position_port.get_last_by_entity_broken_down = AsyncMock(return_value={})
    position_port.get_by_id = AsyncMock(
        return_value=SimpleNamespace(entity=SimpleNamespace(id=uuid4()))
    )
    auto_contr_port = AsyncMock(spec=AutoContributionsPort)
    auto_contr_port.get_all_grouped_by_entity = AsyncMock(return_value={})
    transaction_port = AsyncMock(spec=TransactionPort)
    transaction_label_port = AsyncMock(spec=TransactionLabelPort)
    transaction_label_port.get_classifications_by_entity_account = AsyncMock(
        return_value={}
    )
    label_port = AsyncMock(spec=LabelPort)
    label_port.get_all = AsyncMock(return_value=[])
    transaction_labeler = AsyncMock(spec=TransactionLabeler)
    historic_port = AsyncMock(spec=HistoricPort)
    fetch_pointers_port = AsyncMock(spec=FetchPointersPort)
    historic_port.get_by_manual_key.return_value = None
    historic_port.get_manual_by_entity.return_value = []
    last_fetches_port = AsyncMock(spec=LastFetchesPort)
    crypto_asset_registry_port = AsyncMock(spec=CryptoAssetRegistryPort)
    crypto_asset_info_provider = AsyncMock(spec=CryptoAssetInfoProvider)
    exchange_rate_provider = AsyncMock(spec=ExchangeRateProvider)
    config_port = AsyncMock(spec=ConfigPort)
    config_port.load_sections.return_value = BASE_CONFIG

    backup_local_registry = AsyncMock(spec=BackupLocalRegistry)
    backup_repository = AsyncMock(spec=BackupRepository)
    backup_processor = AsyncMock(spec=BackupProcessor)
    data_initiator = MagicMock(spec=DatasourceInitiator)
    data_initiator.get_hashed_password = AsyncMock(return_value="hashed-password")

    backupable_data = AsyncMock(spec=Backupable)
    backupable_data.get_schema_revision = MagicMock(return_value=95)
    backupable_data.get_schema_hash = MagicMock(return_value="hash_95")
    backupable_ports = {
        BackupFileType.DATA: backupable_data,
    }

    keychain_loader = AsyncMock(spec=PublicKeychainLoader)
    keychain_loader.load = AsyncMock(return_value=PublicKeychain({}))

    entity_account_port = AsyncMock(spec=EntityAccountPort)
    loan_calculator = AsyncMock(spec=LoanCalculatorPort)

    crypto_wallet_port = AsyncMock(spec=CryptoWalletPort)
    crypto_wallet_port.get_by_id = AsyncMock(return_value=None)
    crypto_entity_fetchers: dict[Entity, CryptoEntityFetcher] = {}
    external_integration_port = AsyncMock(spec=ExternalIntegrationPort)
    external_integration_port.get_payloads_by_type = AsyncMock(return_value={})
    public_key_derivation = MagicMock(spec=PublicKeyDerivation)

    entity_port = AsyncMock(spec=EntityPort)
    entity_port.get_disabled_entities = AsyncMock(return_value=[])
    manual_position_data_port = AsyncMock(spec=ManualPositionDataPort)
    virtual_import_registry = AsyncMock(spec=VirtualImportRegistry)
    external_entity_port = AsyncMock(spec=ExternalEntityPort)
    external_entity_fetchers = {}

    pending_flow_port = AsyncMock(spec=PendingFlowPort)
    file_storage_port = AsyncMock(spec=FileStoragePort)
    file_storage_port.get_url = MagicMock(return_value="/static/real_estate/test.jpg")

    periodic_flow_repo = PeriodicFlowRepository(client=db_client)
    pending_flow_repo = PendingFlowRepository(client=db_client)
    real_estate_repo = RealEstateRepository(client=db_client)
    transaction_handler = TransactionHandler(client=db_client)
    tracked_updates_port = AsyncMock(spec=TrackedUpdatesPort)
    tracked_updates_port.get_last_executed.return_value = None

    register_user_uc = RegisterUserImpl(
        db_manager, data_manager, config_loader, sheets_initiator, cloud_register
    )
    user_login_uc = UserLoginImpl(
        db_manager, data_manager, config_loader, sheets_initiator, cloud_register
    )
    user_logout_uc = UserLogoutImpl(
        db_manager, config_loader, sheets_initiator, cloud_register
    )
    change_password_uc = ChangeUserPasswordImpl(db_manager, data_manager, config_loader)
    change_username_uc = ChangeUsernameImpl(db_manager, data_manager)
    get_status_uc = GetStatusImpl(
        db_manager, data_manager, server_details_port, feature_flag_port
    )
    get_settings_uc = GetSettingsImpl(config_loader)
    update_settings_uc = UpdateSettingsImpl(config_loader)
    add_entity_credentials_uc = AddEntityCredentialsImpl(
        entity_fetchers,
        credentials_port,
        sessions_port,
        transaction_handler_port,
        keychain_loader,
        entity_account_port,
        feature_flag_port,
    )
    fetch_financial_data_uc = FetchFinancialDataImpl(
        position_port,
        auto_contr_port,
        transaction_port,
        historic_port,
        entity_fetchers,
        config_port,
        credentials_port,
        sessions_port,
        last_fetches_port,
        crypto_asset_registry_port,
        crypto_asset_info_provider,
        transaction_handler_port,
        keychain_loader,
        entity_account_port,
        loan_calculator,
        real_estate_repo,
        feature_flag_port,
        fetch_pointers_port=fetch_pointers_port,
        transaction_label_port=transaction_label_port,
        transaction_labeler=transaction_labeler,
        stock_identity_port=AsyncMock(get_by_entity=AsyncMock(return_value=[])),
    )
    get_backups_uc = GetBackupsImpl(
        backupable_ports,
        backup_repository,
        backup_local_registry,
        cloud_register,
    )
    upload_backup_uc = UploadBackupImpl(
        data_initiator,
        backupable_ports,
        backup_processor,
        backup_repository,
        backup_local_registry,
        cloud_register,
    )
    import_backup_uc = ImportBackupImpl(
        data_initiator,
        backupable_ports,
        backup_processor,
        backup_repository,
        backup_local_registry,
        cloud_register,
    )
    connect_crypto_wallet_uc = ConnectCryptoWalletImpl(
        crypto_wallet_port,
        crypto_entity_fetchers,
        external_integration_port,
        public_key_derivation,
        transaction_handler_port,
    )
    update_crypto_wallet_uc = UpdateCryptoWalletConnectionImpl(crypto_wallet_port)
    delete_crypto_wallet_uc = DeleteCryptoWalletConnectionImpl(
        crypto_wallet_port,
        position_port,
        transaction_handler_port,
    )
    get_crypto_wallet_addresses_uc = GetCryptoWalletAddressesImpl(crypto_wallet_port)
    fetch_crypto_data_uc = FetchCryptoDataImpl(
        position_port,
        crypto_entity_fetchers,
        crypto_wallet_port,
        crypto_asset_registry_port,
        crypto_asset_info_provider,
        last_fetches_port,
        external_integration_port,
        transaction_handler_port,
        public_key_derivation,
        tracked_updates_port,
        config_port,
    )
    manual_position_snapshot_writer = ManualPositionSnapshotWriter(
        position_port=position_port,
        manual_position_data_port=manual_position_data_port,
        virtual_import_registry=virtual_import_registry,
        real_estate_port=real_estate_repo,
        loan_calculator=loan_calculator,
    )
    manual_account_balance_updater = ManualAccountBalanceUpdater(
        position_port=position_port,
        snapshot_writer=manual_position_snapshot_writer,
        exchange_rate_provider=exchange_rate_provider,
    )
    manual_historic_writer = ManualHistoricWriter(historic_port)
    update_position_uc = UpdatePositionImpl(
        entity_port=entity_port,
        position_port=position_port,
        crypto_asset_registry_port=crypto_asset_registry_port,
        crypto_asset_info_provider=crypto_asset_info_provider,
        transaction_handler_port=transaction_handler_port,
        virtual_import_registry=virtual_import_registry,
        snapshot_writer=manual_position_snapshot_writer,
        historic_writer=manual_historic_writer,
        deposit_ledger=ManualDepositLedger(
            transaction_port, virtual_import_registry, position_port=position_port
        ),
    )
    add_manual_transaction_uc = AddManualTransactionImpl(
        entity_port,
        transaction_port,
        virtual_import_registry,
        transaction_handler_port,
        historic_port,
        label_port,
        transaction_label_port,
        transaction_labeler,
        manual_account_balance_updater,
    )
    unsettle_manual_investment_uc = UnsettleManualInvestmentImpl(
        historic_port,
        position_port,
        transaction_port,
        virtual_import_registry,
        manual_position_snapshot_writer,
        transaction_handler_port,
        AsyncMock(spec=AlternativeValuationLedger),
    )
    delete_manual_historic_entry_uc = DeleteManualHistoricEntryImpl(
        historic_port,
        transaction_port,
        virtual_import_registry,
        transaction_handler_port,
    )
    update_manual_transaction_uc = UpdateManualTransactionImpl(
        entity_port,
        transaction_port,
        virtual_import_registry,
        transaction_handler_port,
        label_port,
        transaction_label_port,
        transaction_labeler,
    )
    delete_manual_transaction_uc = DeleteManualTransactionImpl(
        transaction_port,
        virtual_import_registry,
        transaction_handler_port,
    )
    update_contributions_uc = UpdateContributionsImpl(
        entity_port,
        auto_contr_port,
        virtual_import_registry,
        transaction_handler_port,
    )
    get_position_uc = GetPositionImpl(position_port, entity_port)
    get_transactions_uc = GetTransactionsImpl(transaction_port, entity_port)
    get_contributions_uc = GetContributionsImpl(auto_contr_port, entity_port)
    get_available_entities_uc = GetAvailableEntitiesImpl(
        entity_port,
        external_entity_port,
        external_integration_port,
        credentials_port,
        crypto_wallet_port,
        last_fetches_port,
        virtual_import_registry,
        entity_fetchers,
        external_entity_fetchers,
        entity_account_port,
        crypto_entity_fetchers,
    )
    create_real_estate_uc = CreateRealEstateImpl(
        real_estate_repo,
        periodic_flow_repo,
        transaction_handler,
        file_storage_port,
    )
    update_real_estate_uc = UpdateRealEstateImpl(
        real_estate_repo,
        periodic_flow_repo,
        transaction_handler,
        file_storage_port,
    )
    delete_real_estate_uc = DeleteRealEstateImpl(
        real_estate_repo,
        periodic_flow_repo,
        transaction_handler,
        file_storage_port,
    )
    exchange_rate_storage = AsyncMock(spec=ExchangeRateStorage)
    exchange_rate_storage.get.return_value = {"EUR": {"USD": Dezimal("1.25")}}
    rental_calculator = RentalCalculator(LoanCalculator())
    list_real_estate_uc = ListRealEstateImpl(
        real_estate_repo, position_port, rental_calculator, exchange_rate_storage
    )
    calculate_rental_uc = CalculateRentalImpl(rental_calculator, exchange_rate_storage)
    simulate_loan_uc = SimulateLoanImpl(LoanSimulator(LoanCalculator()))

    save_periodic_flow_uc = SavePeriodicFlowImpl(periodic_flow_repo, label_port)
    update_periodic_flow_uc = UpdatePeriodicFlowImpl(periodic_flow_repo, label_port)
    delete_periodic_flow_uc = DeletePeriodicFlowImpl(periodic_flow_repo)
    get_periodic_flows_uc = GetPeriodicFlowsImpl(periodic_flow_repo)
    save_pending_flow_uc = SavePendingFlowImpl(pending_flow_repo)
    update_pending_flow_uc = UpdatePendingFlowImpl(pending_flow_repo)
    delete_pending_flow_uc = DeletePendingFlowImpl(pending_flow_repo)
    query_pending_flows_uc = QueryPendingFlowsImpl(pending_flow_repo)
    settle_pending_flow_uc = SettlePendingFlowImpl(
        pending_flow_port=pending_flow_repo,
        balance_updater=manual_account_balance_updater,
        transaction_handler_port=transaction_handler,
    )
    get_money_events_uc = GetMoneyEventsImpl(
        get_contributions_uc,
        get_periodic_flows_uc,
        query_pending_flows_uc,
        entity_port,
        position_port,
    )
    loan_calc = LoanCalculator()
    update_tracked_loans_uc = UpdateTrackedLoansImpl(
        position_port=position_port,
        manual_position_data_port=manual_position_data_port,
        loan_calculator=loan_calc,
        snapshot_writer=manual_position_snapshot_writer,
        throttle_port=tracked_updates_port,
        transaction_handler_port=transaction_handler,
    )

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    test_app = quart(static_dir)

    register_exception_handlers(test_app)

    @test_app.route("/api/v1/signup", methods=["POST"])
    async def register_user_route():
        return await register_user(register_user_uc)

    @test_app.route("/api/v1/login", methods=["POST"])
    async def user_login_route():
        return await user_login(user_login_uc)

    @test_app.route("/api/v1/logout", methods=["POST"])
    async def logout_route():
        return await logout(user_logout_uc)

    @test_app.route("/api/v1/change-password", methods=["POST"])
    async def change_password_route():
        return await change_user_password(change_password_uc)

    @test_app.route("/api/v1/change-username", methods=["POST"])
    async def change_username_route():
        return await change_username(change_username_uc)

    @test_app.route("/api/v1/status", methods=["GET"])
    async def get_status_route():
        return await status(get_status_uc)

    @test_app.route("/api/v1/settings", methods=["GET"])
    async def settings_route():
        return await get_settings(get_settings_uc)

    @test_app.route("/api/v1/settings", methods=["POST"])
    async def update_settings_route():
        return await update_settings(update_settings_uc)

    @test_app.route("/api/v1/entities/login", methods=["POST"])
    async def entity_login_route():
        return await add_entity_login(add_entity_credentials_uc)

    @test_app.route("/api/v1/data/fetch/financial", methods=["POST"])
    async def fetch_financial_data_route():
        return await fetch_financial_data(fetch_financial_data_uc)

    @test_app.route("/api/v1/cloud/backup", methods=["GET"])
    async def get_backups_route():
        return await get_backups(get_backups_uc)

    @test_app.route("/api/v1/cloud/backup/upload", methods=["POST"])
    async def upload_backup_route():
        return await upload_backup(upload_backup_uc)

    @test_app.route("/api/v1/cloud/backup/import", methods=["POST"])
    async def import_backup_route():
        return await import_backup(import_backup_uc)

    @test_app.route("/api/v1/crypto-wallet", methods=["POST"])
    async def connect_crypto_wallet_route():
        return await connect_crypto_wallet(connect_crypto_wallet_uc)

    @test_app.route("/api/v1/crypto-wallet", methods=["PUT"])
    async def update_crypto_wallet_route():
        return await update_crypto_wallet(update_crypto_wallet_uc)

    @test_app.route("/api/v1/crypto-wallet/<wallet_connection_id>", methods=["DELETE"])
    async def delete_crypto_wallet_route(wallet_connection_id: str):
        return await delete_crypto_wallet(delete_crypto_wallet_uc, wallet_connection_id)

    @test_app.route("/api/v1/crypto-wallet/addresses", methods=["GET"])
    async def get_crypto_wallet_addresses_route():
        return await get_crypto_wallet_addresses(get_crypto_wallet_addresses_uc)

    @test_app.route("/api/v1/data/fetch/crypto", methods=["POST"])
    async def fetch_crypto_data_route_handler():
        return await fetch_crypto_data_route(fetch_crypto_data_uc)

    @test_app.route("/api/v1/data/manual/positions", methods=["POST"])
    async def update_position_route():
        return await update_position(update_position_uc)

    @test_app.route("/api/v1/data/manual/transactions", methods=["POST"])
    async def add_manual_transaction_route():
        return await add_manual_transaction(add_manual_transaction_uc)

    @test_app.route("/api/v1/data/manual/transactions/<tx_id>", methods=["PUT"])
    async def update_manual_transaction_route(tx_id: str):
        return await update_manual_transaction(update_manual_transaction_uc, tx_id)

    @test_app.route("/api/v1/data/manual/transactions/<tx_id>", methods=["DELETE"])
    async def delete_manual_transaction_route(tx_id: str):
        return await delete_manual_transaction(delete_manual_transaction_uc, tx_id)

    @test_app.route("/api/v1/historic/<entry_id>/unsettle", methods=["POST"])
    async def unsettle_manual_investment_route(entry_id: str):
        return await unsettle_manual_investment(unsettle_manual_investment_uc, entry_id)

    @test_app.route("/api/v1/historic/<entry_id>", methods=["DELETE"])
    async def delete_manual_historic_entry_route(entry_id: str):
        return await delete_manual_historic_entry(
            delete_manual_historic_entry_uc, entry_id
        )

    @test_app.route("/api/v1/data/manual/contributions", methods=["POST"])
    async def update_contributions_route():
        return await update_contributions(update_contributions_uc)

    @test_app.route("/api/v1/positions", methods=["GET"])
    async def get_positions_route():
        return await positions_route(get_position_uc)

    @test_app.route("/api/v1/transactions", methods=["GET"])
    async def get_transactions_route():
        return await transactions_route(get_transactions_uc)

    @test_app.route("/api/v1/contributions", methods=["GET"])
    async def get_contributions_route():
        return await contributions_route(get_contributions_uc)

    @test_app.route("/api/v1/entities", methods=["GET"])
    async def get_available_source_route():
        return await get_available_sources(get_available_entities_uc)

    @test_app.route("/api/v1/real-estate", methods=["GET"])
    async def list_re_route():
        return await list_real_estate_route(list_real_estate_uc)

    @test_app.route("/api/v1/real-estate", methods=["POST"])
    async def create_re_route():
        return await create_real_estate_route(create_real_estate_uc)

    @test_app.route("/api/v1/real-estate", methods=["PUT"])
    async def update_re_route():
        return await update_real_estate_route(update_real_estate_uc)

    @test_app.route("/api/v1/real-estate/<real_estate_id>", methods=["DELETE"])
    async def delete_re_route(real_estate_id: str):
        return await delete_real_estate_route(delete_real_estate_uc, real_estate_id)

    @test_app.route("/api/v1/calculations/loan", methods=["POST"])
    async def simulate_loan_route_handler():
        return await simulate_loan_route(simulate_loan_uc)

    @test_app.route("/api/v1/calculations/rental", methods=["POST"])
    async def calculate_rental_route_handler():
        return await calculate_rental_route(calculate_rental_uc)

    @test_app.route("/api/v1/flows/periodic", methods=["POST"])
    async def save_periodic_flow_route():
        return await save_periodic_flow(save_periodic_flow_uc)

    @test_app.route("/api/v1/flows/periodic", methods=["PUT"])
    async def update_periodic_flow_route():
        return await update_periodic_flow(update_periodic_flow_uc)

    @test_app.route("/api/v1/flows/periodic/<flow_id>", methods=["DELETE"])
    async def delete_periodic_flow_route(flow_id: str):
        return await delete_periodic_flow(delete_periodic_flow_uc, flow_id)

    @test_app.route("/api/v1/flows/periodic", methods=["GET"])
    async def get_periodic_flows_route_handler():
        return await get_periodic_flows_route(get_periodic_flows_uc)

    @test_app.route("/api/v1/flows/pending", methods=["POST"])
    async def save_pending_flow_route():
        return await save_pending_flow(save_pending_flow_uc)

    @test_app.route("/api/v1/flows/pending", methods=["PUT"])
    async def update_pending_flow_route():
        return await update_pending_flow(update_pending_flow_uc)

    @test_app.route("/api/v1/flows/pending/settle", methods=["POST"])
    async def settle_pending_flow_route():
        return await settle_pending_flow(settle_pending_flow_uc)

    @test_app.route("/api/v1/flows/pending/<flow_id>", methods=["DELETE"])
    async def delete_pending_flow_route(flow_id: str):
        return await delete_pending_flow(delete_pending_flow_uc, flow_id)

    @test_app.route("/api/v1/flows/pending", methods=["GET"])
    async def get_pending_flows_route_handler():
        return await get_pending_flows_route(query_pending_flows_uc)

    @test_app.route("/api/v1/events", methods=["GET"])
    async def get_money_events_route_handler():
        return await get_money_events_route(get_money_events_uc)

    @test_app.route("/api/v1/data/manual/positions/update-loans", methods=["POST"])
    async def update_tracked_loans_route_handler():
        return await update_tracked_loans_route(update_tracked_loans_uc)

    yield (
        test_app,
        db_client,
        entity_fetchers,
        credentials_port,
        sessions_port,
        position_port,
        last_fetches_port,
        transaction_port,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
        entity_account_port,
        crypto_wallet_port,
        crypto_entity_fetchers,
        external_integration_port,
        public_key_derivation,
        entity_port,
        manual_position_data_port,
        virtual_import_registry,
        crypto_asset_registry_port,
        crypto_asset_info_provider,
        auto_contr_port,
        external_entity_port,
        loan_calculator,
        real_estate_repo,
        periodic_flow_repo,
        pending_flow_port,
        file_storage_port,
        historic_port,
        fetch_pointers_port,
        transaction_handler_port,
        transaction_labeler,
        feature_flag_port,
    )

    await db_client.silent_close()


@pytest_asyncio.fixture
async def client(app):
    test_app, *_ = app
    async with test_app.test_client() as c:
        yield c


@pytest_asyncio.fixture
async def db_client(app):
    return app[1]


@pytest_asyncio.fixture
async def entity_fetchers(app):
    return app[2]


@pytest_asyncio.fixture
async def feature_flag_port(app):
    return app[35]


@pytest_asyncio.fixture
async def credentials_port(app):
    return app[3]


@pytest_asyncio.fixture
async def sessions_port(app):
    return app[4]


@pytest_asyncio.fixture
async def position_port(app):
    return app[5]


@pytest_asyncio.fixture
async def last_fetches_port(app):
    return app[6]


@pytest_asyncio.fixture
async def transaction_port(app):
    return app[7]


@pytest_asyncio.fixture
async def fetch_pointers_port(app):
    return app[32]


@pytest_asyncio.fixture
async def transaction_handler_port(app):
    return app[33]


@pytest_asyncio.fixture
async def transaction_labeler(app):
    return app[34]


@pytest_asyncio.fixture
async def cloud_register(app):
    return app[8]


@pytest_asyncio.fixture
async def backup_local_registry(app):
    return app[9]


@pytest_asyncio.fixture
async def backup_repository(app):
    return app[10]


@pytest_asyncio.fixture
async def backup_processor(app):
    return app[11]


@pytest_asyncio.fixture
async def backupable_ports(app):
    return app[12]


@pytest_asyncio.fixture
async def data_initiator(app):
    return app[13]


@pytest_asyncio.fixture
async def entity_account_port(app):
    return app[14]


@pytest_asyncio.fixture
async def crypto_wallet_port(app):
    return app[15]


@pytest_asyncio.fixture
async def crypto_entity_fetchers(app):
    return app[16]


@pytest_asyncio.fixture
async def external_integration_port(app):
    return app[17]


@pytest_asyncio.fixture
async def public_key_derivation(app):
    return app[18]


@pytest_asyncio.fixture
async def entity_port(app):
    return app[19]


@pytest_asyncio.fixture
async def manual_position_data_port(app):
    return app[20]


@pytest_asyncio.fixture
async def virtual_import_registry(app):
    return app[21]


@pytest_asyncio.fixture
async def crypto_asset_registry_port(app):
    return app[22]


@pytest_asyncio.fixture
async def crypto_asset_info_provider(app):
    return app[23]


@pytest_asyncio.fixture
async def auto_contr_port(app):
    return app[24]


@pytest_asyncio.fixture
async def external_entity_port(app):
    return app[25]


@pytest_asyncio.fixture
async def loan_calculator(app):
    return app[26]


@pytest_asyncio.fixture
async def real_estate_port(app):
    return app[27]


@pytest_asyncio.fixture
async def periodic_flow_repo(app):
    return app[28]


@pytest_asyncio.fixture
async def pending_flow_port(app):
    return app[29]


@pytest_asyncio.fixture
async def file_storage_port(app):
    return app[30]


@pytest_asyncio.fixture
async def historic_port(app):
    return app[31]
