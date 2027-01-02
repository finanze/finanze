import argparse
import asyncio
import logging
import os
import signal
import socket
from contextlib import AsyncExitStack
from pathlib import Path

import uvicorn

import domain.native_entities
from application.use_cases.add_entity_credentials import AddEntityCredentialsImpl
from application.use_cases.cancel_entity_login import CancelEntityLoginImpl
from application.use_cases.add_manual_transaction import AddManualTransactionImpl
from application.use_cases.calculate_loan import CalculateLoanImpl
from application.use_cases.calculate_rental import CalculateRentalImpl
from application.use_cases.calculate_savings import CalculateSavingsImpl
from application.use_cases.change_user_password import ChangeUserPasswordImpl
from application.use_cases.change_username import ChangeUsernameImpl
from application.use_cases.complete_external_entity_connection import (
    CompleteExternalEntityConnectionImpl,
)
from application.use_cases.complete_external_integration_connection import (
    CompleteExternalIntegrationConnectionImpl,
)
from application.use_cases.connect_crypto_wallet import ConnectCryptoWalletImpl
from application.use_cases.connect_external_entity import ConnectExternalEntityImpl
from application.use_cases.connect_external_integration import (
    ConnectExternalIntegrationImpl,
)
from application.use_cases.create_real_estate import CreateRealEstateImpl
from application.use_cases.create_template import CreateTemplateImpl
from application.use_cases.delete_crypto_wallet import DeleteCryptoWalletConnectionImpl
from application.use_cases.get_crypto_wallet_addresses import (
    GetCryptoWalletAddressesImpl,
)
from application.use_cases.delete_external_entity import DeleteExternalEntityImpl
from application.use_cases.delete_manual_transaction import DeleteManualTransactionImpl
from application.use_cases.get_manual_deposit_transactions import (
    GetManualDepositTransactionsImpl,
)
from application.use_cases.settle_manual_deposit import SettleManualDepositImpl
from application.use_cases.settle_manual_investment import SettleManualInvestmentImpl
from application.use_cases.partial_amortize_manual_investment import (
    PartialAmortizeManualInvestmentImpl,
)
from application.use_cases.unsettle_manual_investment import (
    UnsettleManualInvestmentImpl,
)
from application.use_cases.delete_manual_historic_entry import (
    DeleteManualHistoricEntryImpl,
)
from application.use_cases.delete_periodic_flow import DeletePeriodicFlowImpl
from application.use_cases.derive_crypto_addresses import DeriveCryptoAddressesImpl
from application.use_cases.delete_real_estate import DeleteRealEstateImpl
from application.use_cases.delete_template import DeleteTemplateImpl
from application.use_cases.disconnect_entity import DisconnectEntityImpl
from application.use_cases.disconnect_external_integration import (
    DisconnectExternalIntegrationImpl,
)
from application.use_cases.export_file import ExportFileImpl
from application.use_cases.export_sheets import ExportSheetsImpl
from application.use_cases.fetch_crypto_data import FetchCryptoDataImpl
from application.use_cases.fetch_external_financial_data import (
    FetchExternalFinancialDataImpl,
)
from application.use_cases.fetch_financial_data import FetchFinancialDataImpl
from application.use_cases.forecast import ForecastImpl
from application.use_cases.forward_integration_oauth_callback import (
    ForwardIntegrationOAuthCallbackImpl,
)
from application.use_cases.get_available_entities import GetAvailableEntitiesImpl
from application.use_cases.get_available_external_entities import (
    GetAvailableExternalEntitiesImpl,
)
from application.use_cases.get_backup_settings import GetBackupSettingsImpl
from application.use_cases.get_backups import GetBackupsImpl
from application.use_cases.get_cloud_auth import GetCloudAuthImpl
from application.use_cases.get_contributions import GetContributionsImpl
from application.use_cases.get_crypto_asset_details import GetCryptoAssetDetailsImpl
from application.use_cases.get_exchange_rates import GetExchangeRatesImpl
from application.use_cases.get_benchmark_history import GetBenchmarkHistoryImpl
from application.use_cases.get_euribor_rates import GetEuriborRatesImpl
from application.use_cases.get_external_integrations import GetExternalIntegrationsImpl
from application.use_cases.get_historic import GetHistoricImpl
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from application.use_cases.get_networth_timeline import GetNetworthTimelineImpl
from application.use_cases.get_networth_summary import GetNetworthSummaryImpl
from application.use_cases.get_mcp_config import GetMcpConfigImpl
from application.use_cases.update_mcp_config import UpdateMcpConfigImpl
from application.use_cases.regenerate_mcp_token import RegenerateMcpTokenImpl
from application.use_cases.authorize_mcp_access import AuthorizeMcpAccessImpl
from application.use_cases.authorize_api_access import AuthorizeApiAccessImpl
from application.use_cases.get_instrument_info import GetInstrumentInfoImpl
from application.use_cases.get_instrument_price import GetInstrumentPriceImpl
from application.use_cases.get_portfolio_exposure import GetPortfolioExposureImpl
from application.use_cases.get_commodity_price import GetCommodityPriceImpl
from application.use_cases.get_instruments import GetInstrumentsImpl
from application.use_cases.get_market_forecast_closed_positions import (
    GetMarketForecastClosedPositionsImpl,
)
from application.use_cases.get_market_forecast_pnl import GetMarketForecastPnlImpl
from application.use_cases.get_money_events import GetMoneyEventsImpl
from application.use_cases.get_periodic_flows import GetPeriodicFlowsImpl
from application.use_cases.get_position import GetPositionImpl
from application.use_cases.get_settings import GetSettingsImpl
from application.use_cases.get_status import GetStatusImpl
from application.use_cases.get_template_fields import GetTemplateFieldsImpl
from application.use_cases.get_templates import GetTemplatesImpl
from application.use_cases.get_transactions import GetTransactionsImpl
from application.use_cases.handle_cloud_auth import HandleCloudAuthImpl
from application.use_cases.import_backup import ImportBackupImpl
from application.use_cases.import_file import ImportFileImpl
from application.use_cases.import_sheets import ImportSheetsImpl
from application.use_cases.list_real_estate import ListRealEstateImpl
from application.use_cases.register_user import RegisterUserImpl
from application.use_cases.save_backup_settings import SaveBackupSettingsImpl
from application.use_cases.save_commodities import SaveCommoditiesImpl
from application.use_cases.save_pending_flow import SavePendingFlowImpl
from application.use_cases.update_pending_flow import UpdatePendingFlowImpl
from application.use_cases.delete_pending_flow import DeletePendingFlowImpl
from application.use_cases.settle_pending_flow import SettlePendingFlowImpl
from application.use_cases.query_pending_flows import QueryPendingFlowsImpl
from application.use_cases.save_periodic_flow import SavePeriodicFlowImpl
from application.use_cases.search_crypto_assets import SearchCryptoAssetsImpl
from application.use_cases.simulate_loan import SimulateLoanImpl
from application.use_cases.suggest_template_fields import SuggestTemplateFieldsImpl
from application.use_cases.update_contributions import UpdateContributionsImpl
from application.use_cases.update_crypto_wallet import UpdateCryptoWalletConnectionImpl
from application.use_cases.update_manual_transaction import UpdateManualTransactionImpl
from application.use_cases.manual_account_balance import ManualAccountBalanceUpdater
from application.use_cases.manual_position_snapshot import ManualPositionSnapshotWriter
from application.use_cases.manual_deposit_common import ManualDepositLedger
from application.use_cases.manual_holdings_common import ManualHoldingLedger
from application.use_cases.trade_manual_position import TradeManualPositionImpl
from application.use_cases.get_manual_holding_lots import GetManualHoldingLotsImpl
from application.use_cases.complete_manual_history import CompleteManualHistoryImpl
from application.use_cases.apply_manual_split import ApplyManualSplitImpl
from application.use_cases.discard_manual_dividend import DiscardManualDividendImpl
from application.use_cases.discard_manual_split import DiscardManualSplitImpl
from application.use_cases.find_manual_dividends import FindManualDividendsImpl
from application.use_cases.find_manual_splits import FindManualSplitsImpl
from application.use_cases.record_manual_dividends import RecordManualDividendsImpl
from application.use_cases.get_manual_holding_transactions import (
    GetManualHoldingTransactionsImpl,
)
from application.use_cases.alternative_valuation_common import (
    AlternativeValuationLedger,
)
from application.use_cases.delete_alternative_valuation import (
    DeleteAlternativeValuationImpl,
)
from application.use_cases.manual_historic_common import ManualHistoricWriter
from application.use_cases.save_alternative_valuation import (
    SaveAlternativeValuationImpl,
)
from application.use_cases.update_periodic_flow import UpdatePeriodicFlowImpl
from application.use_cases.update_position import UpdatePositionImpl
from application.use_cases.update_real_estate import UpdateRealEstateImpl
from application.use_cases.update_settings import UpdateSettingsImpl
from application.use_cases.get_telemetry_consent import GetTelemetryConsentImpl
from application.use_cases.update_telemetry_consent import UpdateTelemetryConsentImpl
from application.use_cases.update_template import UpdateTemplateImpl
from application.use_cases.set_instrument_exposure import SetInstrumentExposureImpl
from application.use_cases.suggest_instrument_exposure import (
    SuggestInstrumentExposureImpl,
)
from application.use_cases.update_instrument_profiles import (
    UpdateInstrumentProfilesImpl,
)
from application.use_cases.update_tracked_quotes import UpdateTrackedQuotesImpl
from application.use_cases.update_tracked_loans import UpdateTrackedLoansImpl
from application.use_cases.upload_backup import UploadBackupImpl
from application.use_cases.user_login import UserLoginImpl
from application.use_cases.user_logout import UserLogoutImpl
from application.use_cases.poll_external_integration_connection import (
    PollExternalIntegrationConnectionImpl,
)
from application.use_cases.create_goal import CreateGoalImpl
from application.use_cases.create_saved_calculation import (
    CreateSavedCalculationImpl,
)
from application.use_cases.create_label import CreateLabelImpl
from application.use_cases.create_labeling_rule import CreateLabelingRuleImpl
from application.use_cases.delete_goal import DeleteGoalImpl
from application.use_cases.delete_saved_calculation import (
    DeleteSavedCalculationImpl,
)
from application.use_cases.delete_label import DeleteLabelImpl
from application.use_cases.delete_labeling_rule import DeleteLabelingRuleImpl
from application.use_cases.get_ai_providers import GetAIProvidersImpl
from application.use_cases.get_ai_models import GetAIModelsImpl
from application.use_cases.get_local_models import GetLocalModelsImpl
from application.use_cases.download_local_model import DownloadLocalModelImpl
from application.use_cases.delete_local_model import DeleteLocalModelImpl
from application.use_cases.list_hugging_face_quants import (
    ListHuggingFaceQuantsImpl,
)
from application.use_cases.import_local_model import ImportLocalModelImpl
from application.use_cases.get_labeling_rules import GetLabelingRulesImpl
from application.use_cases.get_goals import GetGoalsImpl
from application.use_cases.get_saved_calculations import GetSavedCalculationsImpl
from application.use_cases.get_labels import GetLabelsImpl
from application.use_cases.preview_labeling_rule import PreviewLabelingRuleImpl
from application.use_cases.relabel_transactions import RelabelTransactionsImpl
from application.use_cases.update_goal import UpdateGoalImpl
from application.use_cases.update_saved_calculation import (
    UpdateSavedCalculationImpl,
)
from application.use_cases.update_label import UpdateLabelImpl
from application.use_cases.update_labeling_rule import UpdateLabelingRuleImpl
from application.use_cases.update_transaction_labels import (
    UpdateTransactionLabelsImpl,
)
from application.use_cases.validate_ai_model import ValidateAIModelImpl
from application.use_cases.get_ai_server_info import GetAIServerInfoImpl
from application.use_cases.get_cashflow_summary import GetCashflowSummaryImpl
from application.use_cases.get_recurring_movements import GetRecurringMovementsImpl
from application.use_cases.ignore_recurring_movement import (
    IgnoreRecurringMovementImpl,
)
from application.use_cases.restore_recurring_movement import (
    RestoreRecurringMovementImpl,
)
from domain.backup import BackupFileType
from domain.export import FileFormat
from domain.external_integration import ExternalIntegrationId
from domain.platform import Distribution
from domain.telemetry import TelemetryContext
from domain.user_login import LoginRequest
from infrastructure.client.cloud.backup.backup_client import BackupClient
from infrastructure.client.cloud.backup.http_file_transfer_strategy import (
    HttpFileTransferStrategy,
)
from infrastructure.client.ai.openai.openai_client import OpenAIClient
from infrastructure.client.ai.anthropic.anthropic_client import AnthropicClient
from infrastructure.client.ai.chatgpt.chatgpt_client import ChatGPTClient
from infrastructure.client.ai.chatgpt.chatgpt_oauth import ChatGPTOAuth
from infrastructure.client.ai.openai_compatible.openai_compatible_client import (
    OpenAICompatibleClient,
)
from infrastructure.client.ai.openrouter.openrouter_client import OpenRouterClient
from infrastructure.agent_runtime.runtime_pool import AgentRuntimePool
from infrastructure.agent_runtime.runtime_sandbox import AgentRuntimeSandbox
from infrastructure.client.ai.github_copilot.copilot_runtime_provisioner import (
    CopilotRuntimeProvisioner,
)
from infrastructure.client.ai.github_copilot.github_copilot_client import (
    GITHUB_DEVICE_SCOPE,
    PROVIDER as GITHUB_COPILOT_RUNTIME,
    GitHubCopilotClient,
    resolve_github_copilot_client_id,
)
from infrastructure.client.ai.github_copilot.github_device_flow import (
    GitHubDeviceFlow,
)
from infrastructure.client.ai.claude_agent.claude_agent_client import (
    ClaudeAgentClient,
)
from infrastructure.client.ai.claude_agent.claude_cli_locator import (
    CLI_PATH_ENV as CLAUDE_CLI_PATH_ENV,
    ClaudeCliLocator,
)
from infrastructure.client.ai.claude_agent.claude_model_discovery import (
    ClaudeModelDiscovery,
)
from infrastructure.local_models.huggingface_catalog_client import (
    HuggingFaceCatalogClient,
)
from infrastructure.local_models.llama_router_client import LlamaRouterClient
from infrastructure.local_models.llama_router_process import LlamaRouterProcess
from infrastructure.local_models.local_model_catalog import StaticLocalModelCatalog
from infrastructure.local_models.local_model_imports import LocalModelFileImports
from infrastructure.local_models.local_model_runtime import LocalModelRuntimeAdapter
from infrastructure.local_models.local_models_ai_client import LocalModelsAIClient
from infrastructure.client.crypto.etherscan.etherscan_client import EtherscanClient
from infrastructure.client.crypto.ethplorer.ethplorer_client import EthplorerClient
from infrastructure.client.crypto.btb.btb_client import BtbClient
from infrastructure.client.crypto.zerion.zerion_client import ZerionClient
from infrastructure.client.entity.crypto.bitcoin.bitcoin_fetcher import BitcoinFetcher
from infrastructure.client.entity.crypto.bsc.bsc_fetcher import BSCFetcher
from infrastructure.client.entity.crypto.ethereum.ethereum_fetcher import (
    EthereumFetcher,
)
from infrastructure.client.entity.crypto.litecoin.litecoin_fetcher import (
    LitecoinFetcher,
)
from infrastructure.client.entity.crypto.tron.tron_fetcher import TronFetcher
from infrastructure.client.entity.crypto.btb.btb_fetcher import BtbFetcher
from infrastructure.client.entity.crypto.zerion.zerion_fetcher import ZerionFetcher
from infrastructure.client.entity.exchange.binance.binance_fetcher import (
    BinanceFetcher,
)
from infrastructure.client.entity.exchange.kraken.kraken_fetcher import KrakenFetcher
from infrastructure.client.entity.exchange.polymarket.polymarket_fetcher import (
    PolymarketFetcher,
)
from infrastructure.client.entity.financial.cajamar.cajamar_fetcher import (
    CajamarFetcher,
)
from infrastructure.client.entity.financial.b100.b100_fetcher import B100Fetcher
from infrastructure.client.entity.financial.crescenta.crescenta_fetcher import (
    CrescentaFetcher,
)
from infrastructure.client.entity.financial.trading212.trading212_fetcher import (
    Trading212Fetcher,
)
from infrastructure.client.entity.financial.degiro.degiro_fetcher import DegiroFetcher
from infrastructure.client.entity.financial.ibkr.ibkr_fetcher import IBKRFetcher
from infrastructure.client.entity.financial.f24.f24_fetcher import F24Fetcher
from infrastructure.client.entity.financial.indexa_capital.indexa_capital_fetcher import (
    IndexaCapitalFetcher,
)
from infrastructure.client.entity.financial.ing.ing_fetcher import INGFetcher
from infrastructure.client.entity.financial.mintos.mintos_fetcher import MintosFetcher
from infrastructure.client.entity.financial.myinvestor import MyInvestorScraper
from infrastructure.client.entity.financial.psd2.enablebanking_fetcher import (
    EnableBankingFetcher,
)
from infrastructure.client.entity.financial.psd2.gocardless_fetcher import (
    GoCardlessFetcher,
)
from infrastructure.client.entity.financial.sego.sego_fetcher import SegoFetcher
from infrastructure.client.entity.financial.tr.trade_republic_fetcher import (
    TradeRepublicFetcher,
)
from infrastructure.client.entity.financial.unicaja.unicaja_fetcher import (
    UnicajaFetcher,
)
from infrastructure.client.entity.financial.urbanitae.urbanitae_fetcher import (
    UrbanitaeFetcher,
)
from infrastructure.client.entity.financial.wecity.wecity_fetcher import WecityFetcher
from infrastructure.client.features.feature_flag_client import FeatureFlagClient
from infrastructure.client.interests.ecb_client import ECBClient
from infrastructure.client.keychain.public_keychain_client import PublicKeychainClient
from infrastructure.client.financial.gocardless.gocardless_client import (
    GoCardlessClient,
)
from infrastructure.client.financial.enablebanking.enablebanking_client import (
    EnableBankingClient,
)
from infrastructure.client.instrument.extraetf_client import ExtraEtfClient
from infrastructure.client.instrument.finect_client import FinectClient
from infrastructure.client.instrument.ft_client import FtClient
from infrastructure.client.instrument.instrument_exposure_adapter import (
    InstrumentExposureAdapter,
)
from infrastructure.client.instrument.instrument_provider_adapter import (
    InstrumentProviderAdapter,
)
from infrastructure.client.instrument.local_etf_client import LocalEtfClient
from infrastructure.client.instrument.yfinance_client import YFinanceClient
from infrastructure.client.stock_profile.stock_profile_dataset_client import (
    StockProfileDatasetClient,
)
from infrastructure.client.rates.crypto.crypto_price_client import CryptoAssetInfoClient
from infrastructure.client.benchmark.benchmark_dataset_client import (
    BenchmarkDatasetClient,
)
from infrastructure.client.dataset.file_static_dataset_store import (
    FileStaticDatasetStore,
)
from infrastructure.client.depositary_receipt.depositary_receipt_dataset_client import (
    DepositaryReceiptDatasetClient,
)
from infrastructure.client.rates.crypto.crypto_price_history_adapter import (
    CryptoPriceHistoryAdapter,
)
from infrastructure.client.rates.fx.historic_exchange_rate_client import (
    HistoricExchangeRateClient,
)
from infrastructure.client.rates.crypto.file_crypto_dataset_store import (
    FileCryptoDatasetStore,
)
from infrastructure.client.rates.exchange_rate_client import ExchangeRateClient
from infrastructure.client.benchmark.benchmark_data_adapter import (
    BenchmarkDataAdapter,
)
from infrastructure.client.rates.metal.metal_history_dataset_client import (
    MetalHistoryDatasetClient,
)
from infrastructure.client.rates.metal.metal_price_client import MetalPriceClient
from infrastructure.cloud.backup.backup_processor_adapter import (
    BackupProcessorAdapter,
)
from infrastructure.cloud.cloud_data_register import CloudDataRegister
from infrastructure.config.file_legacy_config_source import FileLegacyConfigSource
from infrastructure.config.legacy_config_backup_importer import (
    LegacyConfigBackupImporter,
)
from infrastructure.config.server_details_adapter import (
    ServerDetailsAdapter,
    detect_distribution,
    detect_os,
    detect_os_version,
    resolve_version,
)
from infrastructure.controller.api_session_guard import register_api_session_guard
from infrastructure.controller.config import quart
from infrastructure.controller.controllers import register_routes
from infrastructure.api_session.in_memory_api_session_store import (
    InMemoryApiSessionStore,
)
from infrastructure.crypto.public_key_derivation_adapter import (
    PublicKeyDerivationAdapter,
)
from infrastructure.features.env_feature_flag_adapter import EnvFeatureFlagAdapter
from infrastructure.keychain.public_keychain_adapter import PublicKeychainAdapter
from infrastructure.client.ai.ai_model_presets import AI_MODEL_PRESETS
from infrastructure.labeling.ai_labeling_presets import (
    LABELING_BATCH_SIZES,
    LABELING_PRESETS,
)
from infrastructure.labeling.ai_labeling_provider import AILabelingProvider
from infrastructure.labeling.transaction_labeler_adapter import (
    TransactionLabelerAdapter,
)
from infrastructure.file_storage.exchange_rate_file_storage import (
    ExchangeRateFileStorage,
)
from infrastructure.file_storage.local_file_storage import LocalFileStorage
from infrastructure.mcp.gateway import McpGateway
from infrastructure.mcp.server_factory import (
    MCP_PATH,
    build_http_app,
    build_mcp_server,
)
from infrastructure.mcp.use_cases import McpUseCases
from infrastructure.mcp.tool_catalog import McpToolCatalog
from infrastructure.repository import (
    AutoContributionsRepository,
    EntityRepository,
    HistoricRepository,
    PositionRepository,
    TransactionRepository,
)
from infrastructure.repository.alternatives.alternative_valuation_repository import (
    AlternativeValuationRepository,
)
from infrastructure.repository.credentials.credentials_repository import (
    CredentialsRepository,
)
from infrastructure.repository.entity_account.entity_account_repository import (
    EntityAccountRepository,
)
from infrastructure.repository.crypto.crypto_asset_repository import (
    CryptoAssetRegistryRepository,
)
from infrastructure.repository.crypto.crypto_wallet_repository import (
    CryptoWalletRepository,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.manager import DBManager
from infrastructure.repository.db.transaction_handler import TransactionHandler
from infrastructure.repository.earnings_expenses.pending_flow_repository import (
    PendingFlowRepository,
)
from infrastructure.repository.earnings_expenses.periodic_flow_repository import (
    PeriodicFlowRepository,
)
from infrastructure.repository.entity.external_entity_repository import (
    ExternalEntityRepository,
)
from infrastructure.calculations.loan_calculator import LoanCalculator
from infrastructure.calculations.loan_simulator import LoanSimulator
from infrastructure.calculations.rental_calculator import RentalCalculator
from infrastructure.repository.external_integration.external_integration_repository import (
    ExternalIntegrationRepository,
)
from infrastructure.repository.host_identity.host_identity_repository import (
    HostIdentityRepository,
)
from infrastructure.repository.fetch.last_fetches_repository import (
    LastFetchesRepository,
)
from infrastructure.repository.fetch.fetch_pointers_repository import (
    FetchPointersRepository,
)
from infrastructure.repository.keychain.public_keychain_repository import (
    PublicKeychainRepository,
)
from infrastructure.repository.suggestion.discarded_suggestion_repository import (
    DiscardedSuggestionRepository,
)
from infrastructure.repository.goals.goal_repository import GoalRepository
from infrastructure.repository.instrument.instrument_repository import (
    InstrumentRepository,
)
from infrastructure.repository.instrument.stock_identity_repository import (
    StockIdentityRepository,
)
from infrastructure.repository.saved_calculations.saved_calculation_repository import (
    SavedCalculationRepository,
)
from infrastructure.repository.labeling.label_repository import LabelRepository
from infrastructure.repository.mcp.mcp_config_repository import McpConfigRepository
from infrastructure.repository.cashflow.ignored_recurring_movement_repository import (
    IgnoredRecurringMovementRepository,
)
from infrastructure.repository.labeling.labeling_rule_repository import (
    LabelingRuleRepository,
)
from infrastructure.repository.labeling.transaction_label_repository import (
    TransactionLabelRepository,
)
from infrastructure.repository.position.manual_position_data_repository import (
    ManualPositionDataSQLRepository,
)
from infrastructure.repository.real_estate.real_estate_repository import (
    RealEstateRepository,
)
from infrastructure.repository.networth_timeline.networth_timeline_repository import (
    NetworthTimelineSQLRepository,
)
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)
from infrastructure.repository.instrument_history.instrument_price_history_repository import (
    InstrumentPriceHistorySQLRepository,
)
from infrastructure.repository.sessions.sessions_repository import SessionsRepository
from infrastructure.repository.settings.settings_repository import SettingsRepository
from infrastructure.repository.templates.template_repository import TemplateRepository
from infrastructure.repository.tracked_updates.tracked_updates_repository import (
    TrackedUpdatesRepository,
)
from infrastructure.repository.virtual.virtual_import_repository import (
    VirtualImportRepository,
)
from infrastructure.sheets.sheets_adapter import SheetsAdapter
from infrastructure.sheets.sheets_service_loader import SheetsServiceLoader
from infrastructure.table.csv_file_table_adapter import CSVFileTableAdapter
from infrastructure.table.html_file_table_adapter import HTMLFileTableAdapter
from infrastructure.table.pdf_file_table_adapter import PDFFileTableAdapter
from infrastructure.table.table_rw_dispatcher import TableRWDispatcher
from infrastructure.ai.ai_task_runner import AITaskRunner
from infrastructure.ai_exposure.ai_instrument_exposure_suggester import (
    AIInstrumentExposureSuggester,
)
from infrastructure.ai_import.ai_import_extractor_adapter import (
    AIImportExtractorAdapter,
)
from infrastructure.ai_import.import_document import ImportDocumentReader
from infrastructure.ai_import.memory_import_preview_store import (
    MemoryImportPreviewStore,
)
from infrastructure.ai_import.pdfium_page_renderer import PdfiumPageRenderer
from infrastructure.ai_import.pillow_image_normalizer import PillowImageNormalizer
from infrastructure.table.xlsx_file_table_adapter import XLSXFileTableAdapter
from infrastructure.templating.templated_data_generator import TemplatedDataGenerator
from infrastructure.templating.templated_data_parser import TemplateDataParser
from infrastructure.tax.bundled_dividend_withholding_rules import (
    BundledDividendWithholdingRules,
)
from infrastructure.telemetry.file_telemetry_consent import FileTelemetryConsent
from infrastructure.telemetry.noop_error_reporter import NoopErrorReporter
from infrastructure.telemetry.sentry_error_reporter import SentryErrorReporter
from infrastructure.user_files.user_data_manager import UserDataManager

GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS = 5


async def serve(server: uvicorn.Server):
    # uvicorn re-raises SIGTERM after shutting down, which would skip our cleanup
    signal.signal(signal.SIGTERM, lambda *_: None)
    await server.serve()


class FinanzeServer:
    def __init__(self, args: argparse.Namespace):
        self._args = args
        self._quart_app = None
        self._asgi_app = None
        self._mcp_servers = []
        self._db_client = None
        self._financial_entity_fetchers = None
        self._local_model_runtime = None
        self._agent_runtime_pool = None
        self._error_reporter = NoopErrorReporter()
        self._log = logging.getLogger(__name__)

    async def _setup_error_reporting(self, consent_port: FileTelemetryConsent):
        dsn = os.getenv("FINANZE_ERRORS_DSN")
        if not dsn:
            return

        self._error_reporter = SentryErrorReporter(
            dsn=dsn,
            environment=os.getenv("FINANZE_ENVIRONMENT", "production"),
            release=resolve_version(),
        )

        try:
            consent = await consent_port.get()
        except Exception:
            self._log.warning("Could not read telemetry consent", exc_info=True)
            return

        self._error_reporter.set_context(
            TelemetryContext(
                environment=os.getenv("FINANZE_ENVIRONMENT", "production"),
                release=resolve_version(),
                operative_system=detect_os(),
                os_version=detect_os_version(),
                distribution=detect_distribution(),
                install_id=consent.install_id,
            )
        )
        self._error_reporter.set_enabled(consent.error_reporting)

    def _handle_loop_exception(self, loop, context):
        loop.default_exception_handler(context)

        exception = context.get("exception")
        if exception:
            self._error_reporter.capture_exception(
                exception, tags={"phase": "event_loop"}
            )

    async def _init(self):
        args = self._args
        self._check_port()

        self._log.info("Initializing components...")

        self._db_client = DBClient()
        db_client = self._db_client
        db_manager = DBManager(db_client)
        data_manager = UserDataManager(args.data_dir)
        api_session_port = (
            InMemoryApiSessionStore(remember_ttl=args.api_session_remember_ttl)
            if args.api_session
            else None
        )

        telemetry_consent_port = FileTelemetryConsent(args.data_dir)
        await self._setup_error_reporting(telemetry_consent_port)

        static_upload_dir = args.data_dir / Path("static")

        settings_repository = SettingsRepository(db_client, FileLegacyConfigSource())
        mcp_config_repository = McpConfigRepository(db_client)
        external_integration_repository = ExternalIntegrationRepository(
            client=db_client
        )
        sheets_initiator = SheetsServiceLoader()
        cloud_register = CloudDataRegister()
        etherscan_client = EtherscanClient()
        ethplorer_client = EthplorerClient()
        zerion_client = ZerionClient()
        btb_client = BtbClient()
        gocardless_client = GoCardlessClient(port=args.port)
        enablebanking_client = EnableBankingClient()
        polymarket_fetcher = PolymarketFetcher()
        models_dir = args.data_dir / Path("models")
        llama_router = LlamaRouterClient()
        llama_process = LlamaRouterProcess(
            args.llama_server_path, models_dir, llama_router
        )
        await llama_process.cleanup_stale()
        local_model_runtime = LocalModelRuntimeAdapter(
            llama_process,
            os.getenv("FINANZE_LLAMA_SERVER_URL"),
            os.getenv("FINANZE_LLAMA_SERVER_API_KEY"),
        )
        self._local_model_runtime = local_model_runtime
        local_model_imports = LocalModelFileImports(models_dir)
        local_model_catalog = StaticLocalModelCatalog()
        hugging_face_catalog = HuggingFaceCatalogClient()
        ai_clients = {
            ExternalIntegrationId.OPENROUTER: OpenRouterClient(),
            ExternalIntegrationId.OPENAI: OpenAIClient(),
            ExternalIntegrationId.OPENAI_COMPATIBLE: OpenAICompatibleClient(),
            ExternalIntegrationId.LOCAL_MODELS: LocalModelsAIClient(
                local_model_runtime, llama_router, local_model_catalog
            ),
            ExternalIntegrationId.CHATGPT: ChatGPTClient(
                ChatGPTOAuth(HostIdentityRepository(db_client), args.port),
                external_integration_repository,
            ),
            ExternalIntegrationId.ANTHROPIC: AnthropicClient(),
        }
        agent_runtime_sandbox = AgentRuntimeSandbox(
            args.data_dir / Path("agent_runtimes")
        )
        await agent_runtime_sandbox.cleanup_stale()
        agent_runtime_pool = AgentRuntimePool()
        self._agent_runtime_pool = agent_runtime_pool
        ai_clients[ExternalIntegrationId.GITHUB_COPILOT] = GitHubCopilotClient(
            GitHubDeviceFlow(resolve_github_copilot_client_id(), GITHUB_DEVICE_SCOPE),
            CopilotRuntimeProvisioner(
                agent_runtime_sandbox.runtime_dir(GITHUB_COPILOT_RUNTIME)
            ),
            agent_runtime_pool,
            agent_runtime_sandbox,
            external_integration_repository,
        )
        if detect_distribution() != Distribution.DOCKER or os.getenv(
            CLAUDE_CLI_PATH_ENV
        ):
            ai_clients[ExternalIntegrationId.CLAUDE_AGENT] = ClaudeAgentClient(
                ClaudeCliLocator(),
                ClaudeModelDiscovery(),
                agent_runtime_pool,
                agent_runtime_sandbox,
                client_app=f"finanze/{resolve_version()}",
            )

        crypto_entity_fetchers = {
            domain.native_entities.BITCOIN: BitcoinFetcher(),
            domain.native_entities.ETHEREUM: EthereumFetcher(
                etherscan_client, ethplorer_client
            ),
            domain.native_entities.LITECOIN: LitecoinFetcher(),
            domain.native_entities.TRON: TronFetcher(),
            domain.native_entities.BSC: BSCFetcher(etherscan_client, ethplorer_client),
            domain.native_entities.ZERION: ZerionFetcher(zerion_client),
            domain.native_entities.BTB_FINANCE: BtbFetcher(btb_client),
        }

        if os.getenv("E2E_TEST_MODE", "").strip() == "1":
            from e2e.test_mode import get_e2e_financial_fetchers

            self._log.warning("E2E TEST MODE ACTIVE - using mock fetchers")
            financial_entity_fetchers = get_e2e_financial_fetchers()
        else:
            financial_entity_fetchers = {
                domain.native_entities.MY_INVESTOR: MyInvestorScraper(),
                domain.native_entities.TRADE_REPUBLIC: TradeRepublicFetcher(),
                domain.native_entities.UNICAJA: UnicajaFetcher(),
                domain.native_entities.URBANITAE: UrbanitaeFetcher(),
                domain.native_entities.WECITY: WecityFetcher(),
                domain.native_entities.SEGO: SegoFetcher(),
                domain.native_entities.MINTOS: MintosFetcher(),
                domain.native_entities.F24: F24Fetcher(),
                domain.native_entities.INDEXA_CAPITAL: IndexaCapitalFetcher(),
                domain.native_entities.ING: INGFetcher(),
                domain.native_entities.CAJAMAR: CajamarFetcher(),
                domain.native_entities.DEGIRO: DegiroFetcher(),
                domain.native_entities.IBKR: IBKRFetcher(),
                domain.native_entities.B100: B100Fetcher(),
                domain.native_entities.CRESCENTA: CrescentaFetcher(),
                domain.native_entities.TRADING212: Trading212Fetcher(),
                domain.native_entities.BINANCE: BinanceFetcher(),
                domain.native_entities.KRAKEN: KrakenFetcher(),
                domain.native_entities.POLYMARKET: polymarket_fetcher,
            }

        self._financial_entity_fetchers = financial_entity_fetchers

        external_entity_fetchers = {
            ExternalIntegrationId.GOCARDLESS: GoCardlessFetcher(gocardless_client),
            ExternalIntegrationId.ENABLE_BANKING: EnableBankingFetcher(
                enablebanking_client
            ),
        }

        external_integrations = {
            ExternalIntegrationId.GOOGLE_SHEETS: sheets_initiator,
            ExternalIntegrationId.ETHERSCAN: etherscan_client,
            ExternalIntegrationId.GOCARDLESS: gocardless_client,
            ExternalIntegrationId.ENABLE_BANKING: enablebanking_client,
            ExternalIntegrationId.ETHPLORER: ethplorer_client,
            ExternalIntegrationId.ZERION: zerion_client,
            ExternalIntegrationId.BTB_FINANCE: btb_client,
            **ai_clients,
        }

        external_labeling_providers = {
            integration_id: AILabelingProvider(
                client,
                LABELING_PRESETS.get(integration_id, []),
                LABELING_BATCH_SIZES.get(integration_id),
            )
            for integration_id, client in ai_clients.items()
        }

        sheets_adapter = SheetsAdapter(sheets_initiator)
        csv_tsv_adapter = CSVFileTableAdapter()
        table_rw_adapter = TableRWDispatcher(
            {
                FileFormat.CSV: csv_tsv_adapter,
                FileFormat.TSV: csv_tsv_adapter,
                FileFormat.XLSX: XLSXFileTableAdapter(),
                FileFormat.HTML: HTMLFileTableAdapter(),
                FileFormat.PDF: PDFFileTableAdapter(),
            }
        )

        template_processor = TemplatedDataGenerator()
        template_parser = TemplateDataParser()

        position_repository = PositionRepository(client=db_client)
        manual_position_data_repository = ManualPositionDataSQLRepository(
            client=db_client
        )
        auto_contrib_repository = AutoContributionsRepository(client=db_client)
        transaction_repository = TransactionRepository(client=db_client)
        historic_repository = HistoricRepository(client=db_client)
        alternative_valuation_repository = AlternativeValuationRepository(
            client=db_client
        )
        networth_timeline_repository = NetworthTimelineSQLRepository(client=db_client)
        alternative_valuation_ledger = AlternativeValuationLedger(
            alternative_valuation_repository, networth_timeline_repository
        )
        entity_repository = EntityRepository(client=db_client)
        sessions_repository = SessionsRepository(client=db_client)
        virtual_import_registry = VirtualImportRepository(client=db_client)
        crypto_wallet_repository = CryptoWalletRepository(client=db_client)
        crypto_asset_repository = CryptoAssetRegistryRepository(client=db_client)
        last_fetches_repository = LastFetchesRepository(client=db_client)
        fetch_pointers_repository = FetchPointersRepository(client=db_client)
        tracked_updates_repository = TrackedUpdatesRepository(client=db_client)
        periodic_flow_repository = PeriodicFlowRepository(client=db_client)
        pending_flow_repository = PendingFlowRepository(client=db_client)
        real_estate_repository = RealEstateRepository(client=db_client)
        gains_timeline_repository = GainsTimelineSQLRepository(client=db_client)
        instrument_price_history_repository = InstrumentPriceHistorySQLRepository(
            client=db_client
        )
        external_entity_repository = ExternalEntityRepository(client=db_client)
        template_repository = TemplateRepository(client=db_client)
        entity_account_repository = EntityAccountRepository(client=db_client)
        label_repository = LabelRepository(client=db_client)
        goal_repository = GoalRepository(client=db_client)
        saved_calculation_repository = SavedCalculationRepository(client=db_client)
        instrument_repository = InstrumentRepository(client=db_client)
        discarded_suggestion_repository = DiscardedSuggestionRepository(
            client=db_client
        )
        labeling_rule_repository = LabelingRuleRepository(client=db_client)
        transaction_label_repository = TransactionLabelRepository(client=db_client)
        ignored_recurring_movement_repository = IgnoredRecurringMovementRepository(
            client=db_client
        )

        public_keychain_data_repository = PublicKeychainRepository(client=db_client)
        public_keychain_fetcher_client = PublicKeychainClient()
        public_keychain = PublicKeychainAdapter(
            data_port=public_keychain_data_repository,
            fetcher_port=public_keychain_fetcher_client,
        )

        file_storage_repository = LocalFileStorage(
            upload_dir=static_upload_dir, static_url_prefix="/static"
        )
        exchange_rate_storage = ExchangeRateFileStorage(args.data_dir)

        exchange_rate_client = ExchangeRateClient()
        ecb_client = ECBClient()
        crypto_asset_info_client = CryptoAssetInfoClient(
            dataset_store=FileCryptoDatasetStore(str(args.data_dir))
        )
        metal_price_client = MetalPriceClient()
        metal_history_client = MetalHistoryDatasetClient(
            store=FileStaticDatasetStore(str(args.data_dir), "metals")
        )
        historic_exchange_rate_client = HistoricExchangeRateClient(
            store=FileStaticDatasetStore(str(args.data_dir), "fx")
        )
        benchmark_dataset_client = BenchmarkDatasetClient(
            store=FileStaticDatasetStore(str(args.data_dir), "benchmarks")
        )
        instrument_provider = InstrumentProviderAdapter()
        public_key_derivation = PublicKeyDerivationAdapter()

        credentials_port = CredentialsRepository(client=db_client)

        transaction_handler = TransactionHandler(client=db_client)
        import_preview_store = MemoryImportPreviewStore()
        ai_task_runner = AITaskRunner(external_integration_repository, ai_clients)
        ai_document_reader = ImportDocumentReader(
            table_rw_adapter, PillowImageNormalizer(), PdfiumPageRenderer()
        )
        ai_import_extractor = AIImportExtractorAdapter(
            settings_repository, ai_task_runner, ai_document_reader
        )

        transaction_labeler = TransactionLabelerAdapter(
            transaction_port=transaction_repository,
            transaction_label_port=transaction_label_repository,
            labeling_rule_port=labeling_rule_repository,
            label_port=label_repository,
            config_port=settings_repository,
            external_integration_port=external_integration_repository,
            providers=external_labeling_providers,
            transaction_handler_port=transaction_handler,
        )

        user_login = UserLoginImpl(
            db_manager,
            data_manager,
            settings_repository,
            sheets_initiator,
            cloud_register,
            self._error_reporter,
            api_session_port=api_session_port,
        )
        register_user = RegisterUserImpl(
            db_manager,
            data_manager,
            settings_repository,
            sheets_initiator,
            cloud_register,
            self._error_reporter,
            api_session_port=api_session_port,
        )
        change_user_password = ChangeUserPasswordImpl(
            db_manager, data_manager, settings_repository
        )
        change_username = ChangeUsernameImpl(db_manager, data_manager)
        server_options_port = ServerDetailsAdapter(args)
        if os.getenv("ENV_FF"):
            feature_flag_port = EnvFeatureFlagAdapter()
        else:
            users = await data_manager.get_users()
            feature_flag_port = FeatureFlagClient(
                operative_system=server_options_port.get_os(), users=users
            )
            await feature_flag_port.load()

        get_status = GetStatusImpl(
            db_manager,
            data_manager,
            server_options_port,
            feature_flag_port,
            api_session_port=api_session_port,
        )
        user_logout = UserLogoutImpl(
            db_manager,
            settings_repository,
            sheets_initiator,
            cloud_register,
            self._error_reporter,
            agent_runtime_port=agent_runtime_pool,
            import_preview_store=import_preview_store,
            api_session_port=api_session_port,
        )

        get_available_entities = GetAvailableEntitiesImpl(
            entity_repository,
            external_entity_repository,
            external_integration_repository,
            credentials_port,
            crypto_wallet_repository,
            last_fetches_repository,
            virtual_import_registry,
            financial_entity_fetchers,
            external_entity_fetchers,
            entity_account_repository,
            crypto_entity_fetchers,
        )
        loan_calculator = LoanCalculator()
        fetch_financial_data = FetchFinancialDataImpl(
            position_repository,
            auto_contrib_repository,
            transaction_repository,
            historic_repository,
            financial_entity_fetchers,
            settings_repository,
            credentials_port,
            sessions_repository,
            last_fetches_repository,
            crypto_asset_repository,
            crypto_asset_info_client,
            transaction_handler,
            public_keychain,
            entity_account_repository,
            loan_calculator,
            real_estate_repository,
            feature_flag_port,
            fetch_pointers_port=fetch_pointers_repository,
            transaction_label_port=transaction_label_repository,
            transaction_labeler=transaction_labeler,
            stock_identity_port=StockIdentityRepository(client=db_client),
            error_reporter=self._error_reporter,
            valuation_ledger=alternative_valuation_ledger,
        )
        fetch_crypto_data = FetchCryptoDataImpl(
            position_repository,
            crypto_entity_fetchers,
            crypto_wallet_repository,
            crypto_asset_repository,
            crypto_asset_info_client,
            last_fetches_repository,
            external_integration_repository,
            transaction_handler,
            public_key_derivation,
            tracked_updates_repository,
            settings_repository,
            self._error_reporter,
        )
        fetch_external_financial_data = FetchExternalFinancialDataImpl(
            entity_repository,
            external_entity_repository,
            position_repository,
            external_entity_fetchers,
            external_integration_repository,
            last_fetches_repository,
            transaction_handler,
            transaction_repository,
            transaction_labeler,
            settings_repository,
            transaction_label_repository,
        )
        export_sheets = ExportSheetsImpl(
            position_repository,
            auto_contrib_repository,
            transaction_repository,
            historic_repository,
            sheets_adapter,
            last_fetches_repository,
            external_integration_repository,
            entity_repository,
            template_repository,
            template_processor,
            settings_repository,
        )
        export_file = ExportFileImpl(
            position_repository,
            auto_contrib_repository,
            transaction_repository,
            historic_repository,
            entity_repository,
            template_repository,
            template_processor,
            table_rw_adapter,
        )
        import_sheets = ImportSheetsImpl(
            position_repository,
            transaction_repository,
            sheets_adapter,
            entity_repository,
            external_integration_repository,
            settings_repository,
            virtual_import_registry,
            template_repository,
            template_parser,
            transaction_handler,
            transaction_label_repository,
            transaction_labeler,
        )
        import_file = ImportFileImpl(
            position_port=position_repository,
            transaction_port=transaction_repository,
            table_rw_port=table_rw_adapter,
            entity_port=entity_repository,
            virtual_import_registry=virtual_import_registry,
            template_port=template_repository,
            template_parser=template_parser,
            transaction_handler_port=transaction_handler,
            transaction_labeler=transaction_labeler,
            ai_import_extractor=ai_import_extractor,
            preview_store=import_preview_store,
        )
        add_entity_credentials = AddEntityCredentialsImpl(
            financial_entity_fetchers,
            credentials_port,
            sessions_repository,
            transaction_handler,
            public_keychain,
            entity_account_repository,
            feature_flag_port,
        )
        cancel_entity_login = CancelEntityLoginImpl(financial_entity_fetchers)
        disconnect_entity = DisconnectEntityImpl(
            credentials_port,
            sessions_repository,
            transaction_handler,
            entity_account_repository,
            transaction_repository,
            auto_contrib_repository,
            historic_repository,
            fetch_pointers_repository,
        )
        get_settings = GetSettingsImpl(settings_repository)
        update_settings = UpdateSettingsImpl(settings_repository)
        get_telemetry_consent = GetTelemetryConsentImpl(telemetry_consent_port)
        update_telemetry_consent = UpdateTelemetryConsentImpl(
            telemetry_consent_port, self._error_reporter
        )
        get_entities_position = GetPositionImpl(position_repository, entity_repository)
        get_contributions = GetContributionsImpl(
            auto_contrib_repository, entity_repository
        )
        get_historic = GetHistoricImpl(historic_repository, entity_repository)
        get_gains_timeline = GetGainsTimelineImpl(
            gains_timeline_repository,
            exchange_rate_storage,
            entity_repository,
            metal_history_client,
            instrument_provider,
            instrument_price_history_repository,
            historic_exchange_rate_provider=historic_exchange_rate_client,
        )
        get_networth_timeline = GetNetworthTimelineImpl(
            networth_timeline_repository,
            exchange_rate_storage,
            entity_repository,
            real_estate_repository,
            metal_history_client,
            historic_exchange_rate_provider=historic_exchange_rate_client,
        )
        get_networth_summary = GetNetworthSummaryImpl(
            position_repository,
            entity_repository,
            real_estate_repository,
            exchange_rate_storage,
        )
        get_mcp_config = GetMcpConfigImpl(mcp_config_repository)
        update_mcp_config = UpdateMcpConfigImpl(mcp_config_repository)
        regenerate_mcp_token = RegenerateMcpTokenImpl(mcp_config_repository)
        authorize_mcp_access = AuthorizeMcpAccessImpl(mcp_config_repository, db_manager)
        get_transactions = GetTransactionsImpl(
            transaction_repository, entity_repository
        )
        market_forecast_provider = polymarket_fetcher
        get_market_forecast_pnl = GetMarketForecastPnlImpl(
            entity_account_repository,
            credentials_port,
            market_forecast_provider,
        )
        get_market_forecast_closed_positions = GetMarketForecastClosedPositionsImpl(
            entity_account_repository,
            credentials_port,
            market_forecast_provider,
        )
        get_exchange_rates = GetExchangeRatesImpl(
            exchange_rate_client,
            crypto_asset_info_client,
            metal_price_client,
            exchange_rate_storage,
            position_repository,
        )
        connect_external_entity = ConnectExternalEntityImpl(
            entity_repository,
            external_entity_repository,
            external_entity_fetchers,
            external_integration_repository,
        )
        complete_external_entity_connection = CompleteExternalEntityConnectionImpl(
            external_entity_repository,
            external_entity_fetchers,
            external_integration_repository,
        )
        delete_external_entity = DeleteExternalEntityImpl(
            external_entity_repository,
            external_entity_fetchers,
            external_integration_repository,
            transaction_repository,
            last_fetches_repository,
            transaction_handler,
        )
        get_available_external_entities = GetAvailableExternalEntitiesImpl(
            entity_repository,
            external_entity_repository,
            external_entity_fetchers,
            external_integration_repository,
        )
        connect_crypto_wallet = ConnectCryptoWalletImpl(
            crypto_wallet_repository,
            crypto_entity_fetchers,
            external_integration_repository,
            public_key_derivation,
            transaction_handler,
        )
        update_crypto_wallet = UpdateCryptoWalletConnectionImpl(
            crypto_wallet_repository
        )
        delete_crypto_wallet = DeleteCryptoWalletConnectionImpl(
            crypto_wallet_repository,
            position_repository,
            transaction_handler,
        )
        get_crypto_wallet_addresses = GetCryptoWalletAddressesImpl(
            crypto_wallet_repository
        )
        derive_crypto_addresses = DeriveCryptoAddressesImpl(
            public_key_derivation,
            entity_repository,
        )
        save_commodities = SaveCommoditiesImpl(
            position_repository,
            exchange_rate_client,
            metal_price_client,
            last_fetches_repository,
            transaction_handler,
        )
        get_external_integrations = GetExternalIntegrationsImpl(
            external_integration_repository, external_integrations
        )
        connect_external_integrations = ConnectExternalIntegrationImpl(
            external_integration_repository,
            external_integrations,
        )
        disconnect_external_integrations = DisconnectExternalIntegrationImpl(
            external_integration_repository,
            external_integrations,
        )
        complete_external_integration_connection = (
            CompleteExternalIntegrationConnectionImpl(
                external_integration_repository,
                external_integrations,
            )
        )
        poll_external_integration_connection = PollExternalIntegrationConnectionImpl(
            external_integration_repository,
            external_integrations,
        )
        forward_integration_oauth_callback = ForwardIntegrationOAuthCallbackImpl(
            external_integrations
        )

        get_instruments = GetInstrumentsImpl(instrument_provider)
        get_instrument_info = GetInstrumentInfoImpl(instrument_provider)
        get_instrument_price = GetInstrumentPriceImpl(
            instrument_history_provider=instrument_provider,
            instrument_price_history=instrument_price_history_repository,
            instrument_info_provider=instrument_provider,
            historic_exchange_rate_provider=historic_exchange_rate_client,
            gains_timeline_port=gains_timeline_repository,
            crypto_price_history=CryptoPriceHistoryAdapter(),
        )
        get_commodity_price = GetCommodityPriceImpl(
            metal_history_client, historic_exchange_rate_client
        )
        get_portfolio_exposure = GetPortfolioExposureImpl(
            instrument_repository,
            position_repository,
            entity_repository,
            exchange_rate_storage,
        )
        set_instrument_exposure = SetInstrumentExposureImpl(
            instrument_repository, position_repository
        )
        suggest_instrument_exposure = SuggestInstrumentExposureImpl(
            position_repository,
            AIInstrumentExposureSuggester(
                settings_repository, ai_task_runner, ai_document_reader
            ),
        )
        update_instrument_profiles = UpdateInstrumentProfilesImpl(
            instrument_repository,
            InstrumentExposureAdapter(
                stock_profiles=StockProfileDatasetClient(
                    store=FileStaticDatasetStore(str(args.data_dir), "stock-profiles")
                ),
                yahoo=YFinanceClient(),
                etf_list=LocalEtfClient(),
                finect=FinectClient(),
                extraetf=ExtraEtfClient(),
                ft=FtClient(),
            ),
            position_repository,
            entity_repository,
        )
        search_crypto_assets = SearchCryptoAssetsImpl(crypto_asset_info_client)
        get_crypto_asset_details = GetCryptoAssetDetailsImpl(
            crypto_asset_info_client, entity_repository
        )

        save_periodic_flow = SavePeriodicFlowImpl(
            periodic_flow_repository, label_repository
        )
        update_periodic_flow = UpdatePeriodicFlowImpl(
            periodic_flow_repository, label_repository
        )
        delete_periodic_flow = DeletePeriodicFlowImpl(periodic_flow_repository)
        get_periodic_flows = GetPeriodicFlowsImpl(periodic_flow_repository)
        save_pending_flow = SavePendingFlowImpl(pending_flow_repository)
        update_pending_flow = UpdatePendingFlowImpl(pending_flow_repository)
        delete_pending_flow = DeletePendingFlowImpl(pending_flow_repository)
        query_pending_flows = QueryPendingFlowsImpl(pending_flow_repository)
        get_money_events = GetMoneyEventsImpl(
            get_contributions,
            get_periodic_flows,
            query_pending_flows,
            entity_repository,
            position_repository,
        )

        create_real_estate = CreateRealEstateImpl(
            real_estate_repository,
            periodic_flow_repository,
            transaction_handler,
            file_storage_repository,
        )
        update_real_estate = UpdateRealEstateImpl(
            real_estate_repository,
            periodic_flow_repository,
            transaction_handler,
            file_storage_repository,
        )
        delete_real_estate = DeleteRealEstateImpl(
            real_estate_repository,
            periodic_flow_repository,
            transaction_handler,
            file_storage_repository,
        )
        rental_calculator = RentalCalculator(loan_calculator)
        list_real_estate = ListRealEstateImpl(
            real_estate_repository,
            position_repository,
            rental_calculator,
            exchange_rate_storage,
        )
        calculate_loan = CalculateLoanImpl(loan_calculator)
        simulate_loan = SimulateLoanImpl(LoanSimulator(loan_calculator))
        calculate_rental = CalculateRentalImpl(rental_calculator, exchange_rate_storage)
        calculate_savings = CalculateSavingsImpl()
        get_euribor_rates = GetEuriborRatesImpl(ecb_client)
        get_goals = GetGoalsImpl(
            goal_repository,
            transaction_repository,
            entity_repository,
            exchange_rate_storage,
        )
        create_goal = CreateGoalImpl(goal_repository)
        update_goal = UpdateGoalImpl(goal_repository)
        delete_goal = DeleteGoalImpl(goal_repository)
        get_saved_calculations = GetSavedCalculationsImpl(saved_calculation_repository)
        create_saved_calculation = CreateSavedCalculationImpl(
            saved_calculation_repository
        )
        update_saved_calculation = UpdateSavedCalculationImpl(
            saved_calculation_repository
        )
        delete_saved_calculation = DeleteSavedCalculationImpl(
            saved_calculation_repository
        )
        get_benchmark_history = GetBenchmarkHistoryImpl(
            BenchmarkDataAdapter(benchmark_dataset_client, metal_history_client)
        )
        forecast = ForecastImpl(
            position_port=position_repository,
            auto_contributions_port=auto_contrib_repository,
            periodic_flow_port=periodic_flow_repository,
            pending_flow_port=pending_flow_repository,
            real_estate_port=real_estate_repository,
            entity_port=entity_repository,
            rental_calculator=rental_calculator,
            loan_calculator=loan_calculator,
            exchange_rate_storage=exchange_rate_storage,
        )
        update_contributions = UpdateContributionsImpl(
            entity_port=entity_repository,
            auto_contributions_port=auto_contrib_repository,
            virtual_import_registry=virtual_import_registry,
            transaction_handler_port=transaction_handler,
        )
        manual_position_snapshot_writer = ManualPositionSnapshotWriter(
            position_port=position_repository,
            manual_position_data_port=manual_position_data_repository,
            virtual_import_registry=virtual_import_registry,
            real_estate_port=real_estate_repository,
            loan_calculator=loan_calculator,
        )
        manual_account_balance_updater = ManualAccountBalanceUpdater(
            position_port=position_repository,
            snapshot_writer=manual_position_snapshot_writer,
            exchange_rate_provider=exchange_rate_client,
        )
        manual_historic_writer = ManualHistoricWriter(
            historic_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            valuation_ledger=alternative_valuation_ledger,
        )
        manual_deposit_ledger = ManualDepositLedger(
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            position_port=position_repository,
            networth_timeline_port=networth_timeline_repository,
        )
        manual_holding_ledger = ManualHoldingLedger(
            transaction_port=transaction_repository,
            gains_timeline_port=gains_timeline_repository,
            virtual_import_registry=virtual_import_registry,
            position_port=position_repository,
            instrument_price_history=instrument_price_history_repository,
            networth_timeline_port=networth_timeline_repository,
            historic_exchange_rate_provider=historic_exchange_rate_client,
        )
        update_position = UpdatePositionImpl(
            entity_port=entity_repository,
            position_port=position_repository,
            crypto_asset_registry_port=crypto_asset_repository,
            crypto_asset_info_provider=crypto_asset_info_client,
            transaction_handler_port=transaction_handler,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            historic_writer=manual_historic_writer,
            deposit_ledger=manual_deposit_ledger,
            holding_ledger=manual_holding_ledger,
            valuation_port=alternative_valuation_repository,
        )
        save_alternative_valuation = SaveAlternativeValuationImpl(
            valuation_port=alternative_valuation_repository,
            valuation_ledger=alternative_valuation_ledger,
            position_port=position_repository,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            transaction_handler_port=transaction_handler,
        )
        delete_alternative_valuation = DeleteAlternativeValuationImpl(
            valuation_port=alternative_valuation_repository,
            valuation_ledger=alternative_valuation_ledger,
            transaction_handler_port=transaction_handler,
        )
        trade_manual_position = TradeManualPositionImpl(
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
            transaction_handler_port=transaction_handler,
        )
        get_manual_holding_lots = GetManualHoldingLotsImpl(
            holding_ledger=manual_holding_ledger
        )
        complete_manual_history = CompleteManualHistoryImpl(
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
            transaction_handler_port=transaction_handler,
        )
        get_manual_holding_transactions = GetManualHoldingTransactionsImpl(
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            position_port=position_repository,
            holding_ledger=manual_holding_ledger,
        )
        find_manual_dividends = FindManualDividendsImpl(
            holding_ledger=manual_holding_ledger,
            transaction_port=transaction_repository,
            discarded_suggestion_port=discarded_suggestion_repository,
            instrument_history_provider=instrument_provider,
            instrument_price_history=instrument_price_history_repository,
            historic_exchange_rate_provider=historic_exchange_rate_client,
            dividend_withholding_rules=BundledDividendWithholdingRules(
                DepositaryReceiptDatasetClient(
                    store=FileStaticDatasetStore(
                        str(args.data_dir), "depositary-receipts"
                    )
                )
            ),
            config_port=settings_repository,
        )
        record_manual_dividends = RecordManualDividendsImpl(
            holding_ledger=manual_holding_ledger,
            transaction_labeler=transaction_labeler,
            transaction_handler_port=transaction_handler,
        )
        discard_manual_dividend = DiscardManualDividendImpl(
            holding_ledger=manual_holding_ledger,
            discarded_suggestion_port=discarded_suggestion_repository,
        )
        find_manual_splits = FindManualSplitsImpl(
            holding_ledger=manual_holding_ledger,
            position_port=position_repository,
            discarded_suggestion_port=discarded_suggestion_repository,
            instrument_history_provider=instrument_provider,
            instrument_price_history=instrument_price_history_repository,
        )
        apply_manual_split = ApplyManualSplitImpl(
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
            position_port=position_repository,
            virtual_import_registry=virtual_import_registry,
            networth_timeline_port=networth_timeline_repository,
            transaction_handler_port=transaction_handler,
        )
        discard_manual_split = DiscardManualSplitImpl(
            holding_ledger=manual_holding_ledger,
            discarded_suggestion_port=discarded_suggestion_repository,
        )
        add_manual_transaction = AddManualTransactionImpl(
            entity_port=entity_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            transaction_handler_port=transaction_handler,
            historic_port=historic_repository,
            label_port=label_repository,
            transaction_label_port=transaction_label_repository,
            transaction_labeler=transaction_labeler,
            balance_updater=manual_account_balance_updater,
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
        )
        update_manual_transaction = UpdateManualTransactionImpl(
            entity_port=entity_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            transaction_handler_port=transaction_handler,
            label_port=label_repository,
            transaction_label_port=transaction_label_repository,
            transaction_labeler=transaction_labeler,
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
        )
        delete_manual_transaction = DeleteManualTransactionImpl(
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            transaction_handler_port=transaction_handler,
            holding_ledger=manual_holding_ledger,
            update_position=update_position,
        )
        settle_manual_deposit = SettleManualDepositImpl(
            entity_port=entity_repository,
            position_port=position_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            transaction_handler_port=transaction_handler,
            deposit_ledger=manual_deposit_ledger,
        )
        get_manual_deposit_transactions = GetManualDepositTransactionsImpl(
            position_port=position_repository,
            virtual_import_registry=virtual_import_registry,
            deposit_ledger=manual_deposit_ledger,
        )
        settle_manual_investment = SettleManualInvestmentImpl(
            entity_port=entity_repository,
            position_port=position_repository,
            transaction_port=transaction_repository,
            historic_port=historic_repository,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            transaction_handler_port=transaction_handler,
            valuation_ledger=alternative_valuation_ledger,
        )
        partial_amortize_manual_investment = PartialAmortizeManualInvestmentImpl(
            entity_port=entity_repository,
            position_port=position_repository,
            transaction_port=transaction_repository,
            historic_port=historic_repository,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            transaction_handler_port=transaction_handler,
            valuation_ledger=alternative_valuation_ledger,
        )
        unsettle_manual_investment = UnsettleManualInvestmentImpl(
            historic_port=historic_repository,
            position_port=position_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            transaction_handler_port=transaction_handler,
            valuation_ledger=alternative_valuation_ledger,
        )
        delete_manual_historic_entry = DeleteManualHistoricEntryImpl(
            historic_port=historic_repository,
            transaction_port=transaction_repository,
            virtual_import_registry=virtual_import_registry,
            transaction_handler_port=transaction_handler,
        )
        update_tracked_quotes = UpdateTrackedQuotesImpl(
            position_port=position_repository,
            manual_position_data_port=manual_position_data_repository,
            instrument_info_provider=instrument_provider,
            exchange_rate_provider=exchange_rate_client,
            exchange_rate_storage=exchange_rate_storage,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=manual_position_snapshot_writer,
            throttle_port=tracked_updates_repository,
            config_port=settings_repository,
            transaction_handler_port=transaction_handler,
            error_reporter=self._error_reporter,
        )
        update_tracked_loans = UpdateTrackedLoansImpl(
            position_port=position_repository,
            manual_position_data_port=manual_position_data_repository,
            loan_calculator=loan_calculator,
            snapshot_writer=manual_position_snapshot_writer,
            throttle_port=tracked_updates_repository,
            transaction_handler_port=transaction_handler,
            error_reporter=self._error_reporter,
        )
        settle_pending_flow = SettlePendingFlowImpl(
            pending_flow_port=pending_flow_repository,
            balance_updater=manual_account_balance_updater,
            transaction_handler_port=transaction_handler,
        )
        create_template = CreateTemplateImpl(template_repository)
        update_template = UpdateTemplateImpl(template_repository)
        delete_template = DeleteTemplateImpl(template_repository)
        get_templates = GetTemplatesImpl(template_repository)
        get_template_fields = GetTemplateFieldsImpl()
        suggest_template_fields = SuggestTemplateFieldsImpl(
            table_rw_adapter, template_parser, template_repository
        )

        get_labels = GetLabelsImpl(label_repository)
        create_label = CreateLabelImpl(label_repository)
        update_label = UpdateLabelImpl(label_repository)
        delete_label = DeleteLabelImpl(
            label_repository, labeling_rule_repository, transaction_handler
        )
        get_labeling_rules = GetLabelingRulesImpl(labeling_rule_repository)
        create_labeling_rule = CreateLabelingRuleImpl(
            labeling_rule_repository,
            label_repository,
            transaction_labeler,
            transaction_handler,
        )
        update_labeling_rule = UpdateLabelingRuleImpl(
            labeling_rule_repository,
            label_repository,
            transaction_label_repository,
            transaction_labeler,
            transaction_handler,
        )
        delete_labeling_rule = DeleteLabelingRuleImpl(
            labeling_rule_repository, transaction_label_repository, transaction_handler
        )
        preview_labeling_rule = PreviewLabelingRuleImpl(transaction_repository)
        relabel_transactions = RelabelTransactionsImpl(
            transaction_repository,
            transaction_label_repository,
            transaction_labeler,
            transaction_handler,
        )
        update_transaction_labels = UpdateTransactionLabelsImpl(
            transaction_repository,
            transaction_label_repository,
            label_repository,
            transaction_labeler,
            transaction_handler,
        )
        get_ai_providers = GetAIProvidersImpl(
            external_integration_repository, ai_clients, AI_MODEL_PRESETS
        )
        get_ai_models = GetAIModelsImpl(external_integration_repository, ai_clients)
        validate_ai_model = ValidateAIModelImpl(
            external_integration_repository, ai_clients
        )
        get_ai_server_info = GetAIServerInfoImpl(
            external_integration_repository, ai_clients
        )
        get_local_models = GetLocalModelsImpl(
            external_integration_repository,
            local_model_runtime,
            llama_router,
            local_model_imports,
            local_model_catalog,
        )
        download_local_model = DownloadLocalModelImpl(
            external_integration_repository,
            local_model_runtime,
            llama_router,
            local_model_catalog,
            hugging_face_catalog,
        )
        delete_local_model = DeleteLocalModelImpl(
            external_integration_repository,
            local_model_runtime,
            llama_router,
            local_model_imports,
        )
        list_hugging_face_quants = ListHuggingFaceQuantsImpl(hugging_face_catalog)
        import_local_model = ImportLocalModelImpl(
            external_integration_repository,
            local_model_runtime,
            llama_router,
            local_model_imports,
        )
        get_cashflow_summary = GetCashflowSummaryImpl(
            transaction_repository,
            label_repository,
            entity_repository,
            exchange_rate_storage,
            periodic_flow_repository,
            auto_contrib_repository,
        )
        get_recurring_movements = GetRecurringMovementsImpl(
            transaction_repository,
            label_repository,
            entity_repository,
            periodic_flow_repository,
            exchange_rate_storage,
            ignored_recurring_movement_repository,
        )
        ignore_recurring_movement = IgnoreRecurringMovementImpl(
            ignored_recurring_movement_repository
        )
        restore_recurring_movement = RestoreRecurringMovementImpl(
            ignored_recurring_movement_repository
        )

        backup_processor = BackupProcessorAdapter()
        backup_repository = BackupClient(HttpFileTransferStrategy())

        backupable_ports = {
            BackupFileType.DATA: db_manager,
        }
        upload_backup = UploadBackupImpl(
            data_initiator=db_manager,
            backupable_ports=backupable_ports,
            backup_processor=backup_processor,
            backup_repository=backup_repository,
            backup_local_registry=cloud_register,
            cloud_register=cloud_register,
        )
        import_backup = ImportBackupImpl(
            data_initiator=db_manager,
            backupable_ports=backupable_ports,
            backup_processor=backup_processor,
            backup_repository=backup_repository,
            backup_local_registry=cloud_register,
            cloud_register=cloud_register,
            legacy_config_importer=LegacyConfigBackupImporter(settings_repository),
            error_reporter=self._error_reporter,
        )
        get_backups = GetBackupsImpl(
            backupable_ports=backupable_ports,
            backup_repository=backup_repository,
            backup_local_registry=cloud_register,
            cloud_register=cloud_register,
        )

        handle_cloud_auth = HandleCloudAuthImpl(
            cloud_register=cloud_register,
        )

        get_cloud_auth = GetCloudAuthImpl(
            cloud_register=cloud_register,
        )

        get_backup_settings = GetBackupSettingsImpl(
            backup_settings_port=cloud_register,
        )

        save_backup_settings = SaveBackupSettingsImpl(
            backup_settings_port=cloud_register,
            cloud_register=cloud_register,
        )

        self._log.info("Initial component setup completed.")

        auto_log = await self._init_user(args, user_login)

        self._log.info("Setting up REST API...")

        self._quart_app = quart(static_upload_dir, self._error_reporter)
        if api_session_port is not None:
            register_api_session_guard(
                self._quart_app,
                AuthorizeApiAccessImpl(api_session_port, db_manager),
            )
        else:
            self._log.warning(
                "API session protection disabled (FINANZE_API_SESSION=false): any client reaching the server can use the API while unlocked"
            )
        mcp_tool_catalog = McpToolCatalog()
        await register_routes(
            self._quart_app,
            user_login,
            register_user,
            change_user_password,
            change_username,
            get_available_entities,
            fetch_financial_data,
            fetch_crypto_data,
            fetch_external_financial_data,
            export_sheets,
            export_file,
            import_sheets,
            import_file,
            add_entity_credentials,
            cancel_entity_login,
            get_status,
            user_logout,
            get_settings,
            update_settings,
            disconnect_entity,
            get_entities_position,
            get_contributions,
            get_historic,
            get_gains_timeline,
            get_networth_timeline,
            get_transactions,
            get_exchange_rates,
            get_money_events,
            connect_external_entity,
            complete_external_entity_connection,
            delete_external_entity,
            get_available_external_entities,
            connect_crypto_wallet,
            update_crypto_wallet,
            delete_crypto_wallet,
            get_crypto_wallet_addresses,
            derive_crypto_addresses,
            save_commodities,
            get_external_integrations,
            connect_external_integrations,
            disconnect_external_integrations,
            complete_external_integration_connection,
            save_periodic_flow,
            update_periodic_flow,
            delete_periodic_flow,
            get_periodic_flows,
            get_market_forecast_pnl,
            get_market_forecast_closed_positions,
            save_pending_flow,
            update_pending_flow,
            delete_pending_flow,
            settle_pending_flow,
            query_pending_flows,
            create_real_estate,
            update_real_estate,
            delete_real_estate,
            list_real_estate,
            calculate_loan,
            simulate_loan,
            calculate_rental,
            calculate_savings,
            forecast,
            update_contributions,
            update_position,
            add_manual_transaction,
            settle_manual_investment,
            partial_amortize_manual_investment,
            unsettle_manual_investment,
            delete_manual_historic_entry,
            update_manual_transaction,
            delete_manual_transaction,
            get_instruments,
            get_instrument_info,
            update_tracked_quotes,
            update_tracked_loans,
            search_crypto_assets,
            get_crypto_asset_details,
            create_template,
            update_template,
            delete_template,
            get_templates,
            get_template_fields,
            suggest_template_fields,
            upload_backup,
            import_backup,
            get_backups,
            handle_cloud_auth,
            get_cloud_auth,
            get_backup_settings,
            save_backup_settings,
            get_euribor_rates,
            get_telemetry_consent,
            update_telemetry_consent,
            get_labels_uc=get_labels,
            create_label_uc=create_label,
            update_label_uc=update_label,
            delete_label_uc=delete_label,
            get_labeling_rules_uc=get_labeling_rules,
            create_labeling_rule_uc=create_labeling_rule,
            update_labeling_rule_uc=update_labeling_rule,
            delete_labeling_rule_uc=delete_labeling_rule,
            preview_labeling_rule_uc=preview_labeling_rule,
            relabel_transactions_uc=relabel_transactions,
            update_transaction_labels_uc=update_transaction_labels,
            get_ai_providers_uc=get_ai_providers,
            get_ai_models_uc=get_ai_models,
            validate_ai_model_uc=validate_ai_model,
            get_ai_server_info_uc=get_ai_server_info,
            get_cashflow_summary_uc=get_cashflow_summary,
            get_recurring_movements_uc=get_recurring_movements,
            ignore_recurring_movement_uc=ignore_recurring_movement,
            restore_recurring_movement_uc=restore_recurring_movement,
            get_mcp_config_uc=get_mcp_config,
            update_mcp_config_uc=update_mcp_config,
            regenerate_mcp_token_uc=regenerate_mcp_token,
            mcp_tool_catalog=mcp_tool_catalog,
            get_local_models_uc=get_local_models,
            download_local_model_uc=download_local_model,
            delete_local_model_uc=delete_local_model,
            list_hugging_face_quants_uc=list_hugging_face_quants,
            import_local_model_uc=import_local_model,
            poll_external_integration_connection_uc=poll_external_integration_connection,
            forward_integration_oauth_callback_uc=forward_integration_oauth_callback,
            get_goals_uc=get_goals,
            create_goal_uc=create_goal,
            update_goal_uc=update_goal,
            delete_goal_uc=delete_goal,
            get_saved_calculations_uc=get_saved_calculations,
            create_saved_calculation_uc=create_saved_calculation,
            update_saved_calculation_uc=update_saved_calculation,
            delete_saved_calculation_uc=delete_saved_calculation,
            settle_manual_deposit_uc=settle_manual_deposit,
            get_manual_deposit_transactions_uc=get_manual_deposit_transactions,
            trade_manual_position_uc=trade_manual_position,
            get_manual_holding_lots_uc=get_manual_holding_lots,
            complete_manual_history_uc=complete_manual_history,
            get_manual_holding_transactions_uc=get_manual_holding_transactions,
            find_manual_dividends_uc=find_manual_dividends,
            record_manual_dividends_uc=record_manual_dividends,
            discard_manual_dividend_uc=discard_manual_dividend,
            find_manual_splits_uc=find_manual_splits,
            apply_manual_split_uc=apply_manual_split,
            discard_manual_split_uc=discard_manual_split,
            get_instrument_price_uc=get_instrument_price,
            get_benchmark_history_uc=get_benchmark_history,
            get_commodity_price_uc=get_commodity_price,
            get_portfolio_exposure_uc=get_portfolio_exposure,
            set_instrument_exposure_uc=set_instrument_exposure,
            suggest_instrument_exposure_uc=suggest_instrument_exposure,
            update_instrument_profiles_uc=update_instrument_profiles,
            save_alternative_valuation_uc=save_alternative_valuation,
            delete_alternative_valuation_uc=delete_alternative_valuation,
        )

        self._log.info("Setting up MCP server...")
        mcp_use_cases = McpUseCases(
            get_settings=get_settings,
            get_available_entities=get_available_entities,
            get_networth_summary=get_networth_summary,
            get_position=get_entities_position,
            update_position=update_position,
            get_contributions=get_contributions,
            update_contributions=update_contributions,
            get_historic=get_historic,
            settle_manual_investment=settle_manual_investment,
            settle_manual_deposit=settle_manual_deposit,
            trade_manual_position=trade_manual_position,
            get_manual_holding_lots=get_manual_holding_lots,
            complete_manual_history=complete_manual_history,
            partial_amortize_manual_investment=partial_amortize_manual_investment,
            unsettle_manual_investment=unsettle_manual_investment,
            delete_manual_historic_entry=delete_manual_historic_entry,
            get_portfolio_exposure=get_portfolio_exposure,
            get_networth_timeline=get_networth_timeline,
            get_gains_timeline=get_gains_timeline,
            get_benchmark_history=get_benchmark_history,
            get_transactions=get_transactions,
            add_manual_transaction=add_manual_transaction,
            update_manual_transaction=update_manual_transaction,
            delete_manual_transaction=delete_manual_transaction,
            update_transaction_labels=update_transaction_labels,
            get_periodic_flows=get_periodic_flows,
            save_periodic_flow=save_periodic_flow,
            update_periodic_flow=update_periodic_flow,
            delete_periodic_flow=delete_periodic_flow,
            query_pending_flows=query_pending_flows,
            save_pending_flow=save_pending_flow,
            update_pending_flow=update_pending_flow,
            delete_pending_flow=delete_pending_flow,
            settle_pending_flow=settle_pending_flow,
            get_money_events=get_money_events,
            get_labels=get_labels,
            create_label=create_label,
            update_label=update_label,
            delete_label=delete_label,
            get_labeling_rules=get_labeling_rules,
            create_labeling_rule=create_labeling_rule,
            update_labeling_rule=update_labeling_rule,
            delete_labeling_rule=delete_labeling_rule,
            preview_labeling_rule=preview_labeling_rule,
            relabel_transactions=relabel_transactions,
            get_cashflow_summary=get_cashflow_summary,
            get_recurring_movements=get_recurring_movements,
            ignore_recurring_movement=ignore_recurring_movement,
            restore_recurring_movement=restore_recurring_movement,
            get_exchange_rates=get_exchange_rates,
            get_euribor_rates=get_euribor_rates,
            get_instruments=get_instruments,
            get_instrument_info=get_instrument_info,
            search_crypto_assets=search_crypto_assets,
            get_crypto_asset_details=get_crypto_asset_details,
            get_crypto_wallet_addresses=get_crypto_wallet_addresses,
            derive_crypto_addresses=derive_crypto_addresses,
            connect_crypto_wallet=connect_crypto_wallet,
            update_crypto_wallet=update_crypto_wallet,
            delete_crypto_wallet=delete_crypto_wallet,
            fetch_crypto_data=fetch_crypto_data,
            save_commodities=save_commodities,
            get_external_integrations=get_external_integrations,
            connect_external_integration=connect_external_integrations,
            disconnect_external_integration=disconnect_external_integrations,
            list_real_estate=list_real_estate,
            create_real_estate=create_real_estate,
            update_real_estate=update_real_estate,
            delete_real_estate=delete_real_estate,
            calculate_savings=calculate_savings,
            calculate_loan=calculate_loan,
            simulate_loan=simulate_loan,
            calculate_rental=calculate_rental,
            forecast=forecast,
            fetch_financial_data=fetch_financial_data,
        )
        version = resolve_version()
        self._mcp_servers = [
            build_mcp_server(
                mcp_use_cases,
                version,
                writes_enabled,
                self._error_reporter,
                mcp_tool_catalog,
            )
            for writes_enabled in (False, True)
        ]
        read_app, full_app = [build_http_app(s) for s in self._mcp_servers]
        self._asgi_app = McpGateway(
            self._quart_app, read_app, full_app, authorize_mcp_access, MCP_PATH
        )

        self._log.info("Warming up exchange rates...")
        await get_exchange_rates.execute(initial_load=not auto_log)

        self._log.info("Completed.")

    async def _init_user(self, args, user_login: UserLoginImpl) -> bool:
        if args.logged_username and args.logged_password:
            self._log.info("User provided, logging in...")
            try:
                await user_login.execute(
                    LoginRequest(args.logged_username, args.logged_password)
                )
                return True
            except Exception as e:
                self._log.error(f"Failed to login user: {e}")
                raise
        return False

    async def run(self):
        self._log.info(f"Initializing Finanze server on port {self._args.port}...")
        try:
            await self._init()
        except OSError as e:
            if "Port" in str(e):
                self._log.error(f"Initialization failed: {e}")
                return
            else:
                raise
        except Exception as e:
            self._error_reporter.capture_exception(e, tags={"phase": "startup"})
            await self._error_reporter.flush()
            raise

        asyncio.get_running_loop().set_exception_handler(self._handle_loop_exception)

        self._log.info("Starting server...")

        config = uvicorn.Config(
            self._asgi_app,
            host=self._args.host,
            port=self._args.port,
            log_config=None,
            log_level=None,
            access_log=True,
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
        )
        server = uvicorn.Server(config)

        try:
            async with AsyncExitStack() as stack:
                for mcp_server in self._mcp_servers:
                    await stack.enter_async_context(mcp_server.session_manager.run())
                await serve(server)
        except OSError as e:
            self._log.error(f"Could not start server on port {self._args.port}: {e}")
            if e.errno == 48:
                self._log.info(f"Port {self._args.port} is already in use.")
            else:
                raise
        except Exception as e:
            self._log.exception(
                "An unexpected error occurred while running the server."
            )
            self._error_reporter.capture_exception(e, tags={"phase": "runtime"})
            raise
        finally:
            self._log.info("Finanze server shutting down.")
            await self._error_reporter.flush()
            await self._close_financial_entity_fetchers()
            await self._stop_local_models()
            await self._stop_agent_runtimes()
            if self._db_client and await self._db_client.silent_close():
                self._log.info("Database connection closed.")

    async def _stop_agent_runtimes(self):
        if self._agent_runtime_pool is None:
            return
        try:
            await self._agent_runtime_pool.release_all()
        except Exception:
            self._log.warning("Error stopping agent runtimes", exc_info=True)

    async def _stop_local_models(self):
        if self._local_model_runtime is None:
            return
        try:
            await self._local_model_runtime.stop()
        except Exception:
            self._log.warning("Error stopping local models runtime", exc_info=True)

    async def _close_financial_entity_fetchers(self):
        fetchers = self._financial_entity_fetchers or {}
        for fetcher in fetchers.values():
            close = getattr(fetcher, "close", None)
            if close is None:
                continue
            try:
                await close()
            except Exception:
                self._log.debug("Error closing financial entity fetcher", exc_info=True)

    def _check_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            used = s.connect_ex(("localhost", self._args.port)) == 0
            if used:
                raise OSError(f"Port {self._args.port} is already in use.")
