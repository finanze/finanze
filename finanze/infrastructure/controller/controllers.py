from domain.use_cases.add_entity_credentials import AddEntityCredentials
from domain.use_cases.add_manual_transaction import AddManualTransaction
from domain.use_cases.cancel_entity_login import CancelEntityLogin
from domain.use_cases.calculate_loan import CalculateLoan
from domain.use_cases.calculate_rental import CalculateRental
from domain.use_cases.calculate_savings import CalculateSavings
from domain.use_cases.change_user_password import ChangeUserPassword
from domain.use_cases.change_username import ChangeUsername
from domain.use_cases.complete_external_entity_connection import (
    CompleteExternalEntityConnection,
)
from domain.use_cases.complete_external_integration_connection import (
    CompleteExternalIntegrationConnection,
)
from domain.use_cases.connect_crypto_wallet import ConnectCryptoWallet
from domain.use_cases.connect_external_entity import ConnectExternalEntity
from domain.use_cases.connect_external_integration import ConnectExternalIntegration
from domain.use_cases.create_real_estate import CreateRealEstate
from domain.use_cases.create_template import CreateTemplate
from domain.use_cases.delete_crypto_wallet import DeleteCryptoWalletConnection
from domain.use_cases.get_crypto_wallet_addresses import GetCryptoWalletAddresses
from domain.use_cases.delete_external_entity import DeleteExternalEntity
from domain.use_cases.delete_manual_transaction import DeleteManualTransaction
from domain.use_cases.derive_crypto_addresses import DeriveCryptoAddresses
from domain.use_cases.delete_periodic_flow import DeletePeriodicFlow
from domain.use_cases.delete_real_estate import DeleteRealEstate
from domain.use_cases.delete_template import DeleteTemplate
from domain.use_cases.disconnect_entity import DisconnectEntity
from domain.use_cases.disconnect_external_integration import (
    DisconnectExternalIntegration,
)
from domain.use_cases.poll_external_integration_connection import (
    PollExternalIntegrationConnection,
)
from domain.use_cases.export_file import ExportFile
from domain.use_cases.export_sheets import ExportSheets
from domain.use_cases.fetch_crypto_data import FetchCryptoData
from domain.use_cases.fetch_external_financial_data import FetchExternalFinancialData
from domain.use_cases.fetch_financial_data import FetchFinancialData
from domain.use_cases.forecast import Forecast
from domain.use_cases.forward_integration_oauth_callback import (
    ForwardIntegrationOAuthCallback,
)
from domain.use_cases.get_available_entities import GetAvailableEntities
from domain.use_cases.get_available_external_entities import (
    GetAvailableExternalEntities,
)
from domain.use_cases.get_backup_settings import GetBackupSettings
from domain.use_cases.get_backups import GetBackups
from domain.use_cases.get_cloud_auth import GetCloudAuth
from domain.use_cases.get_contributions import GetContributions
from domain.use_cases.get_crypto_asset_details import GetCryptoAssetDetails
from domain.use_cases.get_benchmark_history import GetBenchmarkHistory
from domain.use_cases.get_euribor_rates import GetEuriborRates
from domain.use_cases.get_exchange_rates import GetExchangeRates
from domain.use_cases.get_external_integrations import GetExternalIntegrations
from domain.use_cases.get_historic import GetHistoric
from domain.use_cases.get_gains_timeline import GetGainsTimeline
from domain.use_cases.get_networth_timeline import GetNetworthTimeline
from domain.use_cases.get_mcp_config import GetMcpConfig
from domain.use_cases.update_mcp_config import UpdateMcpConfig
from domain.use_cases.regenerate_mcp_token import RegenerateMcpToken
from domain.use_cases.get_instrument_info import GetInstrumentInfo
from domain.use_cases.get_instrument_price import GetInstrumentPrice
from domain.use_cases.get_portfolio_exposure import GetPortfolioExposure
from domain.use_cases.get_commodity_price import GetCommodityPrice
from domain.use_cases.get_instruments import GetInstruments
from domain.use_cases.get_money_events import GetMoneyEvents
from domain.use_cases.partial_amortize_manual_investment import (
    PartialAmortizeManualInvestment,
)
from domain.use_cases.get_manual_deposit_transactions import (
    GetManualDepositTransactions,
)
from domain.use_cases.settle_manual_deposit import SettleManualDeposit
from domain.use_cases.trade_manual_position import TradeManualPosition
from domain.use_cases.get_manual_holding_lots import GetManualHoldingLots
from domain.use_cases.complete_manual_history import CompleteManualHistory
from domain.use_cases.apply_manual_split import ApplyManualSplit
from domain.use_cases.discard_manual_dividend import DiscardManualDividend
from domain.use_cases.discard_manual_split import DiscardManualSplit
from domain.use_cases.find_manual_dividends import FindManualDividends
from domain.use_cases.find_manual_splits import FindManualSplits
from domain.use_cases.record_manual_dividends import RecordManualDividends
from domain.use_cases.get_manual_holding_transactions import (
    GetManualHoldingTransactions,
)
from domain.use_cases.settle_manual_investment import SettleManualInvestment
from domain.use_cases.unsettle_manual_investment import (
    UnsettleManualInvestment,
)
from domain.use_cases.delete_alternative_valuation import DeleteAlternativeValuation
from domain.use_cases.delete_manual_historic_entry import DeleteManualHistoricEntry
from domain.use_cases.save_alternative_valuation import SaveAlternativeValuation
from domain.use_cases.query_pending_flows import QueryPendingFlows
from domain.use_cases.get_market_forecast_closed_positions import (
    GetMarketForecastClosedPositions,
)
from domain.use_cases.get_market_forecast_pnl import GetMarketForecastPnl
from domain.use_cases.get_periodic_flows import GetPeriodicFlows
from domain.use_cases.get_position import GetPosition
from domain.use_cases.get_settings import GetSettings
from domain.use_cases.get_telemetry_consent import GetTelemetryConsent
from domain.use_cases.get_status import GetStatus
from domain.use_cases.get_template_fields import GetTemplateFields
from domain.use_cases.get_templates import GetTemplates
from domain.use_cases.get_transactions import GetTransactions
from domain.use_cases.handle_cloud_auth import HandleCloudAuth
from domain.use_cases.import_backup import ImportBackup
from domain.use_cases.import_file import ImportFile
from domain.use_cases.import_sheets import ImportSheets
from domain.use_cases.list_real_estate import ListRealEstate
from domain.use_cases.register_user import RegisterUser
from domain.use_cases.save_backup_settings import SaveBackupSettings
from domain.use_cases.save_commodities import SaveCommodities
from domain.use_cases.save_pending_flow import SavePendingFlow
from domain.use_cases.update_pending_flow import UpdatePendingFlow
from domain.use_cases.delete_pending_flow import DeletePendingFlow
from domain.use_cases.settle_pending_flow import SettlePendingFlow
from domain.use_cases.save_periodic_flow import SavePeriodicFlow
from domain.use_cases.search_crypto_assets import SearchCryptoAssets
from domain.use_cases.simulate_loan import SimulateLoan
from domain.use_cases.suggest_template_fields import SuggestTemplateFields
from domain.use_cases.update_contributions import UpdateContributions
from domain.use_cases.update_crypto_wallet import UpdateCryptoWalletConnection
from domain.use_cases.update_manual_transaction import UpdateManualTransaction
from domain.use_cases.update_periodic_flow import UpdatePeriodicFlow
from domain.use_cases.update_position import UpdatePosition
from domain.use_cases.update_real_estate import UpdateRealEstate
from domain.use_cases.update_settings import UpdateSettings
from domain.use_cases.update_telemetry_consent import UpdateTelemetryConsent
from domain.use_cases.update_template import UpdateTemplate
from domain.use_cases.set_instrument_exposure import SetInstrumentExposure
from domain.use_cases.suggest_instrument_exposure import SuggestInstrumentExposure
from domain.use_cases.update_instrument_profiles import UpdateInstrumentProfiles
from domain.use_cases.update_tracked_quotes import UpdateTrackedQuotes
from domain.use_cases.update_tracked_loans import UpdateTrackedLoans
from domain.use_cases.upload_backup import UploadBackup
from domain.use_cases.user_login import UserLogin
from domain.use_cases.user_logout import UserLogout
from domain.use_cases.create_goal import CreateGoal
from domain.use_cases.create_saved_calculation import CreateSavedCalculation
from domain.use_cases.create_label import CreateLabel
from domain.use_cases.create_labeling_rule import CreateLabelingRule
from domain.use_cases.delete_goal import DeleteGoal
from domain.use_cases.delete_saved_calculation import DeleteSavedCalculation
from domain.use_cases.delete_label import DeleteLabel
from domain.use_cases.delete_labeling_rule import DeleteLabelingRule
from domain.use_cases.get_ai_providers import GetAIProviders
from domain.use_cases.get_ai_models import GetAIModels
from domain.use_cases.get_local_models import GetLocalModels
from domain.use_cases.download_local_model import DownloadLocalModel
from domain.use_cases.delete_local_model import DeleteLocalModel
from domain.use_cases.list_hugging_face_quants import ListHuggingFaceQuants
from domain.use_cases.import_local_model import ImportLocalModel
from domain.use_cases.get_goals import GetGoals
from domain.use_cases.get_saved_calculations import GetSavedCalculations
from domain.use_cases.get_labeling_rules import GetLabelingRules
from domain.use_cases.get_labels import GetLabels
from domain.use_cases.preview_labeling_rule import PreviewLabelingRule
from domain.use_cases.relabel_transactions import RelabelTransactions
from domain.use_cases.update_goal import UpdateGoal
from domain.use_cases.update_saved_calculation import UpdateSavedCalculation
from domain.use_cases.update_label import UpdateLabel
from domain.use_cases.update_labeling_rule import UpdateLabelingRule
from domain.use_cases.update_transaction_labels import UpdateTransactionLabels
from domain.use_cases.validate_ai_model import ValidateAIModel
from domain.use_cases.get_ai_server_info import GetAIServerInfo
from domain.use_cases.get_cashflow_summary import GetCashflowSummary
from domain.use_cases.get_recurring_movements import GetRecurringMovements
from domain.use_cases.ignore_recurring_movement import IgnoreRecurringMovement
from domain.use_cases.restore_recurring_movement import RestoreRecurringMovement
from infrastructure.controller.config import QuartApp
from infrastructure.controller.routes.cashflow_summary import cashflow_summary
from infrastructure.controller.routes.recurring_movements import recurring_movements
from infrastructure.controller.routes.ignore_recurring_movement import (
    ignore_recurring_movement,
)
from infrastructure.controller.routes.restore_recurring_movement import (
    restore_recurring_movement,
)
from infrastructure.controller.routes.create_goal import create_goal
from infrastructure.controller.routes.create_saved_calculation import (
    create_saved_calculation,
)
from infrastructure.controller.routes.create_label import create_label
from infrastructure.controller.routes.create_labeling_rule import create_labeling_rule
from infrastructure.controller.routes.delete_goal import delete_goal
from infrastructure.controller.routes.delete_saved_calculation import (
    delete_saved_calculation,
)
from infrastructure.controller.routes.delete_label import delete_label
from infrastructure.controller.routes.delete_labeling_rule import delete_labeling_rule
from infrastructure.controller.routes.get_ai_providers import get_ai_providers
from infrastructure.controller.routes.get_ai_models import get_ai_models
from infrastructure.controller.routes.get_local_models import get_local_models
from infrastructure.controller.routes.download_local_model import (
    download_local_model,
)
from infrastructure.controller.routes.delete_local_model import delete_local_model
from infrastructure.controller.routes.list_hugging_face_quants import (
    list_hugging_face_quants,
)
from infrastructure.controller.routes.import_local_model import import_local_model
from infrastructure.controller.routes.get_goals import get_goals
from infrastructure.controller.routes.get_saved_calculations import (
    get_saved_calculations,
)
from infrastructure.controller.routes.get_labeling_rules import get_labeling_rules
from infrastructure.controller.routes.get_labels import get_labels
from infrastructure.controller.routes.preview_labeling_rule import (
    preview_labeling_rule,
)
from infrastructure.controller.routes.relabel_transactions import relabel_transactions
from infrastructure.controller.routes.update_goal import update_goal
from infrastructure.controller.routes.update_saved_calculation import (
    update_saved_calculation,
)
from infrastructure.controller.routes.update_label import update_label
from infrastructure.controller.routes.update_labeling_rule import update_labeling_rule
from infrastructure.controller.routes.update_transaction_labels import (
    update_transaction_labels,
)
from infrastructure.controller.routes.validate_ai_model import validate_ai_model
from infrastructure.controller.routes.get_ai_server_info import get_ai_server_info
from infrastructure.controller.routes.add_entity_login import add_entity_login
from infrastructure.controller.routes.add_manual_transaction import (
    add_manual_transaction,
)
from infrastructure.controller.routes.cancel_entity_login import cancel_entity_login
from infrastructure.controller.routes.calculate_loan import calculate_loan
from infrastructure.controller.routes.calculate_rental import calculate_rental
from infrastructure.controller.routes.calculate_savings import calculate_savings
from infrastructure.controller.routes.change_user_password import change_user_password
from infrastructure.controller.routes.change_username import change_username
from infrastructure.controller.routes.complete_external_entity_connection import (
    complete_external_entity_connection,
)
from infrastructure.controller.routes.complete_external_integration_connection import (
    complete_external_integration_connection,
)
from infrastructure.controller.routes.connect_crypto_wallet import connect_crypto_wallet
from infrastructure.controller.routes.connect_external_entity import (
    connect_external_entity,
)
from infrastructure.controller.routes.connect_external_integration import (
    connect_external_integration,
)
from infrastructure.controller.routes.contributions import contributions
from infrastructure.controller.routes.forward_integration_oauth_callback import (
    forward_integration_oauth_callback,
)
from infrastructure.controller.routes.create_real_estate import create_real_estate
from infrastructure.controller.routes.create_template import create_template
from infrastructure.controller.routes.delete_crypto_wallet import delete_crypto_wallet
from infrastructure.controller.routes.get_crypto_wallet_addresses import (
    get_crypto_wallet_addresses,
)
from infrastructure.controller.routes.delete_external_entity import (
    delete_external_entity,
)
from infrastructure.controller.routes.delete_manual_transaction import (
    delete_manual_transaction,
)
from infrastructure.controller.routes.get_manual_deposit_transactions import (
    get_manual_deposit_transactions,
)
from infrastructure.controller.routes.settle_manual_deposit import (
    settle_manual_deposit,
)
from infrastructure.controller.routes.apply_manual_split import apply_manual_split
from infrastructure.controller.routes.discard_manual_dividend import (
    discard_manual_dividend,
)
from infrastructure.controller.routes.discard_manual_split import discard_manual_split
from infrastructure.controller.routes.find_manual_dividends import (
    find_manual_dividends,
)
from infrastructure.controller.routes.find_manual_splits import find_manual_splits
from infrastructure.controller.routes.record_manual_dividends import (
    record_manual_dividends,
)
from infrastructure.controller.routes.manual_holdings import (
    complete_manual_history,
    get_manual_holding_lots,
    get_manual_holding_transactions,
    trade_manual_position,
)
from infrastructure.controller.routes.delete_alternative_valuation import (
    delete_alternative_valuation,
)
from infrastructure.controller.routes.save_alternative_valuation import (
    save_alternative_valuation,
)
from infrastructure.controller.routes.settle_manual_investment import (
    settle_manual_investment,
)
from infrastructure.controller.routes.partial_amortize_manual_investment import (
    partial_amortize_manual_investment,
)
from infrastructure.controller.routes.unsettle_manual_investment import (
    unsettle_manual_investment,
)
from infrastructure.controller.routes.delete_manual_historic_entry import (
    delete_manual_historic_entry,
)
from infrastructure.controller.routes.delete_periodic_flow import delete_periodic_flow
from infrastructure.controller.routes.derive_crypto_addresses import (
    derive_crypto_addresses,
)
from infrastructure.controller.routes.delete_real_estate import delete_real_estate
from infrastructure.controller.routes.delete_template import delete_template
from infrastructure.controller.routes.disconnect_entity import disconnect_entity
from infrastructure.controller.routes.disconnect_external_integration import (
    disconnect_external_integration,
)
from infrastructure.controller.routes.exchange_rates import exchange_rates
from infrastructure.controller.routes.benchmark_history import benchmark_history
from infrastructure.controller.routes.get_euribor_rates import get_euribor_rates
from infrastructure.controller.routes.export_file import export_file
from infrastructure.controller.routes.export_sheets import export_sheets
from infrastructure.controller.routes.fetch_crypto_data import fetch_crypto_data
from infrastructure.controller.routes.fetch_external_financial_data import (
    fetch_external_financial_data,
)
from infrastructure.controller.routes.fetch_financial_data import fetch_financial_data
from infrastructure.controller.routes.forecast import forecast
from infrastructure.controller.routes.get_available_external_entities import (
    get_available_external_entities,
)
from infrastructure.controller.routes.get_crypto_asset_details import (
    get_crypto_asset_details,
)
from infrastructure.controller.routes.get_available_sources import get_available_sources
from infrastructure.controller.routes.get_backup_settings import get_backup_settings
from infrastructure.controller.routes.get_backups import get_backups
from infrastructure.controller.routes.get_cloud_auth import get_cloud_auth
from infrastructure.controller.routes.get_external_integrations import (
    get_external_integrations,
)
from infrastructure.controller.routes.get_money_events import get_money_events
from infrastructure.controller.routes.get_pending_flows import get_pending_flows
from infrastructure.controller.routes.get_periodic_flows import get_periodic_flows
from infrastructure.controller.routes.get_settings import get_settings
from infrastructure.controller.routes.get_telemetry_consent import (
    get_telemetry_consent,
)
from infrastructure.controller.routes.get_status import status
from infrastructure.controller.routes.get_template_fields_route import (
    get_template_fields,
)
from infrastructure.controller.routes.get_templates import get_templates
from infrastructure.controller.routes.handle_cloud_auth import handle_cloud_auth
from infrastructure.controller.routes.historic import get_historic
from infrastructure.controller.routes.gains_timeline import gains_timeline
from infrastructure.controller.routes.networth_timeline import networth_timeline
from infrastructure.controller.routes.get_mcp_config import get_mcp_config
from infrastructure.mcp.tool_catalog import McpToolCatalog
from infrastructure.controller.routes.update_mcp_config import update_mcp_config
from infrastructure.controller.routes.regenerate_mcp_token import (
    regenerate_mcp_token,
)
from infrastructure.controller.routes.import_backup import import_backup
from infrastructure.controller.routes.import_file import import_file_route
from infrastructure.controller.routes.import_sheets import import_sheets
from infrastructure.controller.routes.instrument_details import instrument_details
from infrastructure.controller.routes.instrument_price import instrument_price
from infrastructure.controller.routes.commodity_price import commodity_price
from infrastructure.controller.routes.instruments import instruments
from infrastructure.controller.routes.list_real_estate import list_real_estate
from infrastructure.controller.routes.logout import logout
from infrastructure.controller.routes.market_forecast_closed_positions import (
    market_forecast_closed_positions,
)
from infrastructure.controller.routes.market_forecast_pnl import market_forecast_pnl
from infrastructure.controller.routes.oauth_callback import oauth_callback
from infrastructure.controller.routes.poll_external_integration_connection import (
    poll_external_integration_connection,
)
from infrastructure.controller.routes.positions import positions
from infrastructure.controller.routes.register_user import register_user
from infrastructure.controller.routes.save_backup_settings import save_backup_settings
from infrastructure.controller.routes.save_commodities import save_commodities
from infrastructure.controller.routes.save_pending_flow import save_pending_flow
from infrastructure.controller.routes.update_pending_flow import update_pending_flow
from infrastructure.controller.routes.delete_pending_flow import delete_pending_flow
from infrastructure.controller.routes.settle_pending_flow import settle_pending_flow
from infrastructure.controller.routes.save_periodic_flow import save_periodic_flow
from infrastructure.controller.routes.transactions import transactions
from infrastructure.controller.routes.update_contributions import update_contributions
from infrastructure.controller.routes.update_crypto_wallet import update_crypto_wallet
from infrastructure.controller.routes.update_manual_transaction import (
    update_manual_transaction,
)
from infrastructure.controller.routes.update_periodic_flow import update_periodic_flow
from infrastructure.controller.routes.update_position import update_position
from infrastructure.controller.routes.update_real_estate import update_real_estate
from infrastructure.controller.routes.update_settings import update_settings
from infrastructure.controller.routes.update_telemetry_consent import (
    update_telemetry_consent,
)
from infrastructure.controller.routes.update_template import update_template
from infrastructure.controller.routes.portfolio_exposure import portfolio_exposure
from infrastructure.controller.routes.set_instrument_exposure import (
    set_instrument_exposure,
)
from infrastructure.controller.routes.suggest_instrument_exposure import (
    suggest_instrument_exposure,
)
from infrastructure.controller.routes.update_instrument_profiles import (
    update_instrument_profiles,
)
from infrastructure.controller.routes.update_tracked_quotes import update_tracked_quotes
from infrastructure.controller.routes.update_tracked_loans import update_tracked_loans
from infrastructure.controller.routes.upload_backup import upload_backup
from infrastructure.controller.routes.user_login import user_login
from infrastructure.controller.routes.search_crypto_assets import search_crypto_assets
from infrastructure.controller.routes.simulate_loan import simulate_loan
from infrastructure.controller.routes.suggest_template_fields import (
    suggest_template_fields,
)


async def register_routes(
    app: QuartApp,
    user_login_uc: UserLogin,
    register_user_uc: RegisterUser,
    change_user_password_uc: ChangeUserPassword,
    change_username_uc: ChangeUsername,
    get_available_entities_uc: GetAvailableEntities,
    fetch_financial_data_uc: FetchFinancialData,
    fetch_crypto_data_uc: FetchCryptoData,
    fetch_external_financial_data_uc: FetchExternalFinancialData,
    export_sheets_uc: ExportSheets,
    export_file_uc: ExportFile,
    import_sheets_uc: ImportSheets,
    import_file_uc: ImportFile,
    add_entity_credentials_uc: AddEntityCredentials,
    cancel_entity_login_uc: CancelEntityLogin,
    get_status_uc: GetStatus,
    user_logout_uc: UserLogout,
    get_settings_uc: GetSettings,
    update_settings_uc: UpdateSettings,
    disconnect_entity_uc: DisconnectEntity,
    get_position_uc: GetPosition,
    get_contributions_uc: GetContributions,
    get_historic_uc: GetHistoric,
    get_gains_timeline_uc: GetGainsTimeline,
    get_networth_timeline_uc: GetNetworthTimeline,
    get_transactions_uc: GetTransactions,
    get_exchange_rates_uc: GetExchangeRates,
    get_money_events_uc: GetMoneyEvents,
    connect_external_entity_uc: ConnectExternalEntity,
    complete_external_entity_connection_uc: CompleteExternalEntityConnection,
    delete_external_entity_uc: DeleteExternalEntity,
    get_available_external_entities_uc: GetAvailableExternalEntities,
    connect_crypto_wallet_uc: ConnectCryptoWallet,
    update_crypto_wallet_uc: UpdateCryptoWalletConnection,
    delete_crypto_wallet_uc: DeleteCryptoWalletConnection,
    get_crypto_wallet_addresses_uc: GetCryptoWalletAddresses,
    derive_crypto_addresses_uc: DeriveCryptoAddresses,
    save_commodities_uc: SaveCommodities,
    get_external_integrations_uc: GetExternalIntegrations,
    connect_external_integrations_uc: ConnectExternalIntegration,
    disconnect_external_integrations_uc: DisconnectExternalIntegration,
    complete_external_integration_connection_uc: CompleteExternalIntegrationConnection,
    save_periodic_flow_uc: SavePeriodicFlow,
    update_periodic_flow_uc: UpdatePeriodicFlow,
    delete_periodic_flow_uc: DeletePeriodicFlow,
    get_periodic_flows_uc: GetPeriodicFlows,
    get_market_forecast_pnl_uc: GetMarketForecastPnl,
    get_market_forecast_closed_positions_uc: GetMarketForecastClosedPositions,
    save_pending_flow_uc: SavePendingFlow,
    update_pending_flow_uc: UpdatePendingFlow,
    delete_pending_flow_uc: DeletePendingFlow,
    settle_pending_flow_uc: SettlePendingFlow,
    query_pending_flows_uc: QueryPendingFlows,
    create_real_estate_uc: CreateRealEstate,
    update_real_estate_uc: UpdateRealEstate,
    delete_real_estate_uc: DeleteRealEstate,
    list_real_estate_uc: ListRealEstate,
    calculate_loan_uc: CalculateLoan,
    simulate_loan_uc: SimulateLoan,
    calculate_rental_uc: CalculateRental,
    calculate_savings_uc: CalculateSavings,
    forecast_uc: Forecast,
    update_contributions_uc: UpdateContributions,
    update_position_uc: UpdatePosition,
    add_manual_transaction_uc: AddManualTransaction,
    settle_manual_investment_uc: SettleManualInvestment,
    partial_amortize_manual_investment_uc: PartialAmortizeManualInvestment,
    unsettle_manual_investment_uc: UnsettleManualInvestment,
    delete_manual_historic_entry_uc: DeleteManualHistoricEntry,
    update_manual_transaction_uc: UpdateManualTransaction,
    delete_manual_transaction_uc: DeleteManualTransaction,
    get_instruments_uc: GetInstruments,
    get_instrument_info_uc: GetInstrumentInfo,
    update_tracked_quotes_uc: UpdateTrackedQuotes,
    update_tracked_loans_uc: UpdateTrackedLoans,
    search_crypto_assets_uc: SearchCryptoAssets,
    get_crypto_asset_details_uc: GetCryptoAssetDetails,
    create_template_uc: CreateTemplate,
    update_template_uc: UpdateTemplate,
    delete_template_uc: DeleteTemplate,
    get_templates_uc: GetTemplates,
    get_template_fields_uc: GetTemplateFields,
    suggest_template_fields_uc: SuggestTemplateFields,
    upload_backup_uc: UploadBackup,
    import_backup_uc: ImportBackup,
    get_backups_uc: GetBackups,
    handle_cloud_auth_uc: HandleCloudAuth,
    get_cloud_auth_uc: GetCloudAuth,
    get_backup_settings_uc: GetBackupSettings,
    save_backup_settings_uc: SaveBackupSettings,
    get_euribor_rates_uc: GetEuriborRates,
    get_telemetry_consent_uc: GetTelemetryConsent,
    update_telemetry_consent_uc: UpdateTelemetryConsent,
    get_labels_uc: GetLabels,
    create_label_uc: CreateLabel,
    update_label_uc: UpdateLabel,
    delete_label_uc: DeleteLabel,
    get_labeling_rules_uc: GetLabelingRules,
    create_labeling_rule_uc: CreateLabelingRule,
    update_labeling_rule_uc: UpdateLabelingRule,
    delete_labeling_rule_uc: DeleteLabelingRule,
    preview_labeling_rule_uc: PreviewLabelingRule,
    relabel_transactions_uc: RelabelTransactions,
    update_transaction_labels_uc: UpdateTransactionLabels,
    get_ai_providers_uc: GetAIProviders,
    get_ai_models_uc: GetAIModels,
    validate_ai_model_uc: ValidateAIModel,
    get_ai_server_info_uc: GetAIServerInfo,
    get_cashflow_summary_uc: GetCashflowSummary,
    get_recurring_movements_uc: GetRecurringMovements,
    ignore_recurring_movement_uc: IgnoreRecurringMovement,
    restore_recurring_movement_uc: RestoreRecurringMovement,
    get_mcp_config_uc: GetMcpConfig,
    update_mcp_config_uc: UpdateMcpConfig,
    regenerate_mcp_token_uc: RegenerateMcpToken,
    mcp_tool_catalog: McpToolCatalog,
    get_local_models_uc: GetLocalModels,
    download_local_model_uc: DownloadLocalModel,
    delete_local_model_uc: DeleteLocalModel,
    list_hugging_face_quants_uc: ListHuggingFaceQuants,
    import_local_model_uc: ImportLocalModel,
    poll_external_integration_connection_uc: PollExternalIntegrationConnection,
    forward_integration_oauth_callback_uc: ForwardIntegrationOAuthCallback,
    get_goals_uc: GetGoals,
    create_goal_uc: CreateGoal,
    update_goal_uc: UpdateGoal,
    delete_goal_uc: DeleteGoal,
    get_saved_calculations_uc: GetSavedCalculations,
    create_saved_calculation_uc: CreateSavedCalculation,
    update_saved_calculation_uc: UpdateSavedCalculation,
    delete_saved_calculation_uc: DeleteSavedCalculation,
    settle_manual_deposit_uc: SettleManualDeposit,
    get_manual_deposit_transactions_uc: GetManualDepositTransactions,
    trade_manual_position_uc: TradeManualPosition,
    get_manual_holding_lots_uc: GetManualHoldingLots,
    complete_manual_history_uc: CompleteManualHistory,
    get_manual_holding_transactions_uc: GetManualHoldingTransactions,
    find_manual_dividends_uc: FindManualDividends,
    record_manual_dividends_uc: RecordManualDividends,
    discard_manual_dividend_uc: DiscardManualDividend,
    find_manual_splits_uc: FindManualSplits,
    apply_manual_split_uc: ApplyManualSplit,
    discard_manual_split_uc: DiscardManualSplit,
    get_instrument_price_uc: GetInstrumentPrice,
    get_benchmark_history_uc: GetBenchmarkHistory,
    get_commodity_price_uc: GetCommodityPrice,
    get_portfolio_exposure_uc: GetPortfolioExposure,
    set_instrument_exposure_uc: SetInstrumentExposure,
    suggest_instrument_exposure_uc: SuggestInstrumentExposure,
    update_instrument_profiles_uc: UpdateInstrumentProfiles,
    save_alternative_valuation_uc: SaveAlternativeValuation,
    delete_alternative_valuation_uc: DeleteAlternativeValuation,
):
    @app.route("/api/v1/login", methods=["POST"])
    async def user_login_route():
        return await user_login(user_login_uc)

    @app.route("/api/v1/signup", methods=["POST"])
    async def register_user_route():
        return await register_user(register_user_uc)

    @app.route("/api/v1/change-password", methods=["POST"])
    async def change_user_password_route():
        return await change_user_password(change_user_password_uc)

    @app.route("/api/v1/change-username", methods=["POST"])
    async def change_username_route():
        return await change_username(change_username_uc)

    @app.route("/api/v1/status", methods=["GET"])
    async def get_status_route():
        return await status(get_status_uc)

    @app.route("/api/v1/logout", methods=["POST"])
    async def logout_route():
        return await logout(user_logout_uc)

    @app.route("/api/v1/settings", methods=["GET"])
    async def settings_route():
        return await get_settings(get_settings_uc)

    @app.route("/api/v1/settings", methods=["POST"])
    async def update_settings_route():
        return await update_settings(update_settings_uc)

    @app.route("/api/v1/entities", methods=["GET"])
    async def get_available_source_route():
        return await get_available_sources(get_available_entities_uc)

    @app.route("/api/v1/entities/login", methods=["POST"])
    async def add_entity_login_route():
        return await add_entity_login(add_entity_credentials_uc)

    @app.route("/api/v1/entities/login/cancel", methods=["POST"])
    async def cancel_entity_login_route():
        return await cancel_entity_login(cancel_entity_login_uc)

    @app.route("/api/v1/entities/login", methods=["DELETE"])
    async def disconnect_entity_route():
        return await disconnect_entity(disconnect_entity_uc)

    @app.route("/api/v1/entities/external/candidates", methods=["GET"])
    async def get_external_entity_candidates_route():
        return await get_available_external_entities(get_available_external_entities_uc)

    @app.route("/api/v1/entities/external", methods=["POST"])
    async def connect_external_entity_route():
        return await connect_external_entity(connect_external_entity_uc)

    @app.route("/api/v1/entities/external/complete", methods=["GET"])
    async def complete_external_entity_connection_route():
        return await complete_external_entity_connection(
            complete_external_entity_connection_uc
        )

    @app.route("/api/v1/entities/external/<external_entity_id>", methods=["DELETE"])
    async def disconnect_external_entity_route(external_entity_id: str):
        return await delete_external_entity(
            delete_external_entity_uc, external_entity_id
        )

    @app.route("/api/v1/data/fetch/financial", methods=["POST"])
    async def fetch_financial_data_route():
        return await fetch_financial_data(fetch_financial_data_uc)

    @app.route("/api/v1/data/fetch/crypto", methods=["POST"])
    async def fetch_crypto_data_route():
        return await fetch_crypto_data(fetch_crypto_data_uc)

    @app.route("/api/v1/data/import/sheets", methods=["POST"])
    async def import_sheets_route():
        return await import_sheets(import_sheets_uc)

    @app.route("/api/v1/data/import/file", methods=["POST"])
    async def import_file_endpoint():
        return await import_file_route(import_file_uc)

    @app.route("/api/v1/data/fetch/external/<external_entity_id>", methods=["POST"])
    async def fetch_external_entity_route(external_entity_id: str):
        return await fetch_external_financial_data(
            fetch_external_financial_data_uc, external_entity_id
        )

    @app.route("/api/v1/data/export/sheets", methods=["POST"])
    async def export_sheets_route():
        return await export_sheets(export_sheets_uc)

    @app.route("/api/v1/data/export/file", methods=["POST"])
    async def export_file_route():
        return await export_file(export_file_uc)

    @app.route("/api/v1/positions", methods=["GET"])
    async def positions_route():
        return await positions(get_position_uc)

    @app.route("/api/v1/contributions", methods=["GET"])
    async def contributions_route():
        return await contributions(get_contributions_uc)

    @app.route("/api/v1/transactions", methods=["GET"])
    async def transactions_route():
        return await transactions(get_transactions_uc)

    @app.route("/api/v1/transactions/<tx_id>/labels", methods=["PUT"])
    async def update_transaction_labels_route(tx_id: str):
        return await update_transaction_labels(update_transaction_labels_uc, tx_id)

    @app.route("/api/v1/labels", methods=["GET"])
    async def get_labels_route():
        return await get_labels(get_labels_uc)

    @app.route("/api/v1/labels", methods=["POST"])
    async def create_label_route():
        return await create_label(create_label_uc)

    @app.route("/api/v1/labels/<label_id>", methods=["PUT"])
    async def update_label_route(label_id: str):
        return await update_label(update_label_uc, label_id)

    @app.route("/api/v1/labels/<label_id>", methods=["DELETE"])
    async def delete_label_route(label_id: str):
        return await delete_label(delete_label_uc, label_id)

    @app.route("/api/v1/labeling/rules", methods=["GET"])
    async def get_labeling_rules_route():
        return await get_labeling_rules(get_labeling_rules_uc)

    @app.route("/api/v1/labeling/rules", methods=["POST"])
    async def create_labeling_rule_route():
        return await create_labeling_rule(create_labeling_rule_uc)

    @app.route("/api/v1/labeling/rules/preview", methods=["POST"])
    async def preview_labeling_rule_route():
        return await preview_labeling_rule(preview_labeling_rule_uc)

    @app.route("/api/v1/labeling/rules/<rule_id>", methods=["PUT"])
    async def update_labeling_rule_route(rule_id: str):
        return await update_labeling_rule(update_labeling_rule_uc, rule_id)

    @app.route("/api/v1/labeling/rules/<rule_id>", methods=["DELETE"])
    async def delete_labeling_rule_route(rule_id: str):
        return await delete_labeling_rule(delete_labeling_rule_uc, rule_id)

    @app.route("/api/v1/labeling/relabel", methods=["POST"])
    async def relabel_transactions_route():
        return await relabel_transactions(relabel_transactions_uc)

    @app.route("/api/v1/ai/providers", methods=["GET"])
    async def get_ai_providers_route():
        return await get_ai_providers(get_ai_providers_uc)

    @app.route("/api/v1/ai/providers/<provider_id>/models", methods=["GET"])
    async def get_ai_models_route(provider_id: str):
        return await get_ai_models(get_ai_models_uc, provider_id)

    @app.route("/api/v1/ai/models/validate", methods=["POST"])
    async def validate_ai_model_route():
        return await validate_ai_model(validate_ai_model_uc)

    @app.route("/api/v1/ai/providers/<provider_id>/server", methods=["GET"])
    async def get_ai_server_info_route(provider_id: str):
        return await get_ai_server_info(get_ai_server_info_uc, provider_id)

    @app.route("/api/v1/ai/local/models", methods=["GET"])
    async def get_local_models_route():
        return await get_local_models(get_local_models_uc)

    @app.route("/api/v1/ai/local/models", methods=["DELETE"])
    async def delete_local_model_route():
        return await delete_local_model(delete_local_model_uc)

    @app.route("/api/v1/ai/local/models/download", methods=["POST"])
    async def download_local_model_route():
        return await download_local_model(download_local_model_uc)

    @app.route("/api/v1/ai/local/models/import", methods=["POST"])
    async def import_local_model_route():
        return await import_local_model(import_local_model_uc)

    @app.route("/api/v1/ai/local/huggingface/quants", methods=["GET"])
    async def list_hugging_face_quants_route():
        return await list_hugging_face_quants(list_hugging_face_quants_uc)

    @app.route("/api/v1/cashflow", methods=["GET"])
    async def cashflow_summary_route():
        return await cashflow_summary(get_cashflow_summary_uc)

    @app.route("/api/v1/cashflow/recurring", methods=["GET"])
    async def recurring_movements_route():
        return await recurring_movements(get_recurring_movements_uc)

    @app.route("/api/v1/cashflow/recurring/ignored", methods=["POST"])
    async def ignore_recurring_movement_route():
        return await ignore_recurring_movement(ignore_recurring_movement_uc)

    @app.route("/api/v1/cashflow/recurring/ignored/<ignored_id>", methods=["DELETE"])
    async def restore_recurring_movement_route(ignored_id: str):
        return await restore_recurring_movement(
            restore_recurring_movement_uc, ignored_id
        )

    @app.route("/api/v1/market-forecast/pnl", methods=["GET"])
    async def market_forecast_pnl_route():
        return await market_forecast_pnl(get_market_forecast_pnl_uc)

    @app.route("/api/v1/market-forecast/closed-positions", methods=["GET"])
    async def market_forecast_closed_positions_route():
        return await market_forecast_closed_positions(
            get_market_forecast_closed_positions_uc
        )

    @app.route("/api/v1/exchange-rates", methods=["GET"])
    async def exchange_rates_route():
        return await exchange_rates(get_exchange_rates_uc)

    @app.route("/api/v1/events", methods=["GET"])
    async def get_money_events_route():
        return await get_money_events(get_money_events_uc)

    @app.route("/api/v1/crypto-wallet", methods=["POST"])
    async def connect_crypto_wallet_route():
        return await connect_crypto_wallet(connect_crypto_wallet_uc)

    @app.route("/api/v1/crypto-wallet", methods=["PUT"])
    async def update_crypto_wallet_route():
        return await update_crypto_wallet(update_crypto_wallet_uc)

    @app.route("/api/v1/crypto-wallet/<wallet_connection_id>", methods=["DELETE"])
    async def delete_crypto_wallet_route(wallet_connection_id: str):
        return await delete_crypto_wallet(delete_crypto_wallet_uc, wallet_connection_id)

    @app.route("/api/v1/crypto-wallet/derivate", methods=["GET"])
    async def derive_crypto_addresses_route():
        return await derive_crypto_addresses(derive_crypto_addresses_uc)

    @app.route("/api/v1/crypto-wallet/addresses", methods=["GET"])
    async def get_crypto_wallet_addresses_route():
        return await get_crypto_wallet_addresses(get_crypto_wallet_addresses_uc)

    @app.route("/api/v1/commodities", methods=["POST"])
    async def save_commodities_route():
        return await save_commodities(save_commodities_uc)

    @app.route("/api/v1/integrations", methods=["GET"])
    async def get_external_integrations_route():
        return await get_external_integrations(get_external_integrations_uc)

    @app.route("/api/v1/integrations/<integration_id>", methods=["POST"])
    async def connect_external_integration_route(integration_id: str):
        return await connect_external_integration(
            connect_external_integrations_uc, integration_id
        )

    @app.route("/api/v1/integrations/<integration_id>", methods=["DELETE"])
    async def disconnect_external_integration_route(integration_id: str):
        return await disconnect_external_integration(
            disconnect_external_integrations_uc, integration_id
        )

    @app.route("/api/v1/integrations/<integration_id>/oauth/complete", methods=["POST"])
    async def complete_external_integration_connection_route(integration_id: str):
        return await complete_external_integration_connection(
            complete_external_integration_connection_uc, integration_id
        )

    @app.route("/api/v1/integrations/<integration_id>/device/poll", methods=["POST"])
    async def poll_external_integration_connection_route(integration_id: str):
        return await poll_external_integration_connection(
            poll_external_integration_connection_uc, integration_id
        )

    @app.route("/api/v1/flows/periodic", methods=["POST"])
    async def save_periodic_flow_route():
        return await save_periodic_flow(save_periodic_flow_uc)

    @app.route("/api/v1/flows/periodic", methods=["PUT"])
    async def update_periodic_flow_route():
        return await update_periodic_flow(update_periodic_flow_uc)

    @app.route("/api/v1/flows/periodic/<flow_id>", methods=["DELETE"])
    async def delete_periodic_flow_route(flow_id: str):
        return await delete_periodic_flow(delete_periodic_flow_uc, flow_id)

    @app.route("/api/v1/flows/periodic", methods=["GET"])
    async def get_periodic_flows_route():
        return await get_periodic_flows(get_periodic_flows_uc)

    @app.route("/api/v1/flows/pending", methods=["POST"])
    async def save_pending_flow_route():
        return await save_pending_flow(save_pending_flow_uc)

    @app.route("/api/v1/flows/pending", methods=["PUT"])
    async def update_pending_flow_route():
        return await update_pending_flow(update_pending_flow_uc)

    @app.route("/api/v1/flows/pending/settle", methods=["POST"])
    async def settle_pending_flow_route():
        return await settle_pending_flow(settle_pending_flow_uc)

    @app.route("/api/v1/flows/pending/<flow_id>", methods=["DELETE"])
    async def delete_pending_flow_route(flow_id: str):
        return await delete_pending_flow(delete_pending_flow_uc, flow_id)

    @app.route("/api/v1/flows/pending", methods=["GET"])
    async def get_pending_flows_route():
        return await get_pending_flows(query_pending_flows_uc)

    @app.route("/api/v1/real-estate", methods=["GET"])
    async def list_real_estate_route():
        return await list_real_estate(list_real_estate_uc)

    @app.route("/api/v1/real-estate", methods=["POST"])
    async def create_real_estate_route():
        return await create_real_estate(create_real_estate_uc)

    @app.route("/api/v1/real-estate", methods=["PUT"])
    async def update_real_estate_route():
        return await update_real_estate(update_real_estate_uc)

    @app.route("/api/v1/real-estate/<real_estate_id>", methods=["DELETE"])
    async def delete_real_estate_route(real_estate_id: str):
        return await delete_real_estate(delete_real_estate_uc, real_estate_id)

    @app.route("/api/v1/calculation/loan", methods=["POST"])
    async def calculate_loan_route():
        return await calculate_loan(calculate_loan_uc)

    @app.route("/api/v1/forecast", methods=["POST"])
    async def forecast_route():
        return await forecast(forecast_uc)

    @app.route("/api/v1/data/manual/contributions", methods=["POST"])
    async def update_contributions_route():
        return await update_contributions(update_contributions_uc)

    @app.route("/api/v1/data/manual/positions", methods=["POST"])
    async def update_position_route():
        return await update_position(update_position_uc)

    @app.route("/api/v1/data/manual/transactions", methods=["POST"])
    async def add_manual_transaction_route():
        return await add_manual_transaction(add_manual_transaction_uc)

    @app.route("/api/v1/data/manual/transactions/<tx_id>", methods=["PUT"])
    async def update_manual_transaction_route(tx_id: str):
        return await update_manual_transaction(update_manual_transaction_uc, tx_id)

    @app.route("/api/v1/data/manual/transactions/<tx_id>", methods=["DELETE"])
    async def delete_manual_transaction_route(tx_id: str):
        return await delete_manual_transaction(delete_manual_transaction_uc, tx_id)

    @app.route("/api/v1/data/manual/investments/settle", methods=["POST"])
    async def settle_manual_investment_route():
        return await settle_manual_investment(settle_manual_investment_uc)

    @app.route("/api/v1/data/manual/deposits/settle", methods=["POST"])
    async def settle_manual_deposit_route():
        return await settle_manual_deposit(settle_manual_deposit_uc)

    @app.route("/api/v1/data/manual/deposits/<entry_id>/transactions", methods=["GET"])
    async def get_manual_deposit_transactions_route(entry_id: str):
        return await get_manual_deposit_transactions(
            get_manual_deposit_transactions_uc, entry_id
        )

    @app.route("/api/v1/data/manual/holdings/trade", methods=["POST"])
    async def trade_manual_position_route():
        return await trade_manual_position(trade_manual_position_uc)

    @app.route("/api/v1/data/manual/holdings/<entry_id>/lots", methods=["GET"])
    async def get_manual_holding_lots_route(entry_id: str):
        return await get_manual_holding_lots(get_manual_holding_lots_uc, entry_id)

    @app.route("/api/v1/data/manual/holdings/history", methods=["POST"])
    async def complete_manual_history_route():
        return await complete_manual_history(complete_manual_history_uc)

    @app.route("/api/v1/data/manual/holdings/transactions", methods=["GET"])
    async def get_manual_holding_transactions_route():
        return await get_manual_holding_transactions(get_manual_holding_transactions_uc)

    @app.route("/api/v1/data/manual/holdings/<entry_id>/dividends", methods=["GET"])
    async def find_manual_dividends_route(entry_id: str):
        return await find_manual_dividends(find_manual_dividends_uc, entry_id)

    @app.route("/api/v1/data/manual/holdings/dividends", methods=["POST"])
    async def record_manual_dividends_route():
        return await record_manual_dividends(record_manual_dividends_uc)

    @app.route("/api/v1/data/manual/holdings/dividends/discarded", methods=["PUT"])
    async def discard_manual_dividend_route():
        return await discard_manual_dividend(discard_manual_dividend_uc)

    @app.route("/api/v1/data/manual/holdings/<entry_id>/splits", methods=["GET"])
    async def find_manual_splits_route(entry_id: str):
        return await find_manual_splits(find_manual_splits_uc, entry_id)

    @app.route("/api/v1/data/manual/holdings/splits", methods=["POST"])
    async def apply_manual_split_route():
        return await apply_manual_split(apply_manual_split_uc)

    @app.route("/api/v1/data/manual/holdings/splits/discarded", methods=["PUT"])
    async def discard_manual_split_route():
        return await discard_manual_split(discard_manual_split_uc)

    @app.route("/api/v1/data/manual/investments/amortize", methods=["POST"])
    async def partial_amortize_manual_investment_route():
        return await partial_amortize_manual_investment(
            partial_amortize_manual_investment_uc
        )

    @app.route("/api/v1/data/alternatives/valuations", methods=["POST"])
    async def save_alternative_valuation_route():
        return await save_alternative_valuation(save_alternative_valuation_uc)

    @app.route(
        "/api/v1/data/alternatives/valuations/<valuation_id>", methods=["DELETE"]
    )
    async def delete_alternative_valuation_route(valuation_id: str):
        return await delete_alternative_valuation(
            delete_alternative_valuation_uc, valuation_id
        )

    @app.route("/api/v1/historic/<entry_id>/unsettle", methods=["POST"])
    async def unsettle_manual_investment_route(entry_id: str):
        return await unsettle_manual_investment(unsettle_manual_investment_uc, entry_id)

    @app.route("/api/v1/historic/<entry_id>", methods=["DELETE"])
    async def delete_manual_historic_entry_route(entry_id: str):
        return await delete_manual_historic_entry(
            delete_manual_historic_entry_uc, entry_id
        )

    @app.route("/api/v1/historic", methods=["GET"])
    async def get_historic_route():
        return await get_historic(get_historic_uc)

    @app.route("/api/v1/networth-timeline", methods=["GET"])
    async def networth_timeline_route():
        return await networth_timeline(get_networth_timeline_uc)

    @app.route("/api/v1/mcp/config", methods=["GET"])
    async def get_mcp_config_route():
        return await get_mcp_config(get_mcp_config_uc, mcp_tool_catalog)

    @app.route("/api/v1/mcp/config", methods=["PUT"])
    async def update_mcp_config_route():
        return await update_mcp_config(update_mcp_config_uc)

    @app.route("/api/v1/mcp/config/token", methods=["POST"])
    async def regenerate_mcp_token_route():
        return await regenerate_mcp_token(regenerate_mcp_token_uc)

    @app.route("/api/v1/gains-timeline", methods=["GET"])
    async def gains_timeline_route():
        return await gains_timeline(get_gains_timeline_uc)

    @app.route("/api/v1/goals", methods=["GET"])
    async def get_goals_route():
        return await get_goals(get_goals_uc)

    @app.route("/api/v1/goals", methods=["POST"])
    async def create_goal_route():
        return await create_goal(create_goal_uc)

    @app.route("/api/v1/goals/<goal_id>", methods=["PUT"])
    async def update_goal_route(goal_id: str):
        return await update_goal(update_goal_uc, goal_id)

    @app.route("/api/v1/goals/<goal_id>", methods=["DELETE"])
    async def delete_goal_route(goal_id: str):
        return await delete_goal(delete_goal_uc, goal_id)

    @app.route("/api/v1/benchmarks/<benchmark_id>/history", methods=["GET"])
    async def benchmark_history_route(benchmark_id: str):
        return await benchmark_history(get_benchmark_history_uc, benchmark_id)

    @app.route("/api/v1/assets/instruments", methods=["GET"])
    async def instruments_route():
        return await instruments(get_instruments_uc)

    @app.route("/api/v1/assets/instruments/details", methods=["GET"])
    async def instrument_details_route():
        return await instrument_details(get_instrument_info_uc)

    @app.route("/api/v1/assets/instruments/price", methods=["GET"])
    async def instrument_price_route():
        return await instrument_price(get_instrument_price_uc)

    @app.route("/api/v1/assets/instruments/exposure", methods=["GET"])
    async def portfolio_exposure_route():
        return await portfolio_exposure(get_portfolio_exposure_uc)

    @app.route("/api/v1/assets/instruments/exposure", methods=["PUT"])
    async def set_instrument_exposure_route():
        return await set_instrument_exposure(set_instrument_exposure_uc)

    @app.route("/api/v1/assets/instruments/exposure/suggestion", methods=["POST"])
    async def suggest_instrument_exposure_route():
        return await suggest_instrument_exposure(suggest_instrument_exposure_uc)

    @app.route("/api/v1/assets/instruments/exposure/update", methods=["POST"])
    async def update_instrument_profiles_route():
        return await update_instrument_profiles(update_instrument_profiles_uc)

    @app.route("/api/v1/assets/commodities/price", methods=["GET"])
    async def commodity_price_route():
        return await commodity_price(get_commodity_price_uc)

    @app.route("/api/v1/assets/crypto", methods=["GET"])
    async def crypto_assets_route():
        return await search_crypto_assets(search_crypto_assets_uc)

    @app.route("/api/v1/assets/crypto/<asset_id>", methods=["GET"])
    async def crypto_asset_details_route(asset_id: str):
        return await get_crypto_asset_details(get_crypto_asset_details_uc, asset_id)

    @app.route("/api/v1/data/manual/positions/update-quotes", methods=["POST"])
    async def update_tracked_quotes_route():
        return await update_tracked_quotes(update_tracked_quotes_uc)

    @app.route("/api/v1/data/manual/positions/update-loans", methods=["POST"])
    async def update_tracked_loans_route():
        return await update_tracked_loans(update_tracked_loans_uc)

    @app.route("/api/v1/templates", methods=["GET"])
    async def get_templates_route():
        return await get_templates(get_templates_uc)

    @app.route("/api/v1/templates", methods=["POST"])
    async def create_template_route():
        return await create_template(create_template_uc)

    @app.route("/api/v1/templates", methods=["PUT"])
    async def update_template_route():
        return await update_template(update_template_uc)

    @app.route("/api/v1/templates/<template_id>", methods=["DELETE"])
    async def delete_template_route(template_id: str):
        return await delete_template(delete_template_uc, template_id)

    @app.route("/api/v1/templates/fields", methods=["GET"])
    async def get_template_fields_route():
        return await get_template_fields(get_template_fields_uc)

    @app.route("/api/v1/templates/suggest", methods=["POST"])
    async def suggest_template_fields_route():
        return await suggest_template_fields(suggest_template_fields_uc)

    @app.route("/api/v1/calculations/loan", methods=["POST"])
    async def simulate_loan_route():
        return await simulate_loan(simulate_loan_uc)

    @app.route("/api/v1/calculations/rental", methods=["POST"])
    async def calculate_rental_route():
        return await calculate_rental(calculate_rental_uc)

    @app.route("/api/v1/calculations/savings", methods=["POST"])
    async def calculate_savings_route():
        return await calculate_savings(calculate_savings_uc)

    @app.route("/api/v1/calculations/saved", methods=["GET"])
    async def get_saved_calculations_route():
        return await get_saved_calculations(get_saved_calculations_uc)

    @app.route("/api/v1/calculations/saved", methods=["POST"])
    async def create_saved_calculation_route():
        return await create_saved_calculation(create_saved_calculation_uc)

    @app.route("/api/v1/calculations/saved/<calculation_id>", methods=["PUT"])
    async def update_saved_calculation_route(calculation_id: str):
        return await update_saved_calculation(
            update_saved_calculation_uc, calculation_id
        )

    @app.route("/api/v1/calculations/saved/<calculation_id>", methods=["DELETE"])
    async def delete_saved_calculation_route(calculation_id: str):
        return await delete_saved_calculation(
            delete_saved_calculation_uc, calculation_id
        )

    @app.route("/api/v1/cloud/backup/upload", methods=["POST"])
    async def upload_backup_route():
        return await upload_backup(upload_backup_uc)

    @app.route("/api/v1/cloud/backup/import", methods=["POST"])
    async def import_backup_route():
        return await import_backup(import_backup_uc)

    @app.route("/api/v1/cloud/backup", methods=["GET"])
    async def get_backups_route():
        return await get_backups(get_backups_uc)

    @app.route("/api/v1/cloud/auth", methods=["POST"])
    async def handle_cloud_auth_route():
        return await handle_cloud_auth(handle_cloud_auth_uc)

    @app.route("/api/v1/cloud/auth", methods=["GET"])
    async def get_cloud_auth_route():
        return await get_cloud_auth(get_cloud_auth_uc)

    @app.route("/api/v1/cloud/backup/settings", methods=["GET"])
    async def get_backup_settings_route():
        return await get_backup_settings(get_backup_settings_uc)

    @app.route("/api/v1/cloud/backup/settings", methods=["POST"])
    async def save_backup_settings_route():
        return await save_backup_settings(save_backup_settings_uc)

    @app.route("/api/v1/rates/euribor", methods=["GET"])
    async def get_euribor_rates_route():
        return await get_euribor_rates(get_euribor_rates_uc)

    @app.route("/api/v1/telemetry/consent", methods=["GET"])
    async def get_telemetry_consent_route():
        return await get_telemetry_consent(get_telemetry_consent_uc)

    @app.route("/api/v1/telemetry/consent", methods=["POST"])
    async def update_telemetry_consent_route():
        return await update_telemetry_consent(update_telemetry_consent_uc)

    @app.route("/oauth/callback", methods=["GET"])
    async def oauth_callback_route():
        return await oauth_callback()

    @app.route("/auth/callback", methods=["GET"])
    async def forward_integration_oauth_callback_route():
        return await forward_integration_oauth_callback(
            forward_integration_oauth_callback_uc
        )
