import ast
import asyncio
import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.get_cashflow_summary import GetCashflowSummaryImpl
from application.use_cases.get_labeling_rules import GetLabelingRulesImpl
from application.use_cases.get_labels import GetLabelsImpl
from application.use_cases.get_recurring_movements import GetRecurringMovementsImpl
from infrastructure.repository.cashflow.ignored_recurring_movement_repository import (
    IgnoredRecurringMovementRepository,
)
from infrastructure.repository.labeling.label_repository import LabelRepository
from infrastructure.repository.labeling.labeling_rule_repository import (
    LabelingRuleRepository,
)

MOBILE_ROOT = Path(__file__).resolve().parents[2] / "frontend/app/src/python/finanze"
FEATURE_COMPONENTS = {
    component.__name__: component
    for component in (
        LabelRepository,
        LabelingRuleRepository,
        IgnoredRecurringMovementRepository,
        GetLabelsImpl,
        GetLabelingRulesImpl,
        GetCashflowSummaryImpl,
        GetRecurringMovementsImpl,
    )
}
FEATURE_ROUTES = {
    "/api/v1/labels": "get_labels",
    "/api/v1/labeling/rules": "get_labeling_rules",
    "/api/v1/cashflow": "get_cashflow",
    "/api/v1/cashflow/recurring": "get_recurring",
}


def _load_mobile_module(name):
    spec = importlib.util.spec_from_file_location(name, MOBILE_ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mock_components(monkeypatch):
    constructors = {}
    for name in ("app_deferred", "app_lazy"):
        tree = ast.parse((MOBILE_ROOT / f"{name}.py").read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            if not node.module.startswith(
                ("application.", "infrastructure.", "finanze.infrastructure.")
            ):
                continue
            module = ModuleType(node.module)
            for alias in node.names:
                constructor = constructors.setdefault(
                    alias.name,
                    MagicMock(
                        name=alias.name,
                        wraps=FEATURE_COMPONENTS.get(alias.name),
                    ),
                )
                setattr(module, alias.name, constructor)
            monkeypatch.setitem(sys.modules, node.module, module)

    for name in ("PreferenceExchangeRateStorage", "CryptoAssetInfoClient"):
        constructors[name].return_value.initialize = AsyncMock()
    constructors["GetExchangeRatesImpl"].return_value.execute = AsyncMock()
    monkeypatch.setitem(
        sys.modules,
        "finanze.startup_exchange_rates",
        _load_mobile_module("startup_exchange_rates"),
    )
    monkeypatch.setattr("domain.position_aggregation.add_extensions", lambda: None)
    return constructors


@pytest.fixture
def components(monkeypatch):
    config = ModuleType("finanze.build_config")
    monkeypatch.setitem(sys.modules, "finanze.build_config", config)
    constructors = _mock_components(monkeypatch)
    return SimpleNamespace(
        config=config,
        constructors=constructors,
        core=MagicMock(),
        deferred_module=_load_mobile_module("app_deferred"),
        lazy_module=_load_mobile_module("app_lazy"),
        routes_module=_load_mobile_module("mobile_routes"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("include_connections", [True, False])
async def test_feature_services_are_created_only_in_lazy(
    components, include_connections
):
    components.config.INCLUDE_CONNECTIONS = include_connections
    deferred = components.deferred_module.DeferredComponents(components.core)
    await deferred.initialize()

    for name in FEATURE_COMPONENTS:
        components.constructors[name].assert_not_called()
    for name in (
        *FEATURE_ROUTES.values(),
        "label_repo",
        "labeling_rule_repo",
        "ignored_recurring_repo",
    ):
        assert not hasattr(deferred, name)

    lazy = components.lazy_module.LazyComponents(components.core, deferred)
    await lazy.initialize()

    for name in FEATURE_COMPONENTS:
        assert components.constructors[name].call_count == 1
    label_repo = lazy.get_labels._label_port
    rule_repo = lazy.get_labeling_rules._labeling_rule_port
    ignored_repo = lazy.get_recurring._ignored_port
    for repository in (label_repo, rule_repo, ignored_repo):
        assert repository._db_client is components.core.db_client
    assert lazy.get_cashflow._label_port is label_repo
    assert lazy.get_recurring._label_port is label_repo
    assert lazy.get_cashflow._transaction_port is deferred.tx_repo
    assert lazy.get_cashflow._auto_contributions_port is deferred.auto_repo
    assert lazy.get_recurring._periodic_flow_port is deferred.period_repo
    assert lazy.get_recurring._exchange_rate_storage is deferred.ex_storage

    labeler_args = components.constructors["TransactionLabelerAdapter"].call_args.kwargs
    assert labeler_args["label_port"] is label_repo
    assert labeler_args["labeling_rule_port"] is rule_repo
    components.constructors["CreateLabelImpl"].assert_called_once_with(label_repo)
    components.constructors["IgnoreRecurringMovementImpl"].assert_called_once_with(
        ignored_repo
    )
    components.constructors["RestoreRecurringMovementImpl"].assert_called_once_with(
        ignored_repo
    )
    goal_repo = components.constructors["GoalRepository"].return_value
    components.constructors["GetGoalsImpl"].assert_called_once_with(
        goal_repo, deferred.tx_repo, deferred.entity_repo, deferred.ex_storage
    )
    for name in ("CreateGoalImpl", "UpdateGoalImpl", "DeleteGoalImpl"):
        components.constructors[name].assert_called_once_with(goal_repo)
    saved_calculations = components.constructors["SavedCalculationRepository"]
    saved_calculations.assert_called_once_with(client=components.core.db_client)
    for name in (
        "GetSavedCalculationsImpl",
        "CreateSavedCalculationImpl",
        "UpdateSavedCalculationImpl",
        "DeleteSavedCalculationImpl",
    ):
        components.constructors[name].assert_called_once_with(
            saved_calculations.return_value
        )
    # benchmarks, the shares whose dividends are taxed apart, and the exchange
    # rates and metal prices of past days for suggested prices
    assert sorted(
        call.args[0]
        for call in components.constructors["MobileStaticDatasetStore"].call_args_list
    ) == ["benchmarks", "depositary-receipts", "fx", "metals"]
    components.constructors["BenchmarkDatasetClient"].assert_called_once_with(
        store=components.constructors["MobileStaticDatasetStore"].return_value
    )
    # gold is read from the same metal files as the prices of past days
    components.constructors["BenchmarkDataAdapter"].assert_called_once_with(
        components.constructors["BenchmarkDatasetClient"].return_value,
        components.constructors["MetalHistoryDatasetClient"].return_value,
    )
    components.constructors["GetBenchmarkHistoryImpl"].assert_called_once_with(
        components.constructors["BenchmarkDataAdapter"].return_value
    )
    # prices of a day come from the same history providers as the background
    # worker's gains timeline, justETF included
    components.constructors["InstrumentProviderAdapter"].assert_any_call(
        enabled_clients=["yf", "finect", "jeh"]
    )
    components.constructors["HistoricExchangeRateClient"].assert_called_once_with(
        store=components.constructors["MobileStaticDatasetStore"].return_value
    )
    components.constructors["GetInstrumentPriceImpl"].assert_called_once_with(
        components.constructors["InstrumentProviderAdapter"].return_value,
        components.constructors["InstrumentPriceHistorySQLRepository"].return_value,
        deferred.inst_provider,
        components.constructors["HistoricExchangeRateClient"].return_value,
        components.constructors["GainsTimelineSQLRepository"].return_value,
        components.constructors["CryptoPriceHistoryAdapter"].return_value,
    )
    # the dividends of ETFs come from extraETF first there too
    components.constructors["InstrumentProviderAdapter"].assert_any_call(
        enabled_clients=["yf", "ee", "tv"]
    )
    discarded_suggestions = components.constructors["DiscardedSuggestionRepository"]
    discarded_suggestions.assert_called_once_with(client=components.core.db_client)
    ledger = components.constructors["ManualHoldingLedger"].return_value
    components.constructors["FindManualDividendsImpl"].assert_called_once_with(
        ledger,
        deferred.tx_repo,
        discarded_suggestions.return_value,
        components.constructors["InstrumentProviderAdapter"].return_value,
        components.constructors["InstrumentPriceHistorySQLRepository"].return_value,
        components.constructors["HistoricExchangeRateClient"].return_value,
        components.constructors["BundledDividendWithholdingRules"].return_value,
        deferred.settings_repository,
    )
    components.constructors["BundledDividendWithholdingRules"].assert_called_once_with(
        components.constructors["DepositaryReceiptDatasetClient"].return_value
    )
    components.constructors["RecordManualDividendsImpl"].assert_called_once_with(
        ledger,
        components.constructors["TransactionLabelerAdapter"].return_value,
        deferred.tx_handler,
    )
    components.constructors["DiscardManualDividendImpl"].assert_called_once_with(
        ledger, discarded_suggestions.return_value
    )
    components.constructors["FindManualSplitsImpl"].assert_called_once_with(
        ledger,
        deferred.position_repo,
        discarded_suggestions.return_value,
        components.constructors["InstrumentProviderAdapter"].return_value,
        components.constructors["InstrumentPriceHistorySQLRepository"].return_value,
    )
    components.constructors["ApplyManualSplitImpl"].assert_called_once_with(
        ledger,
        components.constructors["UpdatePositionImpl"].return_value,
        deferred.position_repo,
        deferred.virtual_repo,
        components.constructors["NetworthTimelineSQLRepository"].return_value,
        deferred.tx_handler,
    )
    components.constructors["DiscardManualSplitImpl"].assert_called_once_with(
        ledger, discarded_suggestions.return_value
    )
    components.constructors["MetalHistoryDatasetClient"].assert_called_once_with(
        store=components.constructors["MobileStaticDatasetStore"].return_value
    )
    components.constructors["GetCommodityPriceImpl"].assert_called_once_with(
        components.constructors["MetalHistoryDatasetClient"].return_value,
        components.constructors["HistoricExchangeRateClient"].return_value,
    )


@pytest.mark.parametrize("include_connections", [True, False])
def test_feature_routes_bind_lazy_services(
    components, monkeypatch, include_connections
):
    components.config.INCLUDE_CONNECTIONS = include_connections
    deferred_fields = {
        "login",
        "register",
        "get_settings",
        "change_pw",
        "logout",
        "get_avail_sources",
        "get_pos",
        "get_contrib",
        "get_tx",
        "get_ex_rates",
        "get_events",
        "get_integrations",
        "get_periodic",
        "query_pending",
        "list_re",
        "get_backups",
        "handle_cloud",
        "get_cloud",
        "get_bkp_settings",
    }
    deferred = SimpleNamespace(**{name: object() for name in deferred_fields})
    lazy = MagicMock()
    registered = []
    monkeypatch.setattr(
        components.routes_module,
        "_setup_routes",
        lambda router, routes: registered.extend(routes),
    )
    components.routes_module.setup_deferred_routes(None, deferred)
    assert not set(FEATURE_ROUTES) & {route[1] for route in registered}

    components.routes_module.setup_lazy_routes(None, lazy)
    bindings = {(method, path): service for method, path, _, _, service in registered}
    assert len(bindings) == len(registered)
    for path, name in FEATURE_ROUTES.items():
        assert bindings[("GET", path)] is getattr(lazy, name)
    assert bindings[("POST", "/api/v1/cashflow/recurring/ignored")] is (
        lazy.ignore_recurring_movement
    )
    assert (
        bindings[("DELETE", "/api/v1/cashflow/recurring/ignored/<ignored_id>")]
        is lazy.restore_recurring_movement
    )
    assert bindings[("GET", "/api/v1/goals")] is lazy.get_goals
    assert bindings[("POST", "/api/v1/goals")] is lazy.create_goal
    assert bindings[("PUT", "/api/v1/goals/<goal_id>")] is lazy.update_goal
    assert bindings[("DELETE", "/api/v1/goals/<goal_id>")] is lazy.delete_goal
    assert bindings[("POST", "/api/v1/calculations/loan")] is lazy.simulate_loan
    saved_calculations = "/api/v1/calculations/saved"
    saved_calculation = f"{saved_calculations}/<calculation_id>"
    assert bindings[("GET", saved_calculations)] is lazy.get_saved_calculations
    assert bindings[("POST", saved_calculations)] is lazy.create_saved_calculation
    assert bindings[("PUT", saved_calculation)] is lazy.update_saved_calculation
    assert bindings[("DELETE", saved_calculation)] is lazy.delete_saved_calculation
    assert (
        bindings[("GET", "/api/v1/benchmarks/<benchmark_id>/history")]
        is lazy.get_benchmark_history
    )


@pytest.fixture
def core(components, monkeypatch):
    components.config.INCLUDE_CONNECTIONS = True
    for mod_name in (
        "infrastructure.controller.router",
        "infrastructure.repository.db.capacitor_client",
        "infrastructure.repository.db.capacitor_db_manager",
        "infrastructure.user_files.capacitor_data_manager",
        "infrastructure.config.capacitor_server_details_adapter",
        "infrastructure.client.features.capacitor_feature_flag_client",
        "infrastructure.telemetry.bridge_error_reporter",
        "infrastructure.telemetry.capacitor_telemetry_consent",
    ):
        monkeypatch.setitem(sys.modules, mod_name, MagicMock())

    app_core_module = _load_mobile_module("app_core")
    monkeypatch.setitem(sys.modules, "finanze.app_deferred", components.deferred_module)
    monkeypatch.setitem(sys.modules, "finanze.mobile_routes", components.routes_module)
    monkeypatch.setattr(components.routes_module, "_setup_routes", MagicMock())

    core = app_core_module.MobileAppCore()
    core.ff_client = MagicMock()
    return core


@pytest.mark.asyncio
async def test_core_initialize_deferred_does_not_wait_for_the_network(components, core):
    get_exchange_rates = components.constructors["GetExchangeRatesImpl"].return_value

    async def never_answers(**_):
        await asyncio.Event().wait()

    get_exchange_rates.execute = AsyncMock(side_effect=never_answers)

    async with asyncio.timeout(1):
        await core.initialize_deferred()
    await asyncio.sleep(0)

    assert core.is_deferred_ready() is True
    core.ff_client.start_loading.assert_called_once_with()
    get_exchange_rates.execute.assert_called_once_with(initial_load=True)
    components.constructors[
        "CryptoAssetInfoClient"
    ].return_value.initialize.assert_not_called()


@pytest.mark.asyncio
async def test_core_initialize_deferred_allows_retry_after_failure(components, core):
    components.constructors[
        "PreferenceExchangeRateStorage"
    ].return_value.initialize = AsyncMock(
        side_effect=[RuntimeError("prefs boom"), None]
    )

    with pytest.raises(RuntimeError, match="prefs boom"):
        await core.initialize_deferred()

    assert core.is_deferred_ready() is False

    await core.initialize_deferred()

    assert core.is_deferred_ready() is True
