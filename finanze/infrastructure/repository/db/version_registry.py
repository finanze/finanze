import base64
import hashlib
import json
from functools import lru_cache

from infrastructure.repository.db.versions.v0.v00.v0_genesis import V0Genesis
from infrastructure.repository.db.versions.v0.v01.v011_0 import V0110
from infrastructure.repository.db.versions.v0.v02.v020_0_crypto import V0200Crypto
from infrastructure.repository.db.versions.v0.v02.v020_1_fetches import V0201
from infrastructure.repository.db.versions.v0.v02.v020_2_null_portfolio_kpis import (
    V0202,
)
from infrastructure.repository.db.versions.v0.v02.v020_3_virtual_imports_feature import (
    V0203,
)
from infrastructure.repository.db.versions.v0.v02.v020_4_commodities import (
    V0204Commodities,
)
from infrastructure.repository.db.versions.v0.v02.v020_5_recf_rename import V0205
from infrastructure.repository.db.versions.v0.v03.v030_0_integrations import (
    V0300Integrations,
)
from infrastructure.repository.db.versions.v0.v03.v030_1_bsc import V0301BSC
from infrastructure.repository.db.versions.v0.v03.v030_2_re_rename_historic import V0302
from infrastructure.repository.db.versions.v0.v03.v030_3_crypto_initial_investments import (
    V0303CryptoInitialInvestments,
)
from infrastructure.repository.db.versions.v0.v04.v040_0_earnings_expenses import (
    V0400EarningsExpenses,
)
from infrastructure.repository.db.versions.v0.v04.v040_1_more_loan_details import V0401
from infrastructure.repository.db.versions.v0.v04.v040_2_var_mixed_loans import V0402
from infrastructure.repository.db.versions.v0.v04.v040_3_add_account_tx_net_amount import (
    V0403,
)
from infrastructure.repository.db.versions.v0.v04.v040_4_real_estate import (
    V0404RealEstate,
)
from infrastructure.repository.db.versions.v0.v04.v040_5_flows_icon import (
    V0405FlowsIcon,
)
from infrastructure.repository.db.versions.v0.v04.v040_6_contrib_target_name import (
    V0406ContribTargetName,
)
from infrastructure.repository.db.versions.v0.v04.v040_7_recf_profitability import (
    V0407RECFProfitability,
)
from infrastructure.repository.db.versions.v0.v04.v040_8_add_fund_portfolio_account import (
    V0408FundPortfolioAccount,
)
from infrastructure.repository.db.versions.v0.v05.v050_0_ing import V0500ING
from infrastructure.repository.db.versions.v0.v05.v050_1_external_provider import (
    V0501ExternalEntityProvider,
)
from infrastructure.repository.db.versions.v0.v05.v050_2_loan_positions_optional_next_date import (
    V0502,
)
from infrastructure.repository.db.versions.v0.v05.v050_3_fund_portfolio_txs import (
    V0503FundPortfolioTxs,
)
from infrastructure.repository.db.versions.v0.v05.v050_4_fund_market_nullable import (
    V0504,
)
from infrastructure.repository.db.versions.v0.v05.v050_5_add_fund_asset_type import (
    V0505,
)
from infrastructure.repository.db.versions.v0.v06.v060_0_add_source_txs_contributions import (
    V0600Source,
)
from infrastructure.repository.db.versions.v0.v06.v060_1_recreate_position_tables import (
    V0601RecreatePositionTables,
)
from infrastructure.repository.db.versions.v0.v06.v060_2_use_source_positions import (
    V0602Source,
)
from infrastructure.repository.db.versions.v0.v06.v060_3_fund_etf_data_sheet_and_type import (
    V0603FundETFFields,
)
from infrastructure.repository.db.versions.v0.v06.v060_4_manual_position_data import (
    V0604ManualPositionData,
)
from infrastructure.repository.db.versions.v0.v06.v060_5_add_tx_product_subype import (
    V0605TxProductSubtype,
)
from infrastructure.repository.db.versions.v0.v06.v060_6_migrate_equity_types import (
    V0606,
)
from infrastructure.repository.db.versions.v0.v07.v070_0_add_contrib_target_subype import (
    V0700ContribTargetSubtype,
)
from infrastructure.repository.db.versions.v0.v07.v070_1_crypto_currencies_v2 import (
    V0701CryptoCurrenciesV2,
)
from infrastructure.repository.db.versions.v0.v07.v070_2_external_integrations_migration import (
    V0702ExternalIntegrationsMigration,
)
from infrastructure.repository.db.versions.v0.v07.v070_3_cajamar import V0703Cajamar
from infrastructure.repository.db.versions.v0.v07.v070_4_ethplorer_integration import (
    V0704Ethplorer,
)
from infrastructure.repository.db.versions.v0.v07.v070_5_templates import V0705Templates
from infrastructure.repository.db.versions.v0.v07.v070_6_add_recf_factoring_start_extended import (
    V0706RECFAndFactoringFields,
)
from infrastructure.repository.db.versions.v0.v07.v070_7_add_crypto_tx_column import (
    V0707CryptoTxColumn,
)
from infrastructure.repository.db.versions.v0.v07.v070_8_crypto_initial_investments import (
    V0708CryptoInitialInvestments,
)
from infrastructure.repository.db.versions.v0.v07.v070_9_clear_sego_txs import (
    V0709ClearSegoTXs,
)
from infrastructure.repository.db.versions.v0.v08.v080_0_sys_config import (
    V0800SysConfig,
)
from infrastructure.repository.db.versions.v0.v08.v080_1_add_entity_img import (
    V0801AddEntityImage,
)
from infrastructure.repository.db.versions.v0.v08.v080_2_migrate_applied_at_to_iso import (
    V0802MigrateAppliedAtToIso,
)
from infrastructure.repository.db.versions.v0.v08.v080_3_crypto_addresses import (
    V0803CryptoAddresses,
)
from infrastructure.repository.db.versions.v0.v08.v080_4_remove_hd_wallet_account import (
    V0804RemoveHdWalletAccount,
)
from infrastructure.repository.db.versions.v0.v08.v080_5_degiro import V0805Degiro
from infrastructure.repository.db.versions.v0.v08.v080_6_add_issuer import (
    V0806AddIssuer,
)
from infrastructure.repository.db.versions.v0.v08.v080_7_public_keychain import (
    V0807PublicKeychain,
)
from infrastructure.repository.db.versions.v0.v08.v080_8_ibkr import V0808IBKR
from infrastructure.repository.db.versions.v0.v08.v080_9_binance import V0809Binance
from infrastructure.repository.db.versions.v0.v08.v080_10_entity_accounts import (
    V0810EntityAccounts,
)
from infrastructure.repository.db.versions.v0.v08.v080_11_derivatives import (
    V0811Derivatives,
)
from infrastructure.repository.db.versions.v0.v08.v080_12_ibkr_credentials import (
    V0812IBKRCredentials,
)
from infrastructure.repository.db.versions.v0.v08.v080_13_improved_loans import (
    V0813ImprovedLoans,
)
from infrastructure.repository.db.versions.v0.v08.v080_14_credits import (
    V0814Credits,
)
from infrastructure.repository.db.versions.v0.v08.v080_15_hd_address_balance import (
    V0815HdAddressBalance,
)
from infrastructure.repository.db.versions.v0.v09.v090_0_networth_timeline import (
    V0900NetworthTimeline,
)
from infrastructure.repository.db.versions.v0.v09.v090_1_recompute_loan_hashes import (
    V0901RecomputeLoanHashes,
)
from infrastructure.repository.db.versions.v0.v09.v090_2_tracked_updates import (
    V0902TrackedUpdates,
)
from infrastructure.repository.db.versions.v0.v09.v090_3_valuation_market_value import (
    V0903ValuationMarketValue,
)
from infrastructure.repository.db.versions.v0.v09.v090_4_enable_banking_provider import (
    V0904EnableBankingProvider,
)
from infrastructure.repository.db.versions.v0.v09.v090_5_b100 import V0905B100
from infrastructure.repository.db.versions.v0.v09.v090_6_pending_flow_status import (
    V0906PendingFlowStatus,
)
from infrastructure.repository.db.versions.v0.v09.v090_7_rebuild_networth_timeline import (
    V0907RebuildNetworthTimeline,
)
from infrastructure.repository.db.versions.v0.v09.v090_8_historic_source import (
    V0908HistoricSource,
)
from infrastructure.repository.db.versions.v0.v10.v0100_0_crescenta import (
    V0100Crescenta,
)
from infrastructure.repository.db.versions.v0.v10.v0100_1_polymarket import (
    V01001Polymarket,
)
from infrastructure.repository.db.versions.v0.v10.v0100_2_clear_sego_real_txs import (
    V01002ClearSegoRealTransactions,
)
from infrastructure.repository.db.versions.v0.v10.v0100_3_instrument_price_history import (
    V01003InstrumentPriceHistory,
)
from infrastructure.repository.db.versions.v0.v10.v0100_4_crypto_etp_to_crypto_positions import (
    V01004CryptoEtpToCryptoPositions,
)
from infrastructure.repository.db.versions.v0.v10.v0100_5_crypto_defi_zerion import (
    V01005CryptoDefiZerion,
)
from infrastructure.repository.db.versions.v0.v10.v0100_6_clear_instrument_negative_cache import (
    V01006ClearInstrumentNegativeCache,
)
from infrastructure.repository.db.versions.v0.v10.v0100_7_trading212 import (
    V01007Trading212,
)
from infrastructure.repository.db.versions.v0.v10.v0101_0_fetch_pointers import (
    V01010FetchPointers,
)
from infrastructure.repository.db.versions.v0.v10.v0101_1_transaction_split_ratio import (
    V01011TransactionSplitRatio,
)
from infrastructure.repository.db.versions.v0.v11.v0110_0_account_tx_labeling import (
    V01100AccountTxLabeling,
)
from infrastructure.repository.db.versions.v0.v11.v0110_1_openai_integration import (
    V01101OpenAIIntegration,
)
from infrastructure.repository.db.versions.v0.v11.v0110_2_ignored_recurring_movements import (
    V01102IgnoredRecurringMovements,
)
from infrastructure.repository.db.versions.v0.v11.v0110_3_periodic_flow_budget_label import (
    V01103PeriodicFlowBudgetLabel,
)
from infrastructure.repository.db.versions.v0.v11.v0110_4_settings import (
    V01104Settings,
)
from infrastructure.repository.db.versions.v0.v11.v0110_5_mcp_config import (
    V01105McpConfig,
)
from infrastructure.repository.db.versions.v0.v11.v0110_6_local_ai_integrations import (
    V01106LocalAIIntegrations,
)
from infrastructure.repository.db.versions.v0.v11.v0110_7_mcp_tool_categories import (
    V01107McpToolCategories,
)
from infrastructure.repository.db.versions.v0.v11.v0110_8_custom_ai_integration_name import (
    V01108CustomAIIntegrationName,
)
from infrastructure.repository.db.versions.v0.v11.v0110_9_split_cache_coverage import (
    V01109SplitCacheCoverage,
)
from infrastructure.repository.db.versions.v0.v11.v0110_10_clear_unlinked_external_txs import (
    V011010ClearUnlinkedExternalTxs,
)
from infrastructure.repository.db.versions.v0.v12.v0120_0_github_copilot_integration import (
    V01200GitHubCopilotIntegration,
)
from infrastructure.repository.db.versions.v0.v12.v0120_1_claude_agent_integration import (
    V01201ClaudeAgentIntegration,
)
from infrastructure.repository.db.versions.v0.v12.v0120_2_chatgpt_integration import (
    V01202ChatGPTIntegration,
)
from infrastructure.repository.db.versions.v0.v12.v0120_3_labeling_rule_multi_conditions import (
    V01203LabelingRuleMultiConditions,
)
from infrastructure.repository.db.versions.v0.v12.v0120_4_ai_settings import (
    V01204AISettings,
)
from infrastructure.repository.db.versions.v0.v13.v0130_0_anthropic_integration import (
    V01300AnthropicIntegration,
)
from infrastructure.repository.db.versions.v0.v13.v0130_1_investment_goals import (
    V01301InvestmentGoals,
)
from infrastructure.repository.db.versions.v0.v13.v0130_2_commodity_purchase_date import (
    V01302CommodityPurchaseDate,
)
from infrastructure.repository.db.versions.v0.v13.v0130_3_btb_finance_integration import (
    V01303BtbFinanceIntegration,
)
from infrastructure.repository.db.versions.v0.v13.v0130_4_discarded_suggestions import (
    V01304DiscardedSuggestions,
)
from infrastructure.repository.db.versions.v0.v13.v0130_5_clear_unanswered_price_gaps import (
    V01305ClearUnansweredPriceGaps,
)
from infrastructure.repository.db.versions.v0.v13.v0130_6_crescenta_keychain import (
    V01306CrescentaKeychain,
)
from infrastructure.repository.db.versions.v0.v13.v0130_7_kraken import V01307Kraken
from infrastructure.repository.db.versions.v0.v13.v0130_8_estimated_retentions import (
    V01308EstimatedRetentions,
)
from infrastructure.repository.db.versions.v0.v13.v0130_9_saved_calculations import (
    V01309SavedCalculations,
)
from infrastructure.repository.db.versions.v0.v13.v0130_10_instruments import (
    V013010Instruments,
)
from infrastructure.repository.db.versions.v0.v13.v0130_11_alternatives import (
    V013011Alternatives,
)
from infrastructure.repository.db.versions.v0.v13.v0130_12_ai_exposures import (
    V013012AIExposures,
)
from infrastructure.repository.db.versions.v0.v13.v0130_13_reload_degiro_trades import (
    V013013ReloadDegiroTrades,
)

versions = [
    V0Genesis(),
    V0110(),
    V0200Crypto(),
    V0201(),
    V0202(),
    V0203(),
    V0204Commodities(),
    V0205(),
    V0300Integrations(),
    V0301BSC(),
    V0302(),
    V0303CryptoInitialInvestments(),
    V0400EarningsExpenses(),
    V0401(),
    V0402(),
    V0403(),
    V0404RealEstate(),
    V0405FlowsIcon(),
    V0406ContribTargetName(),
    V0407RECFProfitability(),
    V0408FundPortfolioAccount(),
    V0500ING(),
    V0501ExternalEntityProvider(),
    V0502(),
    V0503FundPortfolioTxs(),
    V0504(),
    V0505(),
    V0600Source(),
    V0601RecreatePositionTables(),
    V0602Source(),
    V0603FundETFFields(),
    V0604ManualPositionData(),
    V0605TxProductSubtype(),
    V0606(),
    V0700ContribTargetSubtype(),
    V0701CryptoCurrenciesV2(),
    V0702ExternalIntegrationsMigration(),
    V0703Cajamar(),
    V0704Ethplorer(),
    V0705Templates(),
    V0706RECFAndFactoringFields(),
    V0707CryptoTxColumn(),
    V0708CryptoInitialInvestments(),
    V0709ClearSegoTXs(),
    V0800SysConfig(),
    V0801AddEntityImage(),
    V0802MigrateAppliedAtToIso(),
    V0803CryptoAddresses(),
    V0804RemoveHdWalletAccount(),
    V0805Degiro(),
    V0806AddIssuer(),
    V0807PublicKeychain(),
    V0808IBKR(),
    V0809Binance(),
    V0810EntityAccounts(),
    V0811Derivatives(),
    V0812IBKRCredentials(),
    V0813ImprovedLoans(),
    V0814Credits(),
    V0815HdAddressBalance(),
    V0900NetworthTimeline(),
    V0901RecomputeLoanHashes(),
    V0902TrackedUpdates(),
    V0903ValuationMarketValue(),
    V0904EnableBankingProvider(),
    V0905B100(),
    V0906PendingFlowStatus(),
    V0907RebuildNetworthTimeline(),
    V0908HistoricSource(),
    V0100Crescenta(),
    V01001Polymarket(),
    V01002ClearSegoRealTransactions(),
    V01003InstrumentPriceHistory(),
    V01004CryptoEtpToCryptoPositions(),
    V01005CryptoDefiZerion(),
    V01006ClearInstrumentNegativeCache(),
    V01007Trading212(),
    V01010FetchPointers(),
    V01011TransactionSplitRatio(),
    V01100AccountTxLabeling(),
    V01101OpenAIIntegration(),
    V01102IgnoredRecurringMovements(),
    V01103PeriodicFlowBudgetLabel(),
    V01104Settings(),
    V01105McpConfig(),
    V01106LocalAIIntegrations(),
    V01107McpToolCategories(),
    V01108CustomAIIntegrationName(),
    V01109SplitCacheCoverage(),
    V011010ClearUnlinkedExternalTxs(),
    V01200GitHubCopilotIntegration(),
    V01201ClaudeAgentIntegration(),
    V01202ChatGPTIntegration(),
    V01203LabelingRuleMultiConditions(),
    V01204AISettings(),
    V01300AnthropicIntegration(),
    V01301InvestmentGoals(),
    V01302CommodityPurchaseDate(),
    V01303BtbFinanceIntegration(),
    V01304DiscardedSuggestions(),
    V01305ClearUnansweredPriceGaps(),
    V01306CrescentaKeychain(),
    V01307Kraken(),
    V01308EstimatedRetentions(),
    V01309SavedCalculations(),
    V013010Instruments(),
    V013011Alternatives(),
    V013012AIExposures(),
    V013013ReloadDegiroTrades(),
]


def get_schema_revision() -> int:
    return len(versions)


def compute_schema_hash(names: list[str]) -> str:
    canonical = json.dumps(
        sorted(names), ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return (
        base64.urlsafe_b64encode(hashlib.sha256(canonical).digest())
        .decode("ascii")
        .rstrip("=")
    )


@lru_cache(maxsize=1)
def _cached_registry_hash(names: tuple[str, ...]) -> str:
    return compute_schema_hash(list(names))


def get_schema_hash() -> str:
    return _cached_registry_hash(tuple(m.name for m in versions))
