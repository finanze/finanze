/* global process */
import fs from "fs"
import path from "path"
import { spawnSync } from "child_process"
import { fileURLToPath } from "url"
import { writeModuleBundles } from "./precompile-python.mjs"
import { saveDataclassCode } from "./save-dataclass-code.mjs"

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)

// Configuration
const SOURCE_ROOT = path.resolve(__dirname, "../../../finanze")
const CUSTOM_PYTHON_ROOT = path.resolve(__dirname, "../src/python")
const DIST_PYODIDE_ROOT = path.resolve(__dirname, "../dist-pyodide")
const WHEELS_ROOT = path.resolve(DIST_PYODIDE_ROOT, "wheels")
const PYODIDE_ROOT = path.resolve(DIST_PYODIDE_ROOT, "pyodide")
const DEST_ROOT = path.resolve(__dirname, "../dist/python")
const DEST_WHEELS_ROOT = path.resolve(DEST_ROOT, "wheels")
const DEST_PYODIDE_ROOT = path.resolve(__dirname, "../dist/pyodide")
const MINIFY_SCRIPT = path.resolve(__dirname, "./minify-python.py")
const INCLUDE_DIRS = [
  "infrastructure/controller/routes",
  "infrastructure/controller/mappers",
]
const EXCLUDED_DIRS = [
  "infrastructure/controller",
  "infrastructure/sheets",
  "infrastructure/file_storage",
  "infrastructure/credentials",
  "infrastructure/mcp",
  "infrastructure/api_session",
  "infrastructure/repository/mcp",
  "infrastructure/local_models",
  "infrastructure/agent_runtime",
  "infrastructure/client/ai/github_copilot",
  "infrastructure/client/ai/claude_agent",
]

const EXCLUDED_PATHS = [
  "domain/mcp.py",
  "domain/networth_summary.py",
  "domain/use_cases/get_networth_summary.py",
  "application/use_cases/get_networth_summary.py",
  "domain/use_cases/authorize_mcp_access.py",
  "domain/use_cases/authorize_api_access.py",
  "domain/use_cases/get_mcp_config.py",
  "domain/use_cases/regenerate_mcp_token.py",
  "domain/use_cases/update_mcp_config.py",
  "application/ports/mcp_config_port.py",
  "application/use_cases/authorize_mcp_access.py",
  "application/use_cases/authorize_api_access.py",
  "application/use_cases/get_mcp_config.py",
  "application/use_cases/regenerate_mcp_token.py",
  "application/use_cases/update_mcp_config.py",
  "infrastructure/controller/routes/get_mcp_config.py",
  "infrastructure/controller/routes/regenerate_mcp_token.py",
  "infrastructure/controller/routes/update_mcp_config.py",
  "domain/local_model.py",
  "domain/use_cases/get_local_models.py",
  "domain/use_cases/download_local_model.py",
  "domain/use_cases/delete_local_model.py",
  "domain/use_cases/list_hugging_face_quants.py",
  "domain/use_cases/import_local_model.py",
  "application/ports/local_model_router.py",
  "application/ports/local_model_runtime.py",
  "application/ports/local_model_imports.py",
  "application/ports/local_model_catalog.py",
  "application/ports/huggingface_catalog.py",
  "application/use_cases/get_local_models.py",
  "application/use_cases/download_local_model.py",
  "application/use_cases/delete_local_model.py",
  "application/use_cases/list_hugging_face_quants.py",
  "application/use_cases/import_local_model.py",
  "infrastructure/controller/routes/get_local_models.py",
  "infrastructure/controller/routes/download_local_model.py",
  "infrastructure/controller/routes/delete_local_model.py",
  "infrastructure/controller/routes/list_hugging_face_quants.py",
  "infrastructure/controller/routes/import_local_model.py",
  "domain/use_cases/forward_integration_oauth_callback.py",
  "application/use_cases/forward_integration_oauth_callback.py",
  "infrastructure/controller/routes/forward_integration_oauth_callback.py",
  "domain/use_cases/poll_external_integration_connection.py",
  "application/use_cases/poll_external_integration_connection.py",
  "infrastructure/controller/routes/poll_external_integration_connection.py",
  "infrastructure/ai_import/pdfium_page_renderer.py",
  "infrastructure/ai_import/pillow_image_normalizer.py",
]

const EXCLUDED_FILES = [
  "server.py",
  "logs.py",
  "args.py",
  "__main__.py",
  "sentry_error_reporter.py",
  "file_telemetry_consent.py",
]

const EXCLUDED_EXTENSIONS = [".pyc", ".pyo", ".pyd"]
const CACHE_DIRS = ["__pycache__", ".pytest_cache", ".git", ".ruff_cache"]

const INCLUDE_CONNECTIONS = process.env.INCLUDE_CONNECTIONS !== "0"

const CONNECTION_EXCLUDED_PATTERNS = [
  "infrastructure/client/entity/crypto/",
  "infrastructure/client/entity/financial/",
  "infrastructure/client/entity/exchange/",
  "infrastructure/client/entity/psd2/",
]

const CORE_PATTERNS = [
  "finanze/app.py",
  "finanze/app_core.py",
  "finanze/mobile_routes.py",
  "finanze/version.py",
  "finanze/logs.py",
  "finanze/quart.py",
  "init.py",
  "controller.py",
  "mobile_requirements.py",
  "dataclass_code.py",
  "finanze/domain/platform.py",
  "finanze/domain/status.py",
  "finanze/domain/user.py",
  "finanze/domain/data_init.py",
  "finanze/domain/dezimal.py",
  "finanze/domain/exception/",
  "finanze/domain/telemetry.py",
  "finanze/domain/use_cases/get_status.py",
  "finanze/domain/use_cases/get_telemetry_consent.py",
  "finanze/domain/use_cases/update_telemetry_consent.py",
  "finanze/application/use_cases/get_status.py",
  "finanze/application/use_cases/get_telemetry_consent.py",
  "finanze/application/use_cases/update_telemetry_consent.py",
  "finanze/application/ports/data_manager.py",
  "finanze/application/ports/datasource_initiator.py",
  "finanze/application/ports/feature_flag_port.py",
  "finanze/application/ports/server_details_port.py",
  "finanze/application/ports/datasource_backup_port.py",
  "finanze/application/ports/error_reporter_port.py",
  "finanze/application/ports/telemetry_consent_port.py",
  "finanze/application/ports/api_session_port.py",
  "finanze/infrastructure/controller/router.py",
  "finanze/infrastructure/controller/handler.py",
  "finanze/infrastructure/controller/request_wrapper.py",
  "finanze/infrastructure/controller/routes/get_status.py",
  "finanze/infrastructure/controller/routes/get_telemetry_consent.py",
  "finanze/infrastructure/controller/routes/update_telemetry_consent.py",
  "finanze/infrastructure/telemetry/",
  "finanze/infrastructure/repository/db/",
  "finanze/infrastructure/user_files/capacitor_data_manager.py",
  "finanze/infrastructure/user_files/user_data_manager.py",
  "finanze/infrastructure/config/capacitor_server_details_adapter.py",
  "finanze/infrastructure/client/features/",
  "finanze/infrastructure/file_storage/preference_exchange_storage.py",
]

const LAZY_PATTERNS = [
  "finanze/app_lazy.py",
  // Infrastructure - entity fetchers & crypto
  "finanze/infrastructure/client/entity/crypto/",
  "finanze/infrastructure/client/entity/financial/",
  "finanze/infrastructure/client/entity/exchange/",
  "finanze/infrastructure/client/crypto/",
  "finanze/infrastructure/crypto/",
  // Enable Banking external entity client (scoped subdir only; the sibling
  // gocardless/ depends on nordigen/requests and is NOT Pyodide-compatible)
  "finanze/infrastructure/client/financial/enablebanking/",
  // Infrastructure - table, templating, interests, keychain, backup processor, file storage (mobile)
  "finanze/infrastructure/table/xlsx_file_table_adapter.py",
  "finanze/infrastructure/table/html_file_table_adapter.py",
  "finanze/infrastructure/table/pdf_file_table_adapter.py",
  "finanze/infrastructure/table/html_table_reader.py",
  "finanze/infrastructure/table/spreadsheetml_reader.py",
  "finanze/domain/template_header_aliases.py",
  "finanze/infrastructure/templating/",
  "finanze/infrastructure/client/interests/",
  "finanze/infrastructure/client/keychain/",
  "finanze/infrastructure/keychain/",
  "finanze/infrastructure/cloud/backup/capacitor_backup_processor.py",
  "finanze/infrastructure/config/legacy_config_backup_importer.py",
  "finanze/infrastructure/config/capacitor_legacy_config_backup_importer.py",
  "finanze/infrastructure/file_storage/mobile_file_storage.py",
  // Infrastructure - repositories (lazy-only)
  "finanze/infrastructure/repository/keychain/",
  "finanze/infrastructure/repository/historic/",
  "finanze/infrastructure/repository/sessions/",
  "finanze/infrastructure/repository/crypto/crypto_asset_repository.py",
  "finanze/infrastructure/repository/templates/",
  "finanze/infrastructure/repository/networth_timeline/",
  // Net worth timeline (lazy)
  "finanze/domain/networth_timeline.py",
  "finanze/domain/use_cases/get_networth_timeline.py",
  "finanze/application/ports/networth_timeline_port.py",
  "finanze/application/use_cases/get_networth_timeline.py",
  "finanze/application/ports/metal_price_history_provider.py",
  "finanze/infrastructure/client/rates/metal/metal_history_dataset_client.py",
  "finanze/infrastructure/controller/routes/networth_timeline.py",
  // Investment goals (lazy)
  "finanze/domain/goal.py",
  "finanze/domain/use_cases/get_goals.py",
  "finanze/domain/use_cases/create_goal.py",
  "finanze/domain/use_cases/update_goal.py",
  "finanze/domain/use_cases/delete_goal.py",
  "finanze/application/ports/goal_port.py",
  "finanze/application/use_cases/get_goals.py",
  "finanze/application/use_cases/create_goal.py",
  "finanze/application/use_cases/update_goal.py",
  "finanze/application/use_cases/delete_goal.py",
  "finanze/infrastructure/repository/goals/",
  "finanze/infrastructure/controller/mappers/goal_mapper.py",
  "finanze/infrastructure/controller/routes/get_goals.py",
  "finanze/infrastructure/controller/routes/create_goal.py",
  "finanze/infrastructure/controller/routes/update_goal.py",
  "finanze/infrastructure/controller/routes/delete_goal.py",
  // Saved calculations (lazy)
  "finanze/domain/saved_calculation.py",
  "finanze/domain/use_cases/get_saved_calculations.py",
  "finanze/domain/use_cases/create_saved_calculation.py",
  "finanze/domain/use_cases/update_saved_calculation.py",
  "finanze/domain/use_cases/delete_saved_calculation.py",
  "finanze/application/ports/saved_calculation_port.py",
  "finanze/application/use_cases/get_saved_calculations.py",
  "finanze/application/use_cases/create_saved_calculation.py",
  "finanze/application/use_cases/update_saved_calculation.py",
  "finanze/application/use_cases/delete_saved_calculation.py",
  "finanze/infrastructure/repository/saved_calculations/",
  "finanze/infrastructure/controller/mappers/saved_calculation_mapper.py",
  "finanze/infrastructure/controller/routes/get_saved_calculations.py",
  "finanze/infrastructure/controller/routes/create_saved_calculation.py",
  "finanze/infrastructure/controller/routes/update_saved_calculation.py",
  "finanze/infrastructure/controller/routes/delete_saved_calculation.py",
  // Benchmarks (lazy)
  "finanze/domain/benchmark.py",
  "finanze/domain/use_cases/get_benchmark_history.py",
  "finanze/application/ports/benchmark_data_provider.py",
  "finanze/application/use_cases/get_benchmark_history.py",
  "finanze/infrastructure/client/benchmark/",
  "finanze/infrastructure/client/dataset/",
  "finanze/infrastructure/controller/routes/benchmark_history.py",
  // Use cases (original 9)
  "finanze/application/use_cases/add_entity_credentials.py",
  "finanze/application/use_cases/connect_crypto_wallet.py",
  "finanze/application/use_cases/derive_crypto_addresses.py",
  "finanze/application/use_cases/export_file.py",
  "finanze/application/use_cases/fetch_crypto_data.py",
  "finanze/application/use_cases/fetch_financial_data.py",
  "finanze/application/use_cases/import_file.py",
  "finanze/application/use_cases/import_backup.py",
  "finanze/application/use_cases/upload_backup.py",
  // Use cases (expanded lazy)
  "finanze/application/use_cases/update_settings.py",
  "finanze/application/use_cases/disconnect_entity.py",
  "finanze/application/use_cases/update_crypto_wallet.py",
  "finanze/application/use_cases/delete_crypto_wallet.py",
  "finanze/application/use_cases/save_commodities.py",
  "finanze/application/use_cases/connect_external_integration.py",
  "finanze/application/use_cases/disconnect_external_integration.py",
  "finanze/application/use_cases/complete_external_integration_connection.py",
  "finanze/application/ports/host_identity_port.py",
  "finanze/infrastructure/repository/host_identity/",
  "finanze/application/use_cases/connect_external_entity.py",
  "finanze/application/use_cases/complete_external_entity_connection.py",
  "finanze/application/use_cases/delete_external_entity.py",
  "finanze/application/use_cases/get_available_external_entities.py",
  "finanze/application/use_cases/save_periodic_flow.py",
  "finanze/application/use_cases/update_periodic_flow.py",
  "finanze/application/use_cases/delete_periodic_flow.py",
  "finanze/application/use_cases/save_pending_flows.py",
  "finanze/application/use_cases/create_real_estate.py",
  "finanze/application/use_cases/update_real_estate.py",
  "finanze/application/use_cases/delete_real_estate.py",
  "finanze/application/use_cases/calculate_loan.py",
  "finanze/application/use_cases/calculate_rental.py",
  "finanze/application/use_cases/calculate_savings.py",
  // The loan calculator, with its repayments ahead of time
  "finanze/domain/loan_simulation.py",
  "finanze/domain/use_cases/simulate_loan.py",
  "finanze/application/ports/loan_simulator_port.py",
  "finanze/application/use_cases/simulate_loan.py",
  "finanze/infrastructure/calculations/loan_simulator.py",
  "finanze/infrastructure/controller/routes/simulate_loan.py",
  "finanze/application/use_cases/get_euribor_rates.py",
  "finanze/application/use_cases/forecast.py",
  "finanze/application/use_cases/update_contributions.py",
  "finanze/application/use_cases/update_position.py",
  "finanze/application/use_cases/manual_historic_common.py",
  "finanze/domain/investment_returns.py",
  "finanze/application/use_cases/add_manual_transaction.py",
  "finanze/application/use_cases/update_manual_transaction.py",
  "finanze/application/use_cases/delete_manual_transaction.py",
  "finanze/application/use_cases/settle_manual_investment.py",
  "finanze/application/use_cases/partial_amortize_manual_investment.py",
  "finanze/application/use_cases/unsettle_manual_investment.py",
  "finanze/application/use_cases/delete_manual_historic_entry.py",
  "finanze/application/use_cases/alternative_valuation_common.py",
  "finanze/application/use_cases/save_alternative_valuation.py",
  "finanze/application/use_cases/delete_alternative_valuation.py",
  "finanze/application/use_cases/get_historic.py",
  "finanze/application/use_cases/get_instruments.py",
  "finanze/application/use_cases/get_instrument_info.py",
  "finanze/application/use_cases/search_crypto_assets.py",
  "finanze/application/use_cases/get_crypto_asset_details.py",
  "finanze/application/use_cases/get_templates.py",
  "finanze/application/use_cases/create_template.py",
  "finanze/application/use_cases/update_template.py",
  "finanze/application/use_cases/delete_template.py",
  "finanze/application/use_cases/get_template_fields.py",
  "finanze/domain/use_cases/suggest_template_fields.py",
  "finanze/application/use_cases/suggest_template_fields.py",
  "finanze/application/use_cases/save_backup_settings.py",
  // Route handlers (original 9)
  "finanze/infrastructure/controller/routes/add_entity_login.py",
  "finanze/infrastructure/controller/routes/fetch_financial_data.py",
  "finanze/infrastructure/controller/routes/fetch_crypto_data.py",
  "finanze/infrastructure/controller/routes/import_file.py",
  "finanze/infrastructure/controller/routes/export_file.py",
  "finanze/infrastructure/controller/routes/connect_crypto_wallet.py",
  "finanze/infrastructure/controller/routes/derive_crypto_addresses.py",
  "finanze/infrastructure/controller/routes/upload_backup.py",
  "finanze/infrastructure/controller/routes/import_backup.py",
  // Route handlers (expanded lazy)
  "finanze/infrastructure/controller/routes/update_settings.py",
  "finanze/infrastructure/controller/routes/disconnect_entity.py",
  "finanze/infrastructure/controller/routes/update_crypto_wallet.py",
  "finanze/infrastructure/controller/routes/delete_crypto_wallet.py",
  "finanze/infrastructure/controller/routes/save_commodities.py",
  "finanze/infrastructure/controller/routes/connect_external_integration.py",
  "finanze/infrastructure/controller/routes/disconnect_external_integration.py",
  "finanze/infrastructure/controller/routes/complete_external_integration_connection.py",
  "finanze/infrastructure/controller/routes/connect_external_entity.py",
  "finanze/infrastructure/controller/routes/complete_external_entity_connection.py",
  "finanze/infrastructure/controller/routes/delete_external_entity.py",
  "finanze/infrastructure/controller/routes/get_available_external_entities.py",
  "finanze/infrastructure/controller/routes/save_periodic_flow.py",
  "finanze/infrastructure/controller/routes/update_periodic_flow.py",
  "finanze/infrastructure/controller/routes/delete_periodic_flow.py",
  "finanze/infrastructure/controller/routes/save_pending_flows.py",
  "finanze/infrastructure/controller/routes/create_real_estate.py",
  "finanze/infrastructure/controller/routes/update_real_estate.py",
  "finanze/infrastructure/controller/routes/delete_real_estate.py",
  "finanze/infrastructure/controller/routes/calculate_loan.py",
  "finanze/infrastructure/controller/routes/calculate_rental.py",
  "finanze/infrastructure/controller/routes/calculate_savings.py",
  "finanze/infrastructure/controller/routes/get_euribor_rates.py",
  "finanze/infrastructure/controller/routes/forecast.py",
  "finanze/infrastructure/controller/routes/update_contributions.py",
  "finanze/infrastructure/controller/routes/update_position.py",
  "finanze/infrastructure/controller/routes/add_manual_transaction.py",
  "finanze/infrastructure/controller/routes/update_manual_transaction.py",
  "finanze/infrastructure/controller/routes/delete_manual_transaction.py",
  "finanze/infrastructure/controller/routes/settle_manual_investment.py",
  "finanze/infrastructure/controller/routes/partial_amortize_manual_investment.py",
  "finanze/infrastructure/controller/routes/unsettle_manual_investment.py",
  "finanze/infrastructure/controller/routes/delete_manual_historic_entry.py",
  "finanze/infrastructure/controller/routes/save_alternative_valuation.py",
  "finanze/infrastructure/controller/routes/delete_alternative_valuation.py",
  "finanze/infrastructure/controller/routes/historic.py",
  "finanze/infrastructure/controller/routes/instruments.py",
  "finanze/infrastructure/controller/routes/instrument_details.py",
  "finanze/infrastructure/controller/routes/search_crypto_assets.py",
  "finanze/infrastructure/controller/routes/get_crypto_asset_details.py",
  "finanze/infrastructure/controller/routes/get_templates.py",
  "finanze/infrastructure/controller/routes/create_template.py",
  "finanze/infrastructure/controller/routes/update_template.py",
  "finanze/infrastructure/controller/routes/delete_template.py",
  "finanze/infrastructure/controller/routes/get_template_fields_route.py",
  "finanze/infrastructure/controller/routes/suggest_template_fields.py",
  "finanze/infrastructure/controller/routes/save_backup_settings.py",
  // Labeling, cashflow, and external labeling providers
  "finanze/domain/cashflow.py",
  "finanze/domain/use_cases/get_labels.py",
  "finanze/domain/use_cases/get_labeling_rules.py",
  "finanze/domain/use_cases/get_cashflow_summary.py",
  "finanze/domain/use_cases/get_recurring_movements.py",
  "finanze/domain/use_cases/ignore_recurring_movement.py",
  "finanze/application/ports/label_port.py",
  "finanze/application/ports/labeling_rule_port.py",
  "finanze/application/ports/ignored_recurring_movement_port.py",
  "finanze/infrastructure/labeling/",
  "finanze/infrastructure/client/ai/",
  "finanze/infrastructure/ai_import/ai_import_extractor_adapter.py",
  "finanze/infrastructure/ai_import/import_document.py",
  "finanze/infrastructure/ai_import/import_schema.py",
  "finanze/infrastructure/ai_import/capacitor_pdf_page_renderer.py",
  "finanze/infrastructure/repository/labeling/label_repository.py",
  "finanze/infrastructure/repository/labeling/labeling_rule_repository.py",
  "finanze/infrastructure/repository/labeling/queries.py",
  "finanze/infrastructure/repository/labeling/transaction_label_repository.py",
  "finanze/infrastructure/repository/cashflow/",
  "finanze/application/use_cases/get_labels.py",
  "finanze/application/use_cases/get_labeling_rules.py",
  "finanze/application/use_cases/get_cashflow_summary.py",
  "finanze/application/use_cases/get_recurring_movements.py",
  "finanze/application/use_cases/create_label.py",
  "finanze/application/use_cases/update_label.py",
  "finanze/application/use_cases/delete_label.py",
  "finanze/application/use_cases/create_labeling_rule.py",
  "finanze/application/use_cases/update_labeling_rule.py",
  "finanze/application/use_cases/delete_labeling_rule.py",
  "finanze/application/use_cases/preview_labeling_rule.py",
  "finanze/application/use_cases/relabel_transactions.py",
  "finanze/application/use_cases/update_transaction_labels.py",
  "finanze/application/use_cases/get_ai_providers.py",
  "finanze/application/use_cases/get_ai_models.py",
  "finanze/application/use_cases/validate_ai_model.py",
  "finanze/application/use_cases/get_ai_server_info.py",
  "finanze/infrastructure/controller/routes/get_labels.py",
  "finanze/infrastructure/controller/routes/get_labeling_rules.py",
  "finanze/infrastructure/controller/routes/cashflow_summary.py",
  "finanze/infrastructure/controller/routes/recurring_movements.py",
  "finanze/infrastructure/controller/routes/create_label.py",
  "finanze/infrastructure/controller/routes/update_label.py",
  "finanze/infrastructure/controller/routes/delete_label.py",
  "finanze/infrastructure/controller/routes/create_labeling_rule.py",
  "finanze/infrastructure/controller/routes/update_labeling_rule.py",
  "finanze/infrastructure/controller/routes/delete_labeling_rule.py",
  "finanze/infrastructure/controller/routes/preview_labeling_rule.py",
  "finanze/infrastructure/controller/routes/relabel_transactions.py",
  "finanze/infrastructure/controller/routes/update_transaction_labels.py",
  "finanze/infrastructure/controller/routes/get_ai_providers.py",
  "finanze/infrastructure/controller/routes/get_ai_models.py",
  "finanze/infrastructure/controller/routes/validate_ai_model.py",
  "finanze/infrastructure/controller/routes/get_ai_server_info.py",
  // Recurring movement ignore/restore writes
  "finanze/application/use_cases/ignore_recurring_movement.py",
  "finanze/application/use_cases/restore_recurring_movement.py",
  "finanze/infrastructure/controller/routes/ignore_recurring_movement.py",
  "finanze/infrastructure/controller/routes/restore_recurring_movement.py",
  // Saved share counts, splits and price history that hand-kept stocks and
  // funds follow; the background worker loads them too for the gains timeline
  "finanze/domain/gains_timeline.py",
  "finanze/application/ports/gains_timeline_port.py",
  "finanze/application/ports/instrument_history_provider.py",
  "finanze/application/ports/instrument_price_history_port.py",
  "finanze/infrastructure/repository/gains_timeline/",
  "finanze/infrastructure/repository/instrument_history/",
  // The price of an instrument on a day, from the same history cache
  "finanze/application/use_cases/instrument_history_common.py",
  "finanze/application/use_cases/known_price_history.py",
  "finanze/domain/instrument_price.py",
  "finanze/domain/use_cases/get_instrument_price.py",
  "finanze/application/use_cases/get_instrument_price.py",
  "finanze/infrastructure/controller/routes/instrument_price.py",
  // Where the stocks, ETFs and funds held are and what they do. The background
  // worker loads part of them too, as it is the one that looks for it. Its domain
  // is not here because the clients of the providers need it from the start
  "finanze/domain/stock_identity.py",
  "finanze/domain/use_cases/get_portfolio_exposure.py",
  "finanze/domain/use_cases/set_instrument_exposure.py",
  "finanze/application/ports/instrument_port.py",
  "finanze/application/ports/stock_identity_port.py",
  "finanze/application/use_cases/get_portfolio_exposure.py",
  "finanze/application/use_cases/set_instrument_exposure.py",
  "finanze/infrastructure/repository/instrument/",
  "finanze/infrastructure/controller/mappers/instrument_exposure_mapper.py",
  "finanze/infrastructure/controller/routes/portfolio_exposure.py",
  "finanze/infrastructure/controller/routes/set_instrument_exposure.py",
  // The dividends hand-kept stocks and funds paid that nobody recorded
  "finanze/domain/use_cases/find_manual_dividends.py",
  "finanze/domain/use_cases/record_manual_dividends.py",
  "finanze/domain/use_cases/discard_manual_dividend.py",
  "finanze/application/ports/discarded_suggestion_port.py",
  "finanze/application/ports/dividend_withholding_rules_port.py",
  "finanze/application/use_cases/find_manual_dividends.py",
  "finanze/application/use_cases/record_manual_dividends.py",
  "finanze/application/use_cases/discard_manual_dividend.py",
  "finanze/infrastructure/repository/suggestion/",
  "finanze/infrastructure/tax/",
  "finanze/infrastructure/controller/mappers/manual_dividend_mapper.py",
  "finanze/infrastructure/controller/routes/find_manual_dividends.py",
  "finanze/infrastructure/controller/routes/record_manual_dividends.py",
  "finanze/infrastructure/controller/routes/discard_manual_dividend.py",
  // The splits they went through that their shares do not show
  "finanze/domain/use_cases/find_manual_splits.py",
  "finanze/domain/use_cases/apply_manual_split.py",
  "finanze/domain/use_cases/discard_manual_split.py",
  "finanze/application/use_cases/manual_split_common.py",
  "finanze/application/use_cases/find_manual_splits.py",
  "finanze/application/use_cases/apply_manual_split.py",
  "finanze/application/use_cases/discard_manual_split.py",
  "finanze/infrastructure/controller/mappers/manual_split_mapper.py",
  "finanze/infrastructure/controller/routes/find_manual_splits.py",
  "finanze/infrastructure/controller/routes/apply_manual_split.py",
  "finanze/infrastructure/controller/routes/discard_manual_split.py",
  // The price of a metal on a day, from the published metal history
  "finanze/domain/commodity_price.py",
  "finanze/domain/use_cases/get_commodity_price.py",
  "finanze/application/use_cases/get_commodity_price.py",
  "finanze/infrastructure/controller/routes/commodity_price.py",
]

// Background worker (worker 2) module set. This list is ADDITIVE/independent of
// the core/lazy/deferred partition: the background worker has its own Pyodide
// filesystem and loads exactly these files to run the tracked quote/loan update
// use cases against the shared SQLite connection.
const BACKGROUND_PATTERNS = [
  "init_background.py",
  "mobile_requirements.py",
  "dataclass_code.py",
  "finanze/app_background.py",
  "finanze/logs.py",
  "finanze/version.py",
  "finanze/build_config.py",
  "finanze/domain/__init__.py",
  "finanze/domain/base.py",
  "finanze/domain/commodity.py",
  "finanze/domain/constants.py",
  "finanze/domain/crypto.py",
  "finanze/domain/crypto_chain.py",
  "finanze/domain/data_init.py",
  "finanze/domain/dezimal.py",
  "finanze/domain/earnings_expenses.py",
  "finanze/domain/entity.py",
  "finanze/domain/exception/",
  "finanze/domain/exchange_rate.py",
  "finanze/domain/external_integration.py",
  "finanze/domain/fetch_record.py",
  "finanze/domain/file_upload.py",
  "finanze/domain/global_position.py",
  "finanze/domain/instrument.py",
  "finanze/domain/instrument_code.py",
  "finanze/domain/instrument_exposure.py",
  "finanze/domain/stock_identity.py",
  "finanze/domain/loan_calculator.py",
  "finanze/domain/native_entities.py",
  "finanze/domain/native_entity.py",
  "finanze/domain/networth_timeline.py",
  "finanze/domain/gains_timeline.py",
  "finanze/domain/instrument_history.py",
  "finanze/domain/manual_entry_options.py",
  "finanze/domain/manual_deposit.py",
  "finanze/domain/manual_holdings.py",
  "finanze/domain/manual_lots.py",
  "finanze/domain/splits.py",
  "finanze/domain/trade_matching.py",
  "finanze/domain/money.py",
  "finanze/domain/payment_dates.py",
  "finanze/domain/platform.py",
  "finanze/domain/position_aggregation.py",
  "finanze/domain/profitability.py",
  "finanze/domain/public_key.py",
  "finanze/domain/real_estate.py",
  "finanze/domain/rental_calculator.py",
  "finanze/domain/settings.py",
  "finanze/domain/telemetry.py",
  "finanze/domain/tracking.py",
  "finanze/domain/transactions.py",
  "finanze/domain/user.py",
  "finanze/domain/virtual_data.py",
  "finanze/domain/use_cases/update_tracked_quotes.py",
  "finanze/domain/use_cases/update_tracked_loans.py",
  "finanze/domain/use_cases/get_networth_timeline.py",
  "finanze/domain/use_cases/get_gains_timeline.py",
  "finanze/domain/use_cases/update_instrument_profiles.py",
  "finanze/application/ports/alternative_valuation_port.py",
  "finanze/application/ports/config_port.py",
  "finanze/application/ports/crypto_asset_port.py",
  "finanze/application/ports/crypto_wallet_port.py",
  "finanze/application/ports/data_manager.py",
  "finanze/application/ports/datasource_backup_port.py",
  "finanze/application/ports/datasource_initiator.py",
  "finanze/application/ports/entity_port.py",
  "finanze/application/ports/error_reporter_port.py",
  "finanze/application/ports/exchange_rate_provider.py",
  "finanze/application/ports/exchange_rate_storage.py",
  "finanze/application/ports/instrument_info_provider.py",
  "finanze/application/ports/instrument_exposure_provider.py",
  "finanze/application/ports/instrument_port.py",
  "finanze/application/ports/stock_identity_port.py",
  "finanze/application/ports/loan_calculator_port.py",
  "finanze/application/ports/manual_position_data_port.py",
  "finanze/application/ports/position_port.py",
  "finanze/application/ports/networth_timeline_port.py",
  "finanze/application/ports/gains_timeline_port.py",
  "finanze/application/ports/instrument_history_provider.py",
  "finanze/application/ports/instrument_price_history_port.py",
  "finanze/application/ports/real_estate_port.py",
  "finanze/application/ports/telemetry_consent_port.py",
  "finanze/application/ports/tracked_updates_port.py",
  "finanze/application/ports/transaction_handler_port.py",
  "finanze/application/ports/virtual_import_registry.py",
  "finanze/application/use_cases/update_tracked_quotes.py",
  "finanze/application/use_cases/update_tracked_loans.py",
  "finanze/application/use_cases/update_instrument_profiles.py",
  "finanze/application/use_cases/get_networth_timeline.py",
  "finanze/application/use_cases/get_gains_timeline.py",
  "finanze/application/use_cases/instrument_history_common.py",
  "finanze/application/use_cases/known_price_history.py",
  "finanze/application/use_cases/manual_position_snapshot.py",
  "finanze/application/use_cases/position_snapshot_ids.py",
  "finanze/infrastructure/repository/db/",
  "finanze/infrastructure/repository/position/",
  "finanze/infrastructure/repository/alternatives/",
  "finanze/infrastructure/repository/virtual/",
  "finanze/infrastructure/repository/real_estate/",
  "finanze/infrastructure/repository/tracked_updates/",
  "finanze/infrastructure/repository/settings/",
  "finanze/infrastructure/config/base_config.py",
  "finanze/infrastructure/config/config_migrator.py",
  "finanze/infrastructure/config/versions/",
  "finanze/infrastructure/config/legacy_config_source.py",
  "finanze/infrastructure/config/capacitor_legacy_config_source.py",
  "finanze/infrastructure/repository/entity/entity_repository.py",
  "finanze/infrastructure/repository/entity/queries.py",
  "finanze/infrastructure/repository/networth_timeline/",
  "finanze/infrastructure/repository/gains_timeline/",
  "finanze/infrastructure/repository/instrument_history/",
  "finanze/infrastructure/repository/instrument/",
  "finanze/infrastructure/repository/crypto/",
  "finanze/infrastructure/repository/common/",
  "finanze/infrastructure/calculations/loan_calculator.py",
  "finanze/infrastructure/client/instrument/",
  "finanze/infrastructure/client/stock_profile/",
  "finanze/application/ports/metal_price_history_provider.py",
  "finanze/infrastructure/client/rates/metal/metal_history_dataset_client.py",
  "finanze/application/ports/historic_exchange_rate_provider.py",
  "finanze/infrastructure/client/rates/fx/",
  "finanze/infrastructure/client/dataset/",
  "finanze/infrastructure/client/http/",
  "finanze/infrastructure/file_storage/preference_exchange_storage.py",
  "finanze/infrastructure/telemetry/",
  "finanze/infrastructure/user_files/capacitor_data_manager.py",
  "finanze/infrastructure/user_files/user_data_manager.py",
]

const BACKGROUND_ONLY_PATTERNS = [
  "init_background.py",
  "finanze/app_background.py",
  "finanze/domain/use_cases/get_gains_timeline.py",
  "finanze/application/use_cases/get_gains_timeline.py",
  "finanze/infrastructure/controller/routes/gains_timeline.py",
  "finanze/domain/use_cases/update_instrument_profiles.py",
  "finanze/application/use_cases/update_instrument_profiles.py",
  "finanze/application/ports/instrument_exposure_provider.py",
  "finanze/infrastructure/controller/routes/update_instrument_profiles.py",
  "finanze/infrastructure/client/instrument/instrument_exposure_adapter.py",
  "finanze/infrastructure/client/stock_profile/",
]

function matchesPatterns(relativePath, patterns) {
  const normalized = relativePath.replace(/\\/g, "/")
  for (const pattern of patterns) {
    if (pattern.endsWith("/")) {
      if (
        normalized.startsWith(pattern) ||
        normalized.includes(`/${pattern}`)
      ) {
        return true
      }
    } else {
      if (
        normalized === pattern ||
        normalized.endsWith(`/${pattern}`) ||
        normalized.endsWith(pattern)
      ) {
        return true
      }
    }
  }
  return false
}

function isCoreFile(relativePath) {
  return matchesPatterns(relativePath, CORE_PATTERNS)
}

function isLazyFile(relativePath) {
  return matchesPatterns(relativePath, LAZY_PATTERNS)
}

function isBackgroundFile(relativePath) {
  return matchesPatterns(relativePath, BACKGROUND_PATTERNS)
}

function isBackgroundOnlyFile(relativePath) {
  return matchesPatterns(relativePath, BACKGROUND_ONLY_PATTERNS)
}

// Ensure destination exists
if (fs.existsSync(DEST_ROOT)) {
  fs.rmSync(DEST_ROOT, { recursive: true, force: true })
}
fs.mkdirSync(DEST_ROOT, { recursive: true })

// Helper to check if directory should be excluded (only for SOURCE_ROOT)
function isExcludedDir(filePath) {
  const relativePath = path.relative(SOURCE_ROOT, filePath)

  // Inclusion override
  for (const includeDir of INCLUDE_DIRS) {
    if (
      relativePath === includeDir ||
      relativePath.startsWith(`${includeDir}${path.sep}`) ||
      includeDir.startsWith(`${relativePath}${path.sep}`)
    ) {
      return false
    }
  }

  for (const excludedDir of EXCLUDED_DIRS) {
    if (
      relativePath.includes(excludedDir) ||
      relativePath.startsWith(excludedDir)
    ) {
      return true
    }
  }

  return false
}

function isUnderInclude(relativePath) {
  return INCLUDE_DIRS.some(
    includeDir =>
      relativePath === includeDir ||
      relativePath.startsWith(`${includeDir}${path.sep}`),
  )
}

// Helper to check if file/cache should be excluded (applies to all roots)
function isExcludedFile(filePath) {
  // Check cache directories (always excluded)
  for (const cacheDir of CACHE_DIRS) {
    if (
      filePath.includes(`${path.sep}${cacheDir}${path.sep}`) ||
      filePath.includes(`${path.sep}${cacheDir}`)
    ) {
      return true
    }
  }

  // Check extensions (always excluded)
  const ext = path.extname(filePath)
  if (EXCLUDED_EXTENSIONS.includes(ext)) {
    return true
  }

  return false
}

// Collect files
const coreFileList = []
const deferredFileList = []
const lazyFileList = []
const backgroundFileList = []

function copyRecursive(source, dest, rootPath, isCustom = false) {
  if (!fs.existsSync(source)) return

  const stats = fs.statSync(source)
  if (stats.isDirectory()) {
    // Always skip cache directories
    if (isExcludedFile(source)) return

    // Only apply directory exclusions to SOURCE_ROOT, not custom
    if (!isCustom && isExcludedDir(source)) return

    if (!fs.existsSync(dest)) {
      fs.mkdirSync(dest, { recursive: true })
    }

    const files = fs.readdirSync(source)
    for (const file of files) {
      copyRecursive(
        path.join(source, file),
        path.join(dest, file),
        rootPath,
        isCustom,
      )
    }
  } else {
    // Always check file exclusions (extensions, cache)
    if (isExcludedFile(source)) return

    // Check specific file exclusions (only for SOURCE_ROOT)
    if (!isCustom) {
      const fileName = path.basename(source)
      if (EXCLUDED_FILES.includes(fileName)) return

      const rel = path.relative(SOURCE_ROOT, source)
      const underExcluded = EXCLUDED_DIRS.some(
        dir => rel === dir || rel.startsWith(`${dir}${path.sep}`),
      )
      if (underExcluded && !isUnderInclude(rel)) return
      if (matchesPatterns(rel, EXCLUDED_PATHS)) return
    }

    // Only copy python files or strictly necessary data files
    if (!source.endsWith(".py") && !source.endsWith(".pkl")) return

    // Exclude connection-related files in store builds
    if (!INCLUDE_CONNECTIONS) {
      const relToCheck = isCustom
        ? path.relative(CUSTOM_PYTHON_ROOT, source)
        : path.relative(SOURCE_ROOT, source)
      if (matchesPatterns(relToCheck, CONNECTION_EXCLUDED_PATTERNS)) return
    }

    fs.copyFileSync(source, dest)

    // Add to manifest (path relative to DEST_ROOT)
    const relativeToDest = path.relative(DEST_ROOT, dest)
    if (isCoreFile(relativeToDest)) {
      coreFileList.push(relativeToDest)
    } else if (isLazyFile(relativeToDest)) {
      lazyFileList.push(relativeToDest)
    } else if (!isBackgroundOnlyFile(relativeToDest)) {
      deferredFileList.push(relativeToDest)
    }

    // Background worker manifest is additive (independent of the above buckets).
    if (isBackgroundFile(relativeToDest)) {
      backgroundFileList.push(relativeToDest)
    }
  }
}

function copyWheels(sourceDir, destDir) {
  if (!fs.existsSync(sourceDir)) return
  fs.mkdirSync(destDir, { recursive: true })

  const entries = fs.readdirSync(sourceDir)
  for (const entry of entries) {
    const srcPath = path.join(sourceDir, entry)
    const stat = fs.statSync(srcPath)
    if (!stat.isFile()) continue

    // Keep it simple: copy wheels only.
    if (!entry.endsWith(".whl")) continue

    const dstPath = path.join(destDir, entry)
    fs.copyFileSync(srcPath, dstPath)
  }
}

function copyPyodideAssets(sourceDir, destDir) {
  if (!fs.existsSync(sourceDir)) return
  fs.mkdirSync(destDir, { recursive: true })

  const entries = fs.readdirSync(sourceDir)
  for (const entry of entries) {
    const srcPath = path.join(sourceDir, entry)
    const stat = fs.statSync(srcPath)
    if (stat.isDirectory()) {
      copyPyodideAssets(srcPath, path.join(destDir, entry))
    } else if (stat.isFile()) {
      fs.copyFileSync(srcPath, path.join(destDir, entry))
    }
  }
}

function resolvePython() {
  const virtualEnv = process.env.VIRTUAL_ENV
  if (virtualEnv) {
    const venvPython = path.join(virtualEnv, "bin", "python")
    if (fs.existsSync(venvPython)) return venvPython
  }
  return process.env.PYTHON || "python"
}

function minifyPythonFiles(destRoot) {
  if (process.env.FINANZE_PYTHON_MINIFY === "0") return

  const python = resolvePython()
  const result = spawnSync(python, [MINIFY_SCRIPT, destRoot], {
    stdio: "inherit",
  })
  if (result.status !== 0) {
    throw new Error(
      `Python minification failed with ${python} (exit code: ${result.status ?? "unknown"}). Install dev requirements (python-minifier) or set FINANZE_PYTHON_MINIFY=0 to skip.`,
    )
  }
}

function readRequirementsFile(filePath) {
  if (!fs.existsSync(filePath)) return []

  const lines = fs
    .readFileSync(filePath, "utf8")
    .split("\n")
    .map(l => l.trim())
    .filter(l => l.length > 0 && !l.startsWith("#"))

  return lines
}

function generateWheelsManifestPy(destPythonDir, wheelsDir) {
  const jsonManifestPath = path.join(wheelsDir, "manifest.json")
  if (!fs.existsSync(jsonManifestPath)) return

  const payload = JSON.parse(fs.readFileSync(jsonManifestPath, "utf8"))
  const allWheels = Array.isArray(payload?.LOCAL_WHEELS)
    ? payload.LOCAL_WHEELS
    : []

  const coreWheelsReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-core.txt"),
  )
  const deferredWheelsReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-deferred.txt"),
  )
  const lazyWheelsReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-lazy.txt"),
  )
  const corePyodideReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-pyodide-core.txt"),
  )
  const deferredPyodideReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-pyodide-deferred.txt"),
  )
  const lazyPyodideReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-pyodide-lazy.txt"),
  )

  const backgroundWheelsReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-background.txt"),
  )
  const backgroundPyodideReqs = readRequirementsFile(
    path.resolve(__dirname, "../requirements-pyodide-background.txt"),
  )

  const lockPath = path.join(PYODIDE_ROOT, "pyodide-lock.json")
  const lockedPackages = fs.existsSync(lockPath)
    ? Object.values(JSON.parse(fs.readFileSync(lockPath, "utf8")).packages)
    : []

  // Pyodide loads its packages by name, in the only version it ships
  function pyodidePackageNames(reqs) {
    return reqs.map(req => {
      const [name, version] = req.split("==").map(part => part.trim())
      const locked = lockedPackages.find(pkg => pkg.name === name)
      if (version && locked && locked.version !== version) {
        throw new Error(
          `${name} is pinned to ${version}, but Pyodide ships ${locked.version}.`,
        )
      }
      return name
    })
  }

  function extractPackageName(req) {
    return req.split("==")[0].split(">=")[0].split("<=")[0].toLowerCase()
  }

  function wheelMatchesReqs(wheelFile, reqs) {
    const reqNames = reqs.map(extractPackageName)
    const wheelLower = wheelFile.toLowerCase()
    return reqNames.some(name => wheelLower.startsWith(name.replace(/-/g, "_")))
  }

  const coreWheels = allWheels.filter(w => wheelMatchesReqs(w, coreWheelsReqs))
  const deferredWheels = allWheels.filter(w =>
    wheelMatchesReqs(w, deferredWheelsReqs),
  )
  const lazyWheels = allWheels.filter(w => wheelMatchesReqs(w, lazyWheelsReqs))

  const backgroundWheels = allWheels.filter(w =>
    wheelMatchesReqs(w, backgroundWheelsReqs),
  )

  const lines = []
  lines.push("# Generated by scripts/bundle-python.js. DO NOT EDIT.")
  lines.push("")

  lines.push("LOCAL_WHEELS_CORE = [")
  for (const f of coreWheels) {
    lines.push(`    "/python/wheels/${f}",`)
  }
  lines.push("]")
  lines.push("")

  lines.push("LOCAL_WHEELS_DEFERRED = [")
  for (const f of deferredWheels) {
    lines.push(`    "/python/wheels/${f}",`)
  }
  lines.push("]")
  lines.push("")

  lines.push("LOCAL_WHEELS_LAZY = [")
  for (const f of lazyWheels) {
    lines.push(`    "/python/wheels/${f}",`)
  }
  lines.push("]")
  lines.push("")

  lines.push("LOCAL_WHEELS_BACKGROUND = [")
  for (const f of backgroundWheels) {
    lines.push(`    "/python/wheels/${f}",`)
  }
  lines.push("]")
  lines.push("")

  lines.push("PYODIDE_PACKAGES_CORE = [")
  for (const name of pyodidePackageNames(corePyodideReqs)) {
    lines.push(`    ${JSON.stringify(name)},`)
  }
  lines.push("]")
  lines.push("")

  lines.push("PYODIDE_PACKAGES_DEFERRED = [")
  for (const name of pyodidePackageNames(deferredPyodideReqs)) {
    lines.push(`    ${JSON.stringify(name)},`)
  }
  lines.push("]")
  lines.push("")

  lines.push("PYODIDE_PACKAGES_LAZY = [")
  for (const name of pyodidePackageNames(lazyPyodideReqs)) {
    lines.push(`    ${JSON.stringify(name)},`)
  }
  lines.push("]")
  lines.push("")

  lines.push("PYODIDE_PACKAGES_BACKGROUND = [")
  for (const name of pyodidePackageNames(backgroundPyodideReqs)) {
    lines.push(`    ${JSON.stringify(name)},`)
  }
  lines.push("]")
  lines.push("")

  fs.writeFileSync(
    path.join(destPythonDir, "wheels_manifest.py"),
    lines.join("\n"),
    "utf8",
  )
}

if (!fs.existsSync(path.join(SOURCE_ROOT, "application"))) {
  throw new Error(`Python backend not found at ${SOURCE_ROOT}`)
}
console.log(`Bundling Python modules from ${SOURCE_ROOT} to ${DEST_ROOT}...`)

copyRecursive(SOURCE_ROOT, path.join(DEST_ROOT, "finanze"), DEST_ROOT)

if (fs.existsSync(CUSTOM_PYTHON_ROOT)) {
  console.log(`Bundling custom Python modules from ${CUSTOM_PYTHON_ROOT}...`)
  copyRecursive(CUSTOM_PYTHON_ROOT, DEST_ROOT, DEST_ROOT, true)
}

if (fs.existsSync(WHEELS_ROOT)) {
  console.log(
    `Bundling Python wheels from ${WHEELS_ROOT} to ${DEST_WHEELS_ROOT}...`,
  )
  copyWheels(WHEELS_ROOT, DEST_WHEELS_ROOT)
  generateWheelsManifestPy(DEST_ROOT, WHEELS_ROOT)
  coreFileList.push("wheels_manifest.py")
  backgroundFileList.push("wheels_manifest.py")
}

if (fs.existsSync(PYODIDE_ROOT)) {
  console.log(
    `Bundling Pyodide assets from ${PYODIDE_ROOT} to ${DEST_PYODIDE_ROOT}...`,
  )
  if (fs.existsSync(DEST_PYODIDE_ROOT)) {
    fs.rmSync(DEST_PYODIDE_ROOT, { recursive: true, force: true })
  }
  copyPyodideAssets(PYODIDE_ROOT, DEST_PYODIDE_ROOT)
}

minifyPythonFiles(DEST_ROOT)

fs.writeFileSync(
  path.join(DEST_ROOT, "finanze", "build_config.py"),
  `INCLUDE_CONNECTIONS = ${INCLUDE_CONNECTIONS ? "True" : "False"}\n`,
  "utf8",
)
coreFileList.push("finanze/build_config.py")
backgroundFileList.push("finanze/build_config.py")

// What both workers use goes in bundles of its own, so it ships only once
const backgroundFiles = new Set(backgroundFileList)
const mainStages = {
  core: new Set(coreFileList),
  deferred: new Set(deferredFileList),
  lazy: new Set(lazyFileList),
}
let bundles = {}
for (const [stage, files] of Object.entries(mainStages)) {
  bundles[stage] = [...files].filter(file => !backgroundFiles.has(file))
  bundles[`${stage}_shared`] = [...files].filter(file =>
    backgroundFiles.has(file),
  )
}
bundles.background = [...backgroundFiles].filter(
  file => !Object.values(mainStages).some(files => files.has(file)),
)

const precompile = process.env.FINANZE_PYTHON_PRECOMPILE !== "0"
if (precompile && fs.existsSync(DEST_PYODIDE_ROOT)) {
  bundles = await saveDataclassCode({
    destRoot: DEST_ROOT,
    pyodideRoot: DEST_PYODIDE_ROOT,
    bundles,
  })
}

await writeModuleBundles({
  destRoot: DEST_ROOT,
  pyodideRoot: DEST_PYODIDE_ROOT,
  wheelsRoot: DEST_WHEELS_ROOT,
  bundles,
  precompile,
})

// The app reads the bundles, so the loose files would only take up space
for (const entry of fs.readdirSync(DEST_ROOT)) {
  if (entry.startsWith("bundle_") || entry === "wheels") continue
  fs.rmSync(path.join(DEST_ROOT, entry), { recursive: true, force: true })
}

console.log(
  `Bundles written to ${DEST_ROOT}: ${Object.entries(bundles)
    .map(([name, files]) => `${files.length} ${name}`)
    .join(", ")} files.`,
)

// The backends started to save their dataclasses leave timers behind
process.exit()
