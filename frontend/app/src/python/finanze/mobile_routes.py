from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from infrastructure.controller.router import Router
    from finanze.app_core import MobileAppCore
    from finanze.app_deferred import DeferredComponents
    from finanze.app_lazy import LazyComponents


def _setup_routes(router: "Router", routes: list[tuple]):
    module_cache: dict[str, object] = {}

    def bind(module_name: str, func_name: str, *deps):
        if module_name not in module_cache:
            module_cache[module_name] = import_module(
                f"infrastructure.controller.routes.{module_name}"
            )
        func = getattr(module_cache[module_name], func_name)

        async def handler(_req):
            view_args = getattr(_req, "view_args", None) or {}
            return await func(*deps, **view_args)

        return handler

    for method, path, module_name, func_name, dep in routes:
        router.add(method, path, bind(module_name, func_name, dep))


def setup_core_routes(router: "Router", core: "MobileAppCore") -> None:
    routes = [
        ("GET", "/api/v1/status", "get_status", "status", core.status),
        (
            "GET",
            "/api/v1/telemetry/consent",
            "get_telemetry_consent",
            "get_telemetry_consent",
            core.get_telemetry_consent,
        ),
        (
            "POST",
            "/api/v1/telemetry/consent",
            "update_telemetry_consent",
            "update_telemetry_consent",
            core.update_telemetry_consent,
        ),
    ]
    _setup_routes(router, routes)


def setup_deferred_routes(router: "Router", deferred: "DeferredComponents") -> None:
    d = deferred

    routes = [
        ("POST", "/api/v1/login", "user_login", "user_login", d.login),
        ("POST", "/api/v1/signup", "register_user", "register_user", d.register),
        ("GET", "/api/v1/settings", "get_settings", "get_settings", d.get_settings),
        (
            "POST",
            "/api/v1/change-password",
            "change_user_password",
            "change_user_password",
            d.change_pw,
        ),
        ("POST", "/api/v1/logout", "logout", "logout", d.logout),
        (
            "GET",
            "/api/v1/entities",
            "get_available_sources",
            "get_available_sources",
            d.get_avail_sources,
        ),
        ("GET", "/api/v1/positions", "positions", "positions", d.get_pos),
        (
            "GET",
            "/api/v1/contributions",
            "contributions",
            "contributions",
            d.get_contrib,
        ),
        ("GET", "/api/v1/transactions", "transactions", "transactions", d.get_tx),
        (
            "GET",
            "/api/v1/exchange-rates",
            "exchange_rates",
            "exchange_rates",
            d.get_ex_rates,
        ),
        ("GET", "/api/v1/events", "get_money_events", "get_money_events", d.get_events),
        (
            "GET",
            "/api/v1/integrations",
            "get_external_integrations",
            "get_external_integrations",
            d.get_integrations,
        ),
        (
            "GET",
            "/api/v1/flows/periodic",
            "get_periodic_flows",
            "get_periodic_flows",
            d.get_periodic,
        ),
        (
            "GET",
            "/api/v1/flows/pending",
            "get_pending_flows",
            "get_pending_flows",
            d.query_pending,
        ),
        (
            "GET",
            "/api/v1/real-estate",
            "list_real_estate",
            "list_real_estate",
            d.list_re,
        ),
        ("GET", "/api/v1/cloud/backup", "get_backups", "get_backups", d.get_backups),
        (
            "POST",
            "/api/v1/cloud/auth",
            "handle_cloud_auth",
            "handle_cloud_auth",
            d.handle_cloud,
        ),
        ("GET", "/api/v1/cloud/auth", "get_cloud_auth", "get_cloud_auth", d.get_cloud),
        (
            "GET",
            "/api/v1/cloud/backup/settings",
            "get_backup_settings",
            "get_backup_settings",
            d.get_bkp_settings,
        ),
    ]

    _setup_routes(router, routes)


def setup_lazy_routes(router: "Router", lazy: "LazyComponents") -> None:
    from finanze.build_config import INCLUDE_CONNECTIONS

    lz = lazy

    routes = []

    if INCLUDE_CONNECTIONS:
        routes += [
            (
                "POST",
                "/api/v1/entities/login",
                "add_entity_login",
                "add_entity_login",
                lz.add_entity_creds,
            ),
            (
                "POST",
                "/api/v1/data/fetch/financial",
                "fetch_financial_data",
                "fetch_financial_data",
                lz.fetch_financial,
            ),
            (
                "POST",
                "/api/v1/data/fetch/crypto",
                "fetch_crypto_data",
                "fetch_crypto_data",
                lz.fetch_crypto,
            ),
            (
                "POST",
                "/api/v1/crypto-wallet",
                "connect_crypto_wallet",
                "connect_crypto_wallet",
                lz.conn_crypto,
            ),
            (
                "DELETE",
                "/api/v1/entities/login",
                "disconnect_entity",
                "disconnect_entity",
                lz.disconnect_entity,
            ),
            (
                "POST",
                "/api/v1/entities/login/cancel",
                "cancel_entity_login",
                "cancel_entity_login",
                lz.cancel_entity_login,
            ),
            (
                "GET",
                "/api/v1/entities/external/candidates",
                "get_available_external_entities",
                "get_available_external_entities",
                lz.get_external_candidates,
            ),
            (
                "POST",
                "/api/v1/entities/external",
                "connect_external_entity",
                "connect_external_entity",
                lz.conn_external_entity,
            ),
            (
                "GET",
                "/api/v1/entities/external/complete",
                "complete_external_entity_connection",
                "complete_external_entity_connection",
                lz.complete_external_entity,
            ),
            (
                "DELETE",
                "/api/v1/entities/external/<external_entity_id>",
                "delete_external_entity",
                "delete_external_entity",
                lz.del_external_entity,
            ),
            (
                "POST",
                "/api/v1/data/fetch/external/<external_entity_id>",
                "fetch_external_financial_data",
                "fetch_external_financial_data",
                lz.fetch_external,
            ),
            (
                "GET",
                "/api/v1/market-forecast/pnl",
                "market_forecast_pnl",
                "market_forecast_pnl",
                lz.get_market_forecast_pnl,
            ),
            (
                "GET",
                "/api/v1/market-forecast/closed-positions",
                "market_forecast_closed_positions",
                "market_forecast_closed_positions",
                lz.get_market_forecast_closed_positions,
            ),
        ]

    routes += [
        ("GET", "/api/v1/labels", "get_labels", "get_labels", lz.get_labels),
        (
            "GET",
            "/api/v1/labeling/rules",
            "get_labeling_rules",
            "get_labeling_rules",
            lz.get_labeling_rules,
        ),
        (
            "GET",
            "/api/v1/cashflow",
            "cashflow_summary",
            "cashflow_summary",
            lz.get_cashflow,
        ),
        (
            "GET",
            "/api/v1/cashflow/recurring",
            "recurring_movements",
            "recurring_movements",
            lz.get_recurring,
        ),
        (
            "GET",
            "/api/v1/crypto-wallet/derivate",
            "derive_crypto_addresses",
            "derive_crypto_addresses",
            lz.derive_crypto,
        ),
        (
            "POST",
            "/api/v1/data/import/file",
            "import_file",
            "import_file_route",
            lz.import_file,
        ),
        (
            "POST",
            "/api/v1/data/export/file",
            "export_file",
            "export_file",
            lz.export_file,
        ),
        (
            "POST",
            "/api/v1/cloud/backup/upload",
            "upload_backup",
            "upload_backup",
            lz.upload_backup,
        ),
        (
            "POST",
            "/api/v1/cloud/backup/import",
            "import_backup",
            "import_backup",
            lz.import_backup,
        ),
        (
            "POST",
            "/api/v1/settings",
            "update_settings",
            "update_settings",
            lz.update_settings,
        ),
        (
            "PUT",
            "/api/v1/crypto-wallet",
            "update_crypto_wallet",
            "update_crypto_wallet",
            lz.up_crypto,
        ),
        (
            "DELETE",
            "/api/v1/crypto-wallet/<wallet_connection_id>",
            "delete_crypto_wallet",
            "delete_crypto_wallet",
            lz.del_crypto,
        ),
        (
            "GET",
            "/api/v1/crypto-wallet/addresses",
            "get_crypto_wallet_addresses",
            "get_crypto_wallet_addresses",
            lz.get_wallet_addrs,
        ),
        (
            "POST",
            "/api/v1/commodities",
            "save_commodities",
            "save_commodities",
            lz.save_commodities,
        ),
        (
            "POST",
            "/api/v1/integrations/<integration_id>",
            "connect_external_integration",
            "connect_external_integration",
            lz.conn_integration,
        ),
        (
            "DELETE",
            "/api/v1/integrations/<integration_id>",
            "disconnect_external_integration",
            "disconnect_external_integration",
            lz.disconn_integration,
        ),
        (
            "POST",
            "/api/v1/integrations/<integration_id>/oauth/complete",
            "complete_external_integration_connection",
            "complete_external_integration_connection",
            lz.complete_integration,
        ),
        (
            "POST",
            "/api/v1/flows/periodic",
            "save_periodic_flow",
            "save_periodic_flow",
            lz.save_periodic,
        ),
        (
            "PUT",
            "/api/v1/flows/periodic",
            "update_periodic_flow",
            "update_periodic_flow",
            lz.up_periodic,
        ),
        (
            "DELETE",
            "/api/v1/flows/periodic/<flow_id>",
            "delete_periodic_flow",
            "delete_periodic_flow",
            lz.del_periodic,
        ),
        (
            "POST",
            "/api/v1/flows/pending",
            "save_pending_flow",
            "save_pending_flow",
            lz.save_pending,
        ),
        (
            "PUT",
            "/api/v1/flows/pending",
            "update_pending_flow",
            "update_pending_flow",
            lz.up_pending,
        ),
        (
            "DELETE",
            "/api/v1/flows/pending/<flow_id>",
            "delete_pending_flow",
            "delete_pending_flow",
            lz.del_pending,
        ),
        (
            "POST",
            "/api/v1/flows/pending/settle",
            "settle_pending_flow",
            "settle_pending_flow",
            lz.settle_pending,
        ),
        (
            "POST",
            "/api/v1/real-estate",
            "create_real_estate",
            "create_real_estate",
            lz.create_re,
        ),
        (
            "PUT",
            "/api/v1/real-estate",
            "update_real_estate",
            "update_real_estate",
            lz.up_re,
        ),
        (
            "DELETE",
            "/api/v1/real-estate/<real_estate_id>",
            "delete_real_estate",
            "delete_real_estate",
            lz.del_re,
        ),
        (
            "POST",
            "/api/v1/calculation/loan",
            "calculate_loan",
            "calculate_loan",
            lz.calc_loan,
        ),
        (
            "POST",
            "/api/v1/calculations/savings",
            "calculate_savings",
            "calculate_savings",
            lz.calc_savings,
        ),
        (
            "GET",
            "/api/v1/rates/euribor",
            "get_euribor_rates",
            "get_euribor_rates",
            lz.get_euribor,
        ),
        (
            "GET",
            "/api/v1/benchmarks/<benchmark_id>/history",
            "benchmark_history",
            "benchmark_history",
            lz.get_benchmark_history,
        ),
        ("GET", "/api/v1/goals", "get_goals", "get_goals", lz.get_goals),
        ("POST", "/api/v1/goals", "create_goal", "create_goal", lz.create_goal),
        (
            "PUT",
            "/api/v1/goals/<goal_id>",
            "update_goal",
            "update_goal",
            lz.update_goal,
        ),
        (
            "DELETE",
            "/api/v1/goals/<goal_id>",
            "delete_goal",
            "delete_goal",
            lz.delete_goal,
        ),
        ("POST", "/api/v1/forecast", "forecast", "forecast", lz.forecast),
        (
            "POST",
            "/api/v1/data/manual/contributions",
            "update_contributions",
            "update_contributions",
            lz.up_contrib,
        ),
        (
            "POST",
            "/api/v1/data/manual/positions",
            "update_position",
            "update_position",
            lz.up_pos,
        ),
        (
            "POST",
            "/api/v1/data/manual/transactions",
            "add_manual_transaction",
            "add_manual_transaction",
            lz.add_manual_tx,
        ),
        (
            "PUT",
            "/api/v1/data/manual/transactions/<tx_id>",
            "update_manual_transaction",
            "update_manual_transaction",
            lz.up_manual_tx,
        ),
        (
            "DELETE",
            "/api/v1/data/manual/transactions/<tx_id>",
            "delete_manual_transaction",
            "delete_manual_transaction",
            lz.del_manual_tx,
        ),
        (
            "POST",
            "/api/v1/data/manual/investments/settle",
            "settle_manual_investment",
            "settle_manual_investment",
            lz.settle_manual_inv,
        ),
        (
            "POST",
            "/api/v1/data/manual/deposits/settle",
            "settle_manual_deposit",
            "settle_manual_deposit",
            lz.settle_manual_deposit,
        ),
        (
            "GET",
            "/api/v1/data/manual/deposits/<entry_id>/transactions",
            "get_manual_deposit_transactions",
            "get_manual_deposit_transactions",
            lz.get_manual_deposit_txs,
        ),
        (
            "POST",
            "/api/v1/data/manual/holdings/trade",
            "manual_holdings",
            "trade_manual_position",
            lz.trade_manual_position,
        ),
        (
            "GET",
            "/api/v1/data/manual/holdings/<entry_id>/lots",
            "manual_holdings",
            "get_manual_holding_lots",
            lz.get_manual_holding_lots,
        ),
        (
            "POST",
            "/api/v1/data/manual/holdings/history",
            "manual_holdings",
            "complete_manual_history",
            lz.complete_manual_history,
        ),
        (
            "GET",
            "/api/v1/data/manual/holdings/transactions",
            "manual_holdings",
            "get_manual_holding_transactions",
            lz.get_manual_holding_txs,
        ),
        (
            "POST",
            "/api/v1/data/manual/investments/amortize",
            "partial_amortize_manual_investment",
            "partial_amortize_manual_investment",
            lz.partial_amortize_manual_inv,
        ),
        (
            "POST",
            "/api/v1/historic/<entry_id>/unsettle",
            "unsettle_manual_investment",
            "unsettle_manual_investment",
            lz.unsettle_manual_inv,
        ),
        (
            "DELETE",
            "/api/v1/historic/<entry_id>",
            "delete_manual_historic_entry",
            "delete_manual_historic_entry",
            lz.delete_manual_historic,
        ),
        ("GET", "/api/v1/historic", "historic", "get_historic", lz.get_historic),
        (
            "GET",
            "/api/v1/assets/instruments",
            "instruments",
            "instruments",
            lz.get_instruments,
        ),
        (
            "GET",
            "/api/v1/assets/instruments/details",
            "instrument_details",
            "instrument_details",
            lz.get_inst_info,
        ),
        (
            "GET",
            "/api/v1/assets/crypto",
            "search_crypto_assets",
            "search_crypto_assets",
            lz.search_crypto,
        ),
        (
            "GET",
            "/api/v1/assets/crypto/<asset_id>",
            "get_crypto_asset_details",
            "get_crypto_asset_details",
            lz.get_crypto_details,
        ),
        ("GET", "/api/v1/templates", "get_templates", "get_templates", lz.get_tmpl),
        (
            "POST",
            "/api/v1/templates",
            "create_template",
            "create_template",
            lz.create_tmpl,
        ),
        ("PUT", "/api/v1/templates", "update_template", "update_template", lz.up_tmpl),
        (
            "DELETE",
            "/api/v1/templates/<template_id>",
            "delete_template",
            "delete_template",
            lz.del_tmpl,
        ),
        (
            "GET",
            "/api/v1/templates/fields",
            "get_template_fields_route",
            "get_template_fields",
            lz.get_tmpl_fields,
        ),
        (
            "POST",
            "/api/v1/templates/suggest",
            "suggest_template_fields",
            "suggest_template_fields",
            lz.suggest_tmpl_fields,
        ),
        (
            "POST",
            "/api/v1/cloud/backup/settings",
            "save_backup_settings",
            "save_backup_settings",
            lz.save_bkp_settings,
        ),
        ("POST", "/api/v1/labels", "create_label", "create_label", lz.create_label),
        (
            "PUT",
            "/api/v1/labels/<label_id>",
            "update_label",
            "update_label",
            lz.update_label,
        ),
        (
            "DELETE",
            "/api/v1/labels/<label_id>",
            "delete_label",
            "delete_label",
            lz.delete_label,
        ),
        (
            "POST",
            "/api/v1/labeling/rules",
            "create_labeling_rule",
            "create_labeling_rule",
            lz.create_labeling_rule,
        ),
        (
            "POST",
            "/api/v1/labeling/rules/preview",
            "preview_labeling_rule",
            "preview_labeling_rule",
            lz.preview_labeling_rule,
        ),
        (
            "PUT",
            "/api/v1/labeling/rules/<rule_id>",
            "update_labeling_rule",
            "update_labeling_rule",
            lz.update_labeling_rule,
        ),
        (
            "DELETE",
            "/api/v1/labeling/rules/<rule_id>",
            "delete_labeling_rule",
            "delete_labeling_rule",
            lz.delete_labeling_rule,
        ),
        (
            "POST",
            "/api/v1/labeling/relabel",
            "relabel_transactions",
            "relabel_transactions",
            lz.relabel_transactions,
        ),
        (
            "GET",
            "/api/v1/ai/providers",
            "get_ai_providers",
            "get_ai_providers",
            lz.get_ai_providers,
        ),
        (
            "GET",
            "/api/v1/ai/providers/<provider_id>/models",
            "get_ai_models",
            "get_ai_models",
            lz.get_ai_models,
        ),
        (
            "POST",
            "/api/v1/ai/models/validate",
            "validate_ai_model",
            "validate_ai_model",
            lz.validate_ai_model,
        ),
        (
            "GET",
            "/api/v1/ai/providers/<provider_id>/server",
            "get_ai_server_info",
            "get_ai_server_info",
            lz.get_ai_server_info,
        ),
        (
            "PUT",
            "/api/v1/transactions/<tx_id>/labels",
            "update_transaction_labels",
            "update_transaction_labels",
            lz.update_transaction_labels,
        ),
        (
            "POST",
            "/api/v1/cashflow/recurring/ignored",
            "ignore_recurring_movement",
            "ignore_recurring_movement",
            lz.ignore_recurring_movement,
        ),
        (
            "DELETE",
            "/api/v1/cashflow/recurring/ignored/<ignored_id>",
            "restore_recurring_movement",
            "restore_recurring_movement",
            lz.restore_recurring_movement,
        ),
    ]

    _setup_routes(router, routes)
