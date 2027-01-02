from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finanze.app_core import MobileAppCore
    from finanze.app_deferred import DeferredComponents


class LazyComponents:
    def __init__(self, core: "MobileAppCore", deferred: "DeferredComponents"):
        self._core = core
        self._deferred = deferred

    async def initialize(self):
        from finanze.build_config import INCLUDE_CONNECTIONS
        import domain.native_entities
        from domain.export import FileFormat
        from domain.external_integration import ExternalIntegrationId

        if INCLUDE_CONNECTIONS:
            from infrastructure.client.crypto.etherscan.etherscan_client import (
                EtherscanClient,
            )
            from infrastructure.client.crypto.ethplorer.ethplorer_client import (
                EthplorerClient,
            )
            from infrastructure.client.crypto.btb.btb_client import BtbClient
            from infrastructure.client.crypto.zerion.zerion_client import (
                ZerionClient,
            )
            from infrastructure.client.entity.crypto.bitcoin.bitcoin_fetcher import (
                BitcoinFetcher,
            )
            from infrastructure.client.entity.crypto.bsc.bsc_fetcher import BSCFetcher
            from infrastructure.client.entity.crypto.ethereum.ethereum_fetcher import (
                EthereumFetcher,
            )
            from infrastructure.client.entity.crypto.litecoin.litecoin_fetcher import (
                LitecoinFetcher,
            )
            from infrastructure.client.entity.crypto.tron.tron_fetcher import (
                TronFetcher,
            )
            from infrastructure.client.entity.crypto.btb.btb_fetcher import BtbFetcher
            from infrastructure.client.entity.crypto.zerion.zerion_fetcher import (
                ZerionFetcher,
            )
            from infrastructure.client.entity.financial.cajamar.cajamar_fetcher import (
                CajamarFetcher,
            )
            from infrastructure.client.entity.financial.degiro.degiro_fetcher import (
                DegiroFetcher,
            )
            from infrastructure.client.entity.financial.f24.f24_fetcher import (
                F24Fetcher,
            )
            from infrastructure.client.entity.financial.indexa_capital.indexa_capital_fetcher import (
                IndexaCapitalFetcher,
            )
            from infrastructure.client.entity.financial.myinvestor import (
                MyInvestorScraper,
            )
            from infrastructure.client.entity.financial.sego.sego_fetcher import (
                SegoFetcher,
            )
            from infrastructure.client.entity.financial.urbanitae.urbanitae_fetcher import (
                UrbanitaeFetcher,
            )
            from infrastructure.client.entity.financial.unicaja.unicaja_fetcher import (
                UnicajaFetcher,
            )
            from infrastructure.client.entity.financial.tr.trade_republic_fetcher import (
                TradeRepublicFetcher,
            )
            from infrastructure.client.entity.financial.ing.ing_fetcher import (
                INGFetcher,
            )
            from infrastructure.client.entity.financial.mintos.mintos_fetcher import (
                MintosFetcher,
            )
            from infrastructure.client.entity.financial.ibkr.ibkr_fetcher import (
                IBKRFetcher,
            )
            from infrastructure.client.entity.financial.b100.b100_fetcher import (
                B100Fetcher,
            )
            from infrastructure.client.entity.financial.crescenta.crescenta_fetcher import (
                CrescentaFetcher,
            )
            from infrastructure.client.entity.financial.trading212.trading212_fetcher import (
                Trading212Fetcher,
            )
            from infrastructure.client.entity.financial.wecity.wecity_fetcher import (
                WecityFetcher,
            )
            from finanze.infrastructure.client.entity.exchange.binance.binance_fetcher import (
                BinanceFetcher,
            )
            from finanze.infrastructure.client.entity.exchange.kraken.kraken_fetcher import (
                KrakenFetcher,
            )
            from infrastructure.client.entity.exchange.polymarket.polymarket_fetcher import (
                PolymarketFetcher,
            )
            from infrastructure.client.financial.enablebanking.enablebanking_client import (
                EnableBankingClient,
            )
            from infrastructure.client.entity.financial.psd2.enablebanking_fetcher import (
                EnableBankingFetcher,
            )
        from infrastructure.crypto.public_key_derivation_adapter import (
            PublicKeyDerivationAdapter,
        )
        from application.use_cases.derive_crypto_addresses import (
            DeriveCryptoAddressesImpl,
        )
        from infrastructure.table.csv_file_table_adapter import CSVFileTableAdapter
        from infrastructure.table.html_file_table_adapter import HTMLFileTableAdapter
        from infrastructure.table.pdf_file_table_adapter import PDFFileTableAdapter
        from infrastructure.table.table_rw_dispatcher import TableRWDispatcher
        from infrastructure.table.xlsx_file_table_adapter import XLSXFileTableAdapter
        from infrastructure.ai.ai_task_runner import AITaskRunner
        from infrastructure.ai_exposure.ai_instrument_exposure_suggester import (
            AIInstrumentExposureSuggester,
        )
        from infrastructure.ai_import.ai_import_extractor_adapter import (
            AIImportExtractorAdapter,
        )
        from infrastructure.ai_import.import_document import ImportDocumentReader
        from infrastructure.ai_import.capacitor_pdf_page_renderer import (
            CapacitorPdfPageRenderer,
        )
        from infrastructure.templating.templated_data_generator import (
            TemplatedDataGenerator,
        )
        from infrastructure.templating.templated_data_parser import TemplateDataParser
        from infrastructure.file_storage.mobile_file_storage import MobileFileStorage
        from infrastructure.cloud.backup.capacitor_backup_processor import (
            CapacitorBackupProcessorAdapter,
        )
        from infrastructure.config.capacitor_legacy_config_backup_importer import (
            CapacitorLegacyConfigBackupImporter,
        )
        from infrastructure.repository.historic.historic_repository import (
            HistoricSQLRepository as HistoricRepository,
        )
        from infrastructure.repository.alternatives.alternative_valuation_repository import (
            AlternativeValuationRepository,
        )
        from application.use_cases.alternative_valuation_common import (
            AlternativeValuationLedger,
        )
        from infrastructure.repository.crypto.crypto_asset_repository import (
            CryptoAssetRegistryRepository,
        )
        from infrastructure.repository.templates.template_repository import (
            TemplateRepository,
        )
        from infrastructure.client.interests.ecb_client import ECBClient
        from infrastructure.client.benchmark.benchmark_dataset_client import (
            BenchmarkDatasetClient,
        )
        from infrastructure.client.benchmark.benchmark_data_adapter import (
            BenchmarkDataAdapter,
        )
        from infrastructure.client.dataset.mobile_static_dataset_store import (
            MobileStaticDatasetStore,
        )
        from infrastructure.client.ai.openai.openai_client import OpenAIClient
        from infrastructure.client.ai.anthropic.anthropic_client import (
            AnthropicClient,
        )
        from infrastructure.client.ai.chatgpt.chatgpt_client import ChatGPTClient
        from infrastructure.client.ai.chatgpt.chatgpt_oauth import ChatGPTOAuth
        from infrastructure.repository.host_identity.host_identity_repository import (
            HostIdentityRepository,
        )
        from infrastructure.client.ai.openai_compatible.openai_compatible_client import (
            OpenAICompatibleClient,
        )
        from infrastructure.client.ai.openrouter.openrouter_client import (
            OpenRouterClient,
        )
        from infrastructure.client.ai.ai_model_presets import AI_MODEL_PRESETS
        from infrastructure.labeling.ai_labeling_presets import (
            LABELING_BATCH_SIZES,
            LABELING_PRESETS,
        )
        from infrastructure.labeling.ai_labeling_provider import AILabelingProvider
        from infrastructure.labeling.transaction_labeler_adapter import (
            TransactionLabelerAdapter,
        )
        from infrastructure.repository.labeling.transaction_label_repository import (
            TransactionLabelRepository,
        )
        from infrastructure.repository.labeling.label_repository import (
            LabelRepository,
        )
        from infrastructure.repository.labeling.labeling_rule_repository import (
            LabelingRuleRepository,
        )
        from infrastructure.repository.cashflow.ignored_recurring_movement_repository import (
            IgnoredRecurringMovementRepository,
        )
        from application.use_cases.get_labels import GetLabelsImpl
        from application.use_cases.get_labeling_rules import GetLabelingRulesImpl
        from application.use_cases.get_cashflow_summary import (
            GetCashflowSummaryImpl,
        )
        from application.use_cases.get_recurring_movements import (
            GetRecurringMovementsImpl,
        )
        from application.use_cases.create_label import CreateLabelImpl
        from application.use_cases.update_label import UpdateLabelImpl
        from application.use_cases.delete_label import DeleteLabelImpl
        from application.use_cases.create_labeling_rule import (
            CreateLabelingRuleImpl,
        )
        from application.use_cases.update_labeling_rule import (
            UpdateLabelingRuleImpl,
        )
        from application.use_cases.delete_labeling_rule import (
            DeleteLabelingRuleImpl,
        )
        from application.use_cases.preview_labeling_rule import (
            PreviewLabelingRuleImpl,
        )
        from application.use_cases.relabel_transactions import (
            RelabelTransactionsImpl,
        )
        from application.use_cases.update_transaction_labels import (
            UpdateTransactionLabelsImpl,
        )
        from application.use_cases.get_ai_providers import GetAIProvidersImpl
        from application.use_cases.get_ai_models import GetAIModelsImpl
        from application.use_cases.validate_ai_model import ValidateAIModelImpl
        from application.use_cases.get_ai_server_info import GetAIServerInfoImpl
        from application.use_cases.ignore_recurring_movement import (
            IgnoreRecurringMovementImpl,
        )
        from application.use_cases.restore_recurring_movement import (
            RestoreRecurringMovementImpl,
        )

        if INCLUDE_CONNECTIONS:
            from infrastructure.repository.keychain.public_keychain_repository import (
                PublicKeychainRepository,
            )
            from infrastructure.client.keychain.public_keychain_client import (
                PublicKeychainClient,
            )
            from infrastructure.keychain.public_keychain_adapter import (
                PublicKeychainAdapter,
            )
            from infrastructure.repository.sessions.sessions_repository import (
                SessionsRepository,
            )
            from application.use_cases.add_entity_credentials import (
                AddEntityCredentialsImpl,
            )
            from application.use_cases.connect_crypto_wallet import (
                ConnectCryptoWalletImpl,
            )
            from application.use_cases.fetch_crypto_data import FetchCryptoDataImpl
            from application.use_cases.fetch_financial_data import (
                FetchFinancialDataImpl,
            )
            from application.use_cases.fetch_external_financial_data import (
                FetchExternalFinancialDataImpl,
            )
            from application.use_cases.get_market_forecast_closed_positions import (
                GetMarketForecastClosedPositionsImpl,
            )
            from application.use_cases.get_market_forecast_pnl import (
                GetMarketForecastPnlImpl,
            )
            from application.use_cases.disconnect_entity import DisconnectEntityImpl
            from application.use_cases.cancel_entity_login import (
                CancelEntityLoginImpl,
            )
            from application.use_cases.connect_external_entity import (
                ConnectExternalEntityImpl,
            )
            from application.use_cases.complete_external_entity_connection import (
                CompleteExternalEntityConnectionImpl,
            )
            from application.use_cases.delete_external_entity import (
                DeleteExternalEntityImpl,
            )
            from application.use_cases.get_available_external_entities import (
                GetAvailableExternalEntitiesImpl,
            )
        from application.use_cases.export_file import ExportFileImpl
        from application.use_cases.import_file import ImportFileImpl
        from application.use_cases.import_backup import ImportBackupImpl
        from application.use_cases.upload_backup import UploadBackupImpl
        from application.use_cases.update_settings import UpdateSettingsImpl
        from application.use_cases.update_crypto_wallet import (
            UpdateCryptoWalletConnectionImpl,
        )
        from application.use_cases.delete_crypto_wallet import (
            DeleteCryptoWalletConnectionImpl,
        )
        from application.use_cases.get_crypto_wallet_addresses import (
            GetCryptoWalletAddressesImpl,
        )
        from application.use_cases.save_commodities import SaveCommoditiesImpl
        from application.use_cases.connect_external_integration import (
            ConnectExternalIntegrationImpl,
        )
        from application.use_cases.complete_external_integration_connection import (
            CompleteExternalIntegrationConnectionImpl,
        )
        from application.use_cases.disconnect_external_integration import (
            DisconnectExternalIntegrationImpl,
        )
        from application.use_cases.save_periodic_flow import SavePeriodicFlowImpl
        from application.use_cases.update_periodic_flow import UpdatePeriodicFlowImpl
        from application.use_cases.delete_periodic_flow import DeletePeriodicFlowImpl
        from application.use_cases.save_pending_flow import SavePendingFlowImpl
        from application.use_cases.update_pending_flow import UpdatePendingFlowImpl
        from application.use_cases.delete_pending_flow import DeletePendingFlowImpl
        from application.use_cases.settle_pending_flow import SettlePendingFlowImpl
        from application.use_cases.create_real_estate import CreateRealEstateImpl
        from application.use_cases.update_real_estate import UpdateRealEstateImpl
        from application.use_cases.delete_real_estate import DeleteRealEstateImpl
        from application.use_cases.calculate_loan import CalculateLoanImpl
        from application.use_cases.calculate_rental import CalculateRentalImpl
        from application.use_cases.calculate_savings import CalculateSavingsImpl
        from application.use_cases.simulate_loan import SimulateLoanImpl
        from infrastructure.calculations.loan_simulator import LoanSimulator
        from application.use_cases.get_goals import GetGoalsImpl
        from application.use_cases.create_goal import CreateGoalImpl
        from application.use_cases.update_goal import UpdateGoalImpl
        from application.use_cases.delete_goal import DeleteGoalImpl
        from infrastructure.repository.goals.goal_repository import GoalRepository
        from infrastructure.repository.instrument.instrument_repository import (
            InstrumentRepository,
        )
        from infrastructure.repository.instrument.stock_identity_repository import (
            StockIdentityRepository,
        )
        from application.use_cases.get_portfolio_exposure import (
            GetPortfolioExposureImpl,
        )
        from application.use_cases.set_instrument_exposure import (
            SetInstrumentExposureImpl,
        )
        from application.use_cases.suggest_instrument_exposure import (
            SuggestInstrumentExposureImpl,
        )
        from application.use_cases.get_saved_calculations import (
            GetSavedCalculationsImpl,
        )
        from application.use_cases.create_saved_calculation import (
            CreateSavedCalculationImpl,
        )
        from application.use_cases.update_saved_calculation import (
            UpdateSavedCalculationImpl,
        )
        from application.use_cases.delete_saved_calculation import (
            DeleteSavedCalculationImpl,
        )
        from infrastructure.repository.saved_calculations.saved_calculation_repository import (
            SavedCalculationRepository,
        )
        from infrastructure.repository.tracked_updates.tracked_updates_repository import (
            TrackedUpdatesRepository,
        )
        from application.use_cases.get_benchmark_history import (
            GetBenchmarkHistoryImpl,
        )
        from application.use_cases.get_euribor_rates import GetEuriborRatesImpl
        from application.use_cases.forecast import ForecastImpl
        from application.use_cases.update_contributions import UpdateContributionsImpl
        from application.use_cases.update_position import UpdatePositionImpl
        from application.use_cases.manual_account_balance import (
            ManualAccountBalanceUpdater,
        )
        from application.use_cases.manual_position_snapshot import (
            ManualPositionSnapshotWriter,
        )
        from application.use_cases.manual_historic_common import ManualHistoricWriter
        from application.use_cases.manual_deposit_common import ManualDepositLedger
        from application.use_cases.manual_holdings_common import ManualHoldingLedger
        from application.use_cases.trade_manual_position import (
            TradeManualPositionImpl,
        )
        from application.use_cases.get_manual_holding_lots import (
            GetManualHoldingLotsImpl,
        )
        from application.use_cases.complete_manual_history import (
            CompleteManualHistoryImpl,
        )
        from application.use_cases.get_manual_holding_transactions import (
            GetManualHoldingTransactionsImpl,
        )
        from application.use_cases.find_manual_dividends import (
            FindManualDividendsImpl,
        )
        from application.use_cases.record_manual_dividends import (
            RecordManualDividendsImpl,
        )
        from application.use_cases.discard_manual_dividend import (
            DiscardManualDividendImpl,
        )
        from application.use_cases.find_manual_splits import FindManualSplitsImpl
        from application.use_cases.apply_manual_split import ApplyManualSplitImpl
        from application.use_cases.discard_manual_split import DiscardManualSplitImpl
        from infrastructure.client.depositary_receipt.depositary_receipt_dataset_client import (
            DepositaryReceiptDatasetClient,
        )
        from infrastructure.tax.bundled_dividend_withholding_rules import (
            BundledDividendWithholdingRules,
        )
        from infrastructure.repository.suggestion.discarded_suggestion_repository import (
            DiscardedSuggestionRepository,
        )
        from infrastructure.repository.gains_timeline.gains_timeline_repository import (
            GainsTimelineSQLRepository,
        )
        from infrastructure.repository.instrument_history.instrument_price_history_repository import (
            InstrumentPriceHistorySQLRepository,
        )
        from application.use_cases.settle_manual_deposit import (
            SettleManualDepositImpl,
        )
        from application.use_cases.get_manual_deposit_transactions import (
            GetManualDepositTransactionsImpl,
        )
        from infrastructure.repository.networth_timeline.networth_timeline_repository import (
            NetworthTimelineSQLRepository,
        )
        from application.use_cases.add_manual_transaction import (
            AddManualTransactionImpl,
        )
        from application.use_cases.update_manual_transaction import (
            UpdateManualTransactionImpl,
        )
        from application.use_cases.delete_manual_transaction import (
            DeleteManualTransactionImpl,
        )
        from application.use_cases.settle_manual_investment import (
            SettleManualInvestmentImpl,
        )
        from application.use_cases.partial_amortize_manual_investment import (
            PartialAmortizeManualInvestmentImpl,
        )
        from application.use_cases.unsettle_manual_investment import (
            UnsettleManualInvestmentImpl,
        )
        from application.use_cases.delete_manual_historic_entry import (
            DeleteManualHistoricEntryImpl,
        )
        from application.use_cases.save_alternative_valuation import (
            SaveAlternativeValuationImpl,
        )
        from application.use_cases.delete_alternative_valuation import (
            DeleteAlternativeValuationImpl,
        )
        from application.use_cases.get_historic import GetHistoricImpl
        from application.use_cases.get_instruments import GetInstrumentsImpl
        from application.use_cases.get_instrument_info import GetInstrumentInfoImpl
        from application.use_cases.get_instrument_price import GetInstrumentPriceImpl
        from application.use_cases.get_commodity_price import GetCommodityPriceImpl
        from infrastructure.client.rates.metal.metal_history_dataset_client import (
            MetalHistoryDatasetClient,
        )
        from infrastructure.client.instrument.instrument_provider_adapter import (
            InstrumentProviderAdapter,
        )
        from infrastructure.client.rates.crypto.crypto_price_history_adapter import (
            CryptoPriceHistoryAdapter,
        )
        from infrastructure.client.rates.fx.historic_exchange_rate_client import (
            HistoricExchangeRateClient,
        )
        from application.use_cases.search_crypto_assets import SearchCryptoAssetsImpl
        from application.use_cases.get_crypto_asset_details import (
            GetCryptoAssetDetailsImpl,
        )
        from application.use_cases.get_templates import GetTemplatesImpl
        from application.use_cases.create_template import CreateTemplateImpl
        from application.use_cases.update_template import UpdateTemplateImpl
        from application.use_cases.delete_template import DeleteTemplateImpl
        from application.use_cases.get_template_fields import GetTemplateFieldsImpl
        from application.use_cases.suggest_template_fields import (
            SuggestTemplateFieldsImpl,
        )
        from application.use_cases.save_backup_settings import SaveBackupSettingsImpl

        d = self._deferred
        core = self._core
        db_client = core.db_client

        if INCLUDE_CONNECTIONS:
            etherscan_client = EtherscanClient()
            ethplorer_client = EthplorerClient()
            zerion_client = ZerionClient()
            btb_client = BtbClient()

            enablebanking_client = EnableBankingClient()
            polymarket_fetcher = PolymarketFetcher()
            external_entity_fetchers = {
                ExternalIntegrationId.ENABLE_BANKING: EnableBankingFetcher(
                    enablebanking_client
                ),
            }

            crypto_entity_fetchers = {
                domain.native_entities.BITCOIN: BitcoinFetcher(),
                domain.native_entities.ETHEREUM: EthereumFetcher(
                    etherscan_client, ethplorer_client
                ),
                domain.native_entities.LITECOIN: LitecoinFetcher(),
                domain.native_entities.TRON: TronFetcher(),
                domain.native_entities.BSC: BSCFetcher(
                    etherscan_client, ethplorer_client
                ),
                domain.native_entities.ZERION: ZerionFetcher(zerion_client),
                domain.native_entities.BTB_FINANCE: BtbFetcher(btb_client),
            }
            financial_entity_fetchers = {
                domain.native_entities.MY_INVESTOR: MyInvestorScraper(),
                domain.native_entities.TRADE_REPUBLIC: TradeRepublicFetcher(),
                domain.native_entities.URBANITAE: UrbanitaeFetcher(),
                domain.native_entities.WECITY: WecityFetcher(),
                domain.native_entities.SEGO: SegoFetcher(),
                domain.native_entities.MINTOS: MintosFetcher(),
                domain.native_entities.F24: F24Fetcher(),
                domain.native_entities.INDEXA_CAPITAL: IndexaCapitalFetcher(),
                domain.native_entities.ING: INGFetcher(),
                domain.native_entities.CAJAMAR: CajamarFetcher(),
                domain.native_entities.DEGIRO: DegiroFetcher(),
                domain.native_entities.UNICAJA: UnicajaFetcher(use_mobile_client=True),
                domain.native_entities.IBKR: IBKRFetcher(),
                domain.native_entities.B100: B100Fetcher(),
                domain.native_entities.CRESCENTA: CrescentaFetcher(),
                domain.native_entities.TRADING212: Trading212Fetcher(),
                domain.native_entities.BINANCE: BinanceFetcher(),
                domain.native_entities.KRAKEN: KrakenFetcher(),
                domain.native_entities.POLYMARKET: polymarket_fetcher,
            }

        public_key_derivation = PublicKeyDerivationAdapter()
        ai_clients = {
            ExternalIntegrationId.OPENROUTER: OpenRouterClient(),
            ExternalIntegrationId.OPENAI: OpenAIClient(),
            ExternalIntegrationId.OPENAI_COMPATIBLE: OpenAICompatibleClient(),
            ExternalIntegrationId.CHATGPT: ChatGPTClient(
                ChatGPTOAuth(HostIdentityRepository(db_client), None),
                d.ext_int_repo,
            ),
            ExternalIntegrationId.ANTHROPIC: AnthropicClient(),
        }
        external_integrations = {
            ExternalIntegrationId.ETHERSCAN: True,
            ExternalIntegrationId.ETHPLORER: True,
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
        if INCLUDE_CONNECTIONS:
            external_integrations[ExternalIntegrationId.ENABLE_BANKING] = (
                enablebanking_client
            )
            external_integrations[ExternalIntegrationId.ZERION] = zerion_client
            external_integrations[ExternalIntegrationId.BTB_FINANCE] = btb_client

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

        template_gen = TemplatedDataGenerator()
        template_parser = TemplateDataParser()

        file_storage = MobileFileStorage()
        backup_processor = CapacitorBackupProcessorAdapter()

        if INCLUDE_CONNECTIONS:
            public_keychain_data_repo = PublicKeychainRepository(client=db_client)
            public_keychain_fetcher = PublicKeychainClient()
            public_keychain = PublicKeychainAdapter(
                data_port=public_keychain_data_repo,
                fetcher_port=public_keychain_fetcher,
            )
            sessions_repo = SessionsRepository(client=db_client)

        historic_repo = HistoricRepository(client=db_client)
        alternative_valuation_repo = AlternativeValuationRepository(client=db_client)
        networth_timeline_repo = NetworthTimelineSQLRepository(client=db_client)
        alternative_valuation_ledger = AlternativeValuationLedger(
            alternative_valuation_repo, networth_timeline_repo
        )
        crypto_asset_repo = CryptoAssetRegistryRepository(client=db_client)
        temp_repo = TemplateRepository(client=db_client)
        tx_label_repo = TransactionLabelRepository(client=db_client)
        label_repo = LabelRepository(client=db_client)
        labeling_rule_repo = LabelingRuleRepository(client=db_client)
        ignored_recurring_repo = IgnoredRecurringMovementRepository(client=db_client)

        transaction_labeler = TransactionLabelerAdapter(
            transaction_port=d.tx_repo,
            transaction_label_port=tx_label_repo,
            labeling_rule_port=labeling_rule_repo,
            label_port=label_repo,
            config_port=d.settings_repository,
            external_integration_port=d.ext_int_repo,
            providers=external_labeling_providers,
            transaction_handler_port=d.tx_handler,
        )

        if INCLUDE_CONNECTIONS:
            self.add_entity_creds = AddEntityCredentialsImpl(
                financial_entity_fetchers,
                d.creds_repo,
                sessions_repo,
                d.tx_handler,
                public_keychain,
                d.entity_account_repo,
                self._core.ff_client,
            )

            self.fetch_financial = FetchFinancialDataImpl(
                d.position_repo,
                d.auto_repo,
                d.tx_repo,
                historic_repo,
                financial_entity_fetchers,
                d.settings_repository,
                d.creds_repo,
                sessions_repo,
                d.last_fetches_repo,
                crypto_asset_repo,
                d.crypto_info,
                d.tx_handler,
                public_keychain,
                d.entity_account_repo,
                d.loan_calculator,
                d.re_repo,
                self._core.ff_client,
                fetch_pointers_port=d.fetch_pointers_repo,
                transaction_label_port=tx_label_repo,
                transaction_labeler=transaction_labeler,
                stock_identity_port=StockIdentityRepository(client=db_client),
                error_reporter=self._core.error_reporter,
                valuation_ledger=alternative_valuation_ledger,
            )
            self.fetch_crypto = FetchCryptoDataImpl(
                d.position_repo,
                crypto_entity_fetchers,
                d.wallet_repo,
                crypto_asset_repo,
                d.crypto_info,
                d.last_fetches_repo,
                d.ext_int_repo,
                d.tx_handler,
                public_key_derivation,
                TrackedUpdatesRepository(client=db_client),
                d.settings_repository,
                self._core.error_reporter,
            )
            self.conn_crypto = ConnectCryptoWalletImpl(
                d.wallet_repo,
                crypto_entity_fetchers,
                d.ext_int_repo,
                public_key_derivation,
                d.tx_handler,
            )
            self.disconnect_entity = DisconnectEntityImpl(
                d.creds_repo,
                sessions_repo,
                d.tx_handler,
                d.entity_account_repo,
                d.tx_repo,
                d.auto_repo,
                historic_repo,
                d.fetch_pointers_repo,
            )
            self.cancel_entity_login = CancelEntityLoginImpl(financial_entity_fetchers)

            self.conn_external_entity = ConnectExternalEntityImpl(
                d.entity_repo,
                d.ext_ent_repo,
                external_entity_fetchers,
                d.ext_int_repo,
            )
            self.complete_external_entity = CompleteExternalEntityConnectionImpl(
                d.ext_ent_repo,
                external_entity_fetchers,
                d.ext_int_repo,
            )
            self.del_external_entity = DeleteExternalEntityImpl(
                d.ext_ent_repo,
                external_entity_fetchers,
                d.ext_int_repo,
                d.tx_repo,
                d.last_fetches_repo,
                d.tx_handler,
            )
            self.get_external_candidates = GetAvailableExternalEntitiesImpl(
                d.entity_repo,
                d.ext_ent_repo,
                external_entity_fetchers,
                d.ext_int_repo,
            )
            self.fetch_external = FetchExternalFinancialDataImpl(
                d.entity_repo,
                d.ext_ent_repo,
                d.position_repo,
                external_entity_fetchers,
                d.ext_int_repo,
                d.last_fetches_repo,
                d.tx_handler,
                d.tx_repo,
                transaction_labeler,
                d.settings_repository,
                tx_label_repo,
            )

            market_forecast_provider = polymarket_fetcher
            self.get_market_forecast_pnl = GetMarketForecastPnlImpl(
                d.entity_account_repo,
                d.creds_repo,
                market_forecast_provider,
            )
            self.get_market_forecast_closed_positions = (
                GetMarketForecastClosedPositionsImpl(
                    d.entity_account_repo,
                    d.creds_repo,
                    market_forecast_provider,
                )
            )

        self.derive_crypto = DeriveCryptoAddressesImpl(
            public_key_derivation, d.entity_repo
        )

        ai_task_runner = AITaskRunner(d.ext_int_repo, ai_clients)
        ai_document_reader = ImportDocumentReader(
            table_rw_adapter, page_renderer=CapacitorPdfPageRenderer()
        )
        self.import_file = ImportFileImpl(
            d.position_repo,
            d.tx_repo,
            table_rw_adapter,
            d.entity_repo,
            d.virtual_repo,
            temp_repo,
            template_parser,
            d.tx_handler,
            transaction_labeler,
            ai_import_extractor=AIImportExtractorAdapter(
                d.settings_repository, ai_task_runner, ai_document_reader
            ),
            preview_store=d.import_preview_store,
        )
        self.export_file = ExportFileImpl(
            d.position_repo,
            d.auto_repo,
            d.tx_repo,
            historic_repo,
            d.entity_repo,
            temp_repo,
            template_gen,
            table_rw_adapter,
        )

        self.upload_backup = UploadBackupImpl(
            core.db_manager,
            d.backupable_ports,
            backup_processor,
            d.backup_repository,
            d.cloud_register,
            d.cloud_register,
        )
        self.import_backup = ImportBackupImpl(
            core.db_manager,
            d.backupable_ports,
            backup_processor,
            d.backup_repository,
            d.cloud_register,
            d.cloud_register,
            legacy_config_importer=CapacitorLegacyConfigBackupImporter(
                d.settings_repository
            ),
            error_reporter=self._core.error_reporter,
        )

        self.update_settings = UpdateSettingsImpl(d.settings_repository)

        self.up_crypto = UpdateCryptoWalletConnectionImpl(d.wallet_repo)
        self.del_crypto = DeleteCryptoWalletConnectionImpl(
            d.wallet_repo,
            d.position_repo,
            d.tx_handler,
        )
        self.get_wallet_addrs = GetCryptoWalletAddressesImpl(d.wallet_repo)

        self.save_commodities = SaveCommoditiesImpl(
            d.position_repo,
            d.ex_client,
            d.metal_client,
            d.last_fetches_repo,
            d.tx_handler,
        )

        self.conn_integration = ConnectExternalIntegrationImpl(
            d.ext_int_repo, external_integrations
        )
        self.disconn_integration = DisconnectExternalIntegrationImpl(
            d.ext_int_repo, external_integrations
        )
        self.complete_integration = CompleteExternalIntegrationConnectionImpl(
            d.ext_int_repo, external_integrations
        )

        self.save_periodic = SavePeriodicFlowImpl(d.period_repo, label_repo)
        self.up_periodic = UpdatePeriodicFlowImpl(d.period_repo, label_repo)
        self.del_periodic = DeletePeriodicFlowImpl(d.period_repo)
        self.save_pending = SavePendingFlowImpl(d.pending_repo)
        self.up_pending = UpdatePendingFlowImpl(d.pending_repo)
        self.del_pending = DeletePendingFlowImpl(d.pending_repo)

        self.create_re = CreateRealEstateImpl(
            d.re_repo, d.period_repo, d.tx_handler, file_storage
        )
        self.up_re = UpdateRealEstateImpl(
            d.re_repo, d.period_repo, d.tx_handler, file_storage
        )
        self.del_re = DeleteRealEstateImpl(
            d.re_repo, d.period_repo, d.tx_handler, file_storage
        )

        self.calc_loan = CalculateLoanImpl(d.loan_calculator)
        self.simulate_loan = SimulateLoanImpl(LoanSimulator(d.loan_calculator))
        self.calc_rental = CalculateRentalImpl(d.rental_calculator, d.ex_storage)
        self.calc_savings = CalculateSavingsImpl()
        self.get_euribor = GetEuriborRatesImpl(ECBClient())
        # gold and the prices of past days read the same metal files
        metal_history = MetalHistoryDatasetClient(
            store=MobileStaticDatasetStore("metals")
        )
        self.get_benchmark_history = GetBenchmarkHistoryImpl(
            BenchmarkDataAdapter(
                BenchmarkDatasetClient(store=MobileStaticDatasetStore("benchmarks")),
                metal_history,
            )
        )

        goal_repo = GoalRepository(client=db_client)
        self.get_goals = GetGoalsImpl(goal_repo, d.tx_repo, d.entity_repo, d.ex_storage)
        self.create_goal = CreateGoalImpl(goal_repo)
        self.update_goal = UpdateGoalImpl(goal_repo)
        self.delete_goal = DeleteGoalImpl(goal_repo)

        saved_calculation_repo = SavedCalculationRepository(client=db_client)
        self.get_saved_calculations = GetSavedCalculationsImpl(saved_calculation_repo)
        self.create_saved_calculation = CreateSavedCalculationImpl(
            saved_calculation_repo
        )
        self.update_saved_calculation = UpdateSavedCalculationImpl(
            saved_calculation_repo
        )
        self.delete_saved_calculation = DeleteSavedCalculationImpl(
            saved_calculation_repo
        )

        instrument_repo = InstrumentRepository(client=db_client)
        self.get_portfolio_exposure = GetPortfolioExposureImpl(
            instrument_repo, d.position_repo, d.entity_repo, d.ex_storage
        )
        self.set_instrument_exposure = SetInstrumentExposureImpl(
            instrument_repo, d.position_repo
        )
        self.suggest_instrument_exposure = SuggestInstrumentExposureImpl(
            d.position_repo,
            AIInstrumentExposureSuggester(
                d.settings_repository, ai_task_runner, ai_document_reader
            ),
        )

        self.forecast = ForecastImpl(
            d.position_repo,
            d.auto_repo,
            d.period_repo,
            d.pending_repo,
            d.re_repo,
            d.entity_repo,
            d.rental_calculator,
            d.loan_calculator,
            d.ex_storage,
        )

        self.up_contrib = UpdateContributionsImpl(
            d.entity_repo, d.auto_repo, d.virtual_repo, d.tx_handler
        )
        manual_position_snapshot_writer = ManualPositionSnapshotWriter(
            d.position_repo,
            d.manual_repo,
            d.virtual_repo,
            d.re_repo,
            d.loan_calculator,
        )
        manual_account_balance_updater = ManualAccountBalanceUpdater(
            d.position_repo,
            manual_position_snapshot_writer,
            d.ex_client,
        )
        manual_historic_writer = ManualHistoricWriter(
            historic_repo,
            transaction_port=d.tx_repo,
            virtual_import_registry=d.virtual_repo,
            valuation_ledger=alternative_valuation_ledger,
        )
        manual_deposit_ledger = ManualDepositLedger(
            d.tx_repo,
            d.virtual_repo,
            position_port=d.position_repo,
            networth_timeline_port=networth_timeline_repo,
        )
        historic_fx = HistoricExchangeRateClient(store=MobileStaticDatasetStore("fx"))
        manual_holding_ledger = ManualHoldingLedger(
            d.tx_repo,
            GainsTimelineSQLRepository(client=db_client),
            d.virtual_repo,
            d.position_repo,
            instrument_price_history=InstrumentPriceHistorySQLRepository(
                client=db_client
            ),
            networth_timeline_port=networth_timeline_repo,
            historic_exchange_rate_provider=historic_fx,
        )
        self.up_pos = UpdatePositionImpl(
            d.entity_repo,
            d.position_repo,
            crypto_asset_repo,
            d.crypto_info,
            d.tx_handler,
            d.virtual_repo,
            manual_position_snapshot_writer,
            manual_historic_writer,
            manual_deposit_ledger,
            manual_holding_ledger,
            alternative_valuation_repo,
        )
        self.save_alternative_valuation = SaveAlternativeValuationImpl(
            alternative_valuation_repo,
            alternative_valuation_ledger,
            d.position_repo,
            d.virtual_repo,
            manual_position_snapshot_writer,
            d.tx_handler,
        )
        self.delete_alternative_valuation = DeleteAlternativeValuationImpl(
            alternative_valuation_repo,
            alternative_valuation_ledger,
            d.tx_handler,
        )
        self.trade_manual_position = TradeManualPositionImpl(
            manual_holding_ledger, self.up_pos, d.tx_handler
        )
        self.get_manual_holding_lots = GetManualHoldingLotsImpl(manual_holding_ledger)
        self.complete_manual_history = CompleteManualHistoryImpl(
            manual_holding_ledger, self.up_pos, d.tx_handler
        )
        self.get_manual_holding_txs = GetManualHoldingTransactionsImpl(
            d.tx_repo, d.virtual_repo, d.position_repo, manual_holding_ledger
        )
        discarded_suggestion_repo = DiscardedSuggestionRepository(client=db_client)
        holding_events_provider = InstrumentProviderAdapter(
            enabled_clients=["yf", "ee", "tv"]
        )
        self.find_manual_dividends = FindManualDividendsImpl(
            manual_holding_ledger,
            d.tx_repo,
            discarded_suggestion_repo,
            holding_events_provider,
            InstrumentPriceHistorySQLRepository(client=db_client),
            historic_fx,
            BundledDividendWithholdingRules(
                DepositaryReceiptDatasetClient(
                    store=MobileStaticDatasetStore("depositary-receipts")
                )
            ),
            d.settings_repository,
        )
        self.record_manual_dividends = RecordManualDividendsImpl(
            manual_holding_ledger, transaction_labeler, d.tx_handler
        )
        self.discard_manual_dividend = DiscardManualDividendImpl(
            manual_holding_ledger, discarded_suggestion_repo
        )
        self.find_manual_splits = FindManualSplitsImpl(
            manual_holding_ledger,
            d.position_repo,
            discarded_suggestion_repo,
            holding_events_provider,
            InstrumentPriceHistorySQLRepository(client=db_client),
        )
        self.apply_manual_split = ApplyManualSplitImpl(
            manual_holding_ledger,
            self.up_pos,
            d.position_repo,
            d.virtual_repo,
            networth_timeline_repo,
            d.tx_handler,
        )
        self.discard_manual_split = DiscardManualSplitImpl(
            manual_holding_ledger, discarded_suggestion_repo
        )
        self.settle_manual_deposit = SettleManualDepositImpl(
            d.entity_repo,
            d.position_repo,
            d.tx_repo,
            d.virtual_repo,
            manual_position_snapshot_writer,
            d.tx_handler,
            manual_deposit_ledger,
        )
        self.get_manual_deposit_txs = GetManualDepositTransactionsImpl(
            d.position_repo,
            d.virtual_repo,
            manual_deposit_ledger,
        )
        self.settle_pending = SettlePendingFlowImpl(
            d.pending_repo,
            manual_account_balance_updater,
            d.tx_handler,
        )
        self.add_manual_tx = AddManualTransactionImpl(
            d.entity_repo,
            d.tx_repo,
            d.virtual_repo,
            d.tx_handler,
            historic_repo,
            label_repo,
            tx_label_repo,
            transaction_labeler,
            manual_account_balance_updater,
            manual_holding_ledger,
            self.up_pos,
        )
        self.up_manual_tx = UpdateManualTransactionImpl(
            d.entity_repo,
            d.tx_repo,
            d.virtual_repo,
            d.tx_handler,
            label_repo,
            tx_label_repo,
            transaction_labeler,
            manual_holding_ledger,
            self.up_pos,
        )
        self.del_manual_tx = DeleteManualTransactionImpl(
            d.tx_repo,
            d.virtual_repo,
            d.tx_handler,
            manual_holding_ledger,
            self.up_pos,
        )
        self.settle_manual_inv = SettleManualInvestmentImpl(
            d.entity_repo,
            d.position_repo,
            d.tx_repo,
            historic_repo,
            d.virtual_repo,
            manual_position_snapshot_writer,
            d.tx_handler,
            alternative_valuation_ledger,
        )
        self.partial_amortize_manual_inv = PartialAmortizeManualInvestmentImpl(
            d.entity_repo,
            d.position_repo,
            d.tx_repo,
            historic_repo,
            d.virtual_repo,
            manual_position_snapshot_writer,
            d.tx_handler,
            alternative_valuation_ledger,
        )
        self.unsettle_manual_inv = UnsettleManualInvestmentImpl(
            historic_repo,
            d.position_repo,
            d.tx_repo,
            d.virtual_repo,
            manual_position_snapshot_writer,
            d.tx_handler,
            alternative_valuation_ledger,
        )
        self.delete_manual_historic = DeleteManualHistoricEntryImpl(
            historic_repo,
            d.tx_repo,
            d.virtual_repo,
            d.tx_handler,
        )

        self.get_historic = GetHistoricImpl(historic_repo, d.entity_repo)
        self.get_instruments = GetInstrumentsImpl(d.inst_provider)
        self.get_inst_info = GetInstrumentInfoImpl(d.inst_provider)
        # the background worker's gains timeline fills the same price cache, so
        # prices come from the same history providers, justETF included
        self.get_instrument_price = GetInstrumentPriceImpl(
            InstrumentProviderAdapter(enabled_clients=["yf", "finect", "jeh"]),
            InstrumentPriceHistorySQLRepository(client=db_client),
            d.inst_provider,
            historic_fx,
            GainsTimelineSQLRepository(client=db_client),
            CryptoPriceHistoryAdapter(),
        )
        self.get_commodity_price = GetCommodityPriceImpl(
            metal_history,
            historic_fx,
        )
        self.search_crypto = SearchCryptoAssetsImpl(d.crypto_info)
        self.get_crypto_details = GetCryptoAssetDetailsImpl(
            d.crypto_info, d.entity_repo
        )

        self.get_tmpl = GetTemplatesImpl(temp_repo)
        self.create_tmpl = CreateTemplateImpl(temp_repo)
        self.up_tmpl = UpdateTemplateImpl(temp_repo)
        self.del_tmpl = DeleteTemplateImpl(temp_repo)
        self.get_tmpl_fields = GetTemplateFieldsImpl()
        self.suggest_tmpl_fields = SuggestTemplateFieldsImpl(
            table_rw_adapter, template_parser, temp_repo
        )

        self.save_bkp_settings = SaveBackupSettingsImpl(
            d.cloud_register, d.cloud_register
        )

        self.get_labels = GetLabelsImpl(label_repo)
        self.get_labeling_rules = GetLabelingRulesImpl(labeling_rule_repo)
        self.get_cashflow = GetCashflowSummaryImpl(
            d.tx_repo,
            label_repo,
            d.entity_repo,
            d.ex_storage,
            d.period_repo,
            d.auto_repo,
        )
        self.get_recurring = GetRecurringMovementsImpl(
            d.tx_repo,
            label_repo,
            d.entity_repo,
            d.period_repo,
            d.ex_storage,
            ignored_recurring_repo,
        )
        self.create_label = CreateLabelImpl(label_repo)
        self.update_label = UpdateLabelImpl(label_repo)
        self.delete_label = DeleteLabelImpl(
            label_repo, labeling_rule_repo, d.tx_handler
        )
        self.create_labeling_rule = CreateLabelingRuleImpl(
            labeling_rule_repo, label_repo, transaction_labeler, d.tx_handler
        )
        self.update_labeling_rule = UpdateLabelingRuleImpl(
            labeling_rule_repo,
            label_repo,
            tx_label_repo,
            transaction_labeler,
            d.tx_handler,
        )
        self.delete_labeling_rule = DeleteLabelingRuleImpl(
            labeling_rule_repo, tx_label_repo, d.tx_handler
        )
        self.preview_labeling_rule = PreviewLabelingRuleImpl(d.tx_repo)
        self.relabel_transactions = RelabelTransactionsImpl(
            d.tx_repo, tx_label_repo, transaction_labeler, d.tx_handler
        )
        self.update_transaction_labels = UpdateTransactionLabelsImpl(
            d.tx_repo, tx_label_repo, label_repo, transaction_labeler, d.tx_handler
        )
        self.get_ai_providers = GetAIProvidersImpl(
            d.ext_int_repo, ai_clients, AI_MODEL_PRESETS
        )
        self.get_ai_models = GetAIModelsImpl(d.ext_int_repo, ai_clients)
        self.validate_ai_model = ValidateAIModelImpl(d.ext_int_repo, ai_clients)
        self.get_ai_server_info = GetAIServerInfoImpl(d.ext_int_repo, ai_clients)
        self.ignore_recurring_movement = IgnoreRecurringMovementImpl(
            ignored_recurring_repo
        )
        self.restore_recurring_movement = RestoreRecurringMovementImpl(
            ignored_recurring_repo
        )
