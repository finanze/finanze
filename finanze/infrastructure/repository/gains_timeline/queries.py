from enum import Enum


def _account_key(alias: str) -> str:
    # rows recorded without an account still belong to the entity's own account
    # whenever there is a single one to attribute them to
    return (
        f"COALESCE({alias}.entity_account_id, ("
        f" SELECT sa.id FROM entity_accounts sa"
        f" WHERE sa.entity_id = {alias}.entity_id"
        f" GROUP BY sa.entity_id HAVING COUNT(*) = 1), '')"
    )


def _crypto_key(contract: str, symbol: str, name: str) -> str:
    # positions and transactions write the same coin with different letter case.
    # It means nothing in symbols and 0x addresses, but it does in the others
    return (
        f"COALESCE(CASE WHEN {contract} LIKE '0x%' THEN LOWER({contract})"
        f" ELSE NULLIF({contract}, '') END,"
        f" UPPER(NULLIF({symbol}, '')), {name})"
    )


class GainsTimelineQueries(str, Enum):
    GET_REAL_SNAPSHOTS_BASE = f"""
        SELECT gp.id, gp.entity_id, {_account_key("gp")} AS ea_key,
               gp.source, gp.date, ea.deleted_at
        FROM global_positions gp
            LEFT JOIN entity_accounts ea ON gp.entity_account_id = ea.id
        WHERE gp.source = 'REAL'
    """

    GET_BATCHED_IMPORTS_BASE = """
        SELECT vdi.source AS source,
               vdi.import_id AS import_id,
               vdi.date AS import_date,
               vdi.global_position_id AS gp_id,
               COALESCE(vdi.entity_id, gp.entity_id) AS entity_id
        FROM virtual_data_imports vdi
            LEFT JOIN global_positions gp ON gp.id = vdi.global_position_id
        WHERE vdi.source IN ('MANUAL', 'SHEETS')
          AND (vdi.feature = 'POSITION' OR vdi.feature IS NULL)
    """

    GET_ASSET_VALUATIONS_BASE = f"""
        SELECT global_position_id,
               'STOCK_ETF' AS product_type,
               COALESCE(NULLIF(isin, ''), NULLIF(ticker, ''), name) AS asset_key,
               NULL AS portfolio_name,
               type AS equity_type,
               currency,
               market_value,
               shares AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
               initial_investment AS cost_basis,
               NULL AS interest_rate,
               NULL AS start_date,
               NULL AS maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             NULL AS late_interest_rate,
             NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
        FROM stock_positions
        UNION ALL
         SELECT f.global_position_id,
               'FUND' AS product_type,
             COALESCE(NULLIF(f.isin, ''), f.name) AS asset_key,
             p.name AS portfolio_name,
             NULL AS equity_type,
             f.currency,
             f.market_value,
             f.shares AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
             f.initial_investment AS cost_basis,
               NULL AS interest_rate,
               NULL AS start_date,
               NULL AS maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
               NULL AS late_interest_rate,
               NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
         FROM fund_positions f
             LEFT JOIN fund_portfolios p ON p.id = f.portfolio_id
        UNION ALL
        SELECT p.global_position_id,
               'CRYPTO' AS product_type,
               {_crypto_key("p.contract_address", "p.symbol", "p.name")} AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               p.currency,
               p.market_value,
               p.amount AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
               i.initial_investment AS cost_basis,
               NULL AS interest_rate,
               NULL AS start_date,
               NULL AS maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             NULL AS late_interest_rate,
             p.wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             i.currency AS cost_currency
        FROM crypto_currency_positions p
            LEFT JOIN crypto_currency_initial_investments i
                ON p.id = i.crypto_currency_position
        UNION ALL
        SELECT global_position_id,
               'COMMODITY' AS product_type,
                             type || ':' || COALESCE(NULLIF(name, ''), type) AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               currency,
               market_value,
               amount AS quantity,
                             unit AS quantity_unit,
                             type AS commodity_type,
                             amount AS weight,
                             unit AS weight_unit,
               initial_investment AS cost_basis,
               NULL AS interest_rate,
               NULL AS start_date,
               NULL AS maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             NULL AS late_interest_rate,
             NULL AS wallet_id,
             purchase_date,
             id AS piece_row_id,
             piece_key,
             NULL AS cost_currency
        FROM commodity_positions
        UNION ALL
        SELECT global_position_id,
               'DEPOSIT' AS product_type,
                             'DEPOSIT:' || substr(creation, 1, 10) || ':' || maturity || ':' || amount || ':' || currency AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               currency,
               amount AS market_value,
               NULL AS quantity,
               NULL AS quantity_unit,
                             NULL AS commodity_type,
                             NULL AS weight,
                             NULL AS weight_unit,
               amount AS cost_basis,
               interest_rate,
               creation AS start_date,
               maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             NULL AS late_interest_rate,
             NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
        FROM deposit_positions
        UNION ALL
        SELECT global_position_id,
               'FACTORING' AS product_type,
               name AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               currency,
               amount AS market_value,
               NULL AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
               amount AS cost_basis,
               interest_rate,
               start AS start_date,
               maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             late_interest_rate,
             NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
        FROM factoring_positions
        UNION ALL
        SELECT global_position_id,
               'REAL_ESTATE_CF' AS product_type,
               name AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               currency,
               pending_amount AS market_value,
               NULL AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
               pending_amount AS cost_basis,
               interest_rate,
               start AS start_date,
               maturity,
               extended_maturity,
               extended_interest_rate,
             NULL AS late_interest_rate,
             NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
        FROM real_estate_cf_positions
    """

    GET_FLOWS_BASE = f"""
        SELECT it.entity_id,
               {_account_key("it")} AS ea_key,
               it.source,
               it.product_type,
               it.type,
               it.date,
               it.name AS asset_name,
               it.amount,
               it.price,
               it.currency,
               it.shares AS quantity,
               it.split_ratio,
               it.net_amount,
               COALESCE(it.fees, '0') AS fees,
               COALESCE(it.retentions, '0') AS retentions,
               CASE
                   WHEN it.product_type = 'STOCK_ETF' THEN
                       COALESCE(NULLIF(it.isin, ''), NULLIF(it.ticker, ''), it.name)
                   WHEN it.product_type = 'FUND' THEN
                       COALESCE(NULLIF(it.isin, ''), it.name)
                   WHEN it.product_type = 'CRYPTO' THEN
                       {_crypto_key("it.asset_contract_address", "it.ticker", "it.name")}
                   WHEN it.product_type = 'DEPOSIT' AND it.source = 'REAL' THEN (
                       SELECT 'DEPOSIT:' || substr(d.creation, 1, 10) || ':' || d.maturity || ':' || d.amount || ':' || d.currency
                       FROM deposit_positions d
                           JOIN global_positions dgp ON dgp.id = d.global_position_id
                       WHERE dgp.entity_id = it.entity_id
                                                 AND {_account_key("dgp")} = {_account_key("it")}
                         AND d.currency = it.currency
                         AND (
                             (
                                 it.type = 'INVESTMENT'
                                 AND substr(d.creation, 1, 10) = substr(it.date, 1, 10)
                             )
                             OR (
                                 it.type = 'REPAYMENT'
                                 AND d.maturity = substr(it.date, 1, 10)
                             )
                             OR (
                                 it.type = 'INTEREST'
                                 AND d.maturity = substr(it.date, 1, 10)
                             )
                         )
                                               ORDER BY dgp.date ASC
                       LIMIT 1
                   )
                   ELSE it.name
               END AS asset_key,
               CASE
                   WHEN it.product_type = 'FUND' THEN COALESCE(
                       NULLIF(it.portfolio_name, ''),
                       (
                           SELECT p.name
                           FROM fund_positions f
                               JOIN global_positions gp ON gp.id = f.global_position_id
                               LEFT JOIN fund_portfolios p ON p.id = f.portfolio_id
                           WHERE gp.entity_id = it.entity_id
                                                         AND {_account_key("gp")} = {_account_key("it")}
                             AND gp.source = it.source
                             AND f.currency = it.currency
                             AND COALESCE(NULLIF(f.isin, ''), f.name) = COALESCE(NULLIF(it.isin, ''), it.name)
                             AND gp.date >= it.date
                           GROUP BY gp.date
                           HAVING COUNT(DISTINCT COALESCE(p.name, '')) = 1
                           ORDER BY gp.date ASC
                           LIMIT 1
                       ),
                       (
                           SELECT p.name
                           FROM fund_positions f
                               JOIN global_positions gp ON gp.id = f.global_position_id
                               LEFT JOIN fund_portfolios p ON p.id = f.portfolio_id
                           WHERE gp.entity_id = it.entity_id
                                                         AND {_account_key("gp")} = {_account_key("it")}
                             AND gp.source = it.source
                             AND f.currency = it.currency
                             AND COALESCE(NULLIF(f.isin, ''), f.name) = COALESCE(NULLIF(it.isin, ''), it.name)
                             AND gp.date < it.date
                           GROUP BY gp.date
                           HAVING COUNT(DISTINCT COALESCE(p.name, '')) = 1
                           ORDER BY gp.date DESC
                           LIMIT 1
                       )
                   )
               END AS portfolio_name,
               CASE
                   WHEN it.product_type = 'STOCK_ETF' THEN COALESCE(
                       CASE
                           WHEN it.product_subtype IN ('STOCK', 'ETF') THEN it.product_subtype
                       END,
                       (
                           SELECT CASE
                               WHEN s.type IN ('STOCK', 'ETF') THEN s.type
                           END
                           FROM stock_positions s
                               JOIN global_positions gp ON gp.id = s.global_position_id
                           WHERE gp.entity_id = it.entity_id
                                                         AND {_account_key("gp")} = {_account_key("it")}
                             AND gp.source = it.source
                             AND COALESCE(NULLIF(s.isin, ''), NULLIF(s.ticker, ''), s.name) = COALESCE(NULLIF(it.isin, ''), NULLIF(it.ticker, ''), it.name)
                                                         AND gp.date >= it.date
                                                     ORDER BY gp.date ASC
                                                     LIMIT 1
                                             ),
                                             (
                                                     SELECT CASE
                                                             WHEN s.type IN ('STOCK', 'ETF') THEN s.type
                                                     END
                                                     FROM stock_positions s
                                                             JOIN global_positions gp ON gp.id = s.global_position_id
                                                     WHERE gp.entity_id = it.entity_id
                                                         AND {_account_key("gp")} = {_account_key("it")}
                                                         AND gp.source = it.source
                                                         AND COALESCE(NULLIF(s.isin, ''), NULLIF(s.ticker, ''), s.name) = COALESCE(NULLIF(it.isin, ''), NULLIF(it.ticker, ''), it.name)
                                                     ORDER BY gp.date DESC
                           LIMIT 1
                       )
                   )
               END AS equity_type
        FROM investment_transactions it
    """

    GET_DEPOSIT_TERMS_BASE = f"""
        SELECT DISTINCT gp.entity_id,
               {_account_key("gp")} AS ea_key,
               gp.source,
               d.creation,
               d.maturity,
               d.amount,
               d.currency,
               d.interest_rate,
               'DEPOSIT:' || substr(d.creation, 1, 10) || ':' || d.maturity || ':' || d.amount || ':' || d.currency AS asset_key
        FROM deposit_positions d
            JOIN global_positions gp ON gp.id = d.global_position_id
    """

    GET_SPLIT_RATIOS_BASE = """
        SELECT it.product_type,
               it.date,
               it.split_ratio,
               CASE
                   WHEN it.product_type = 'STOCK_ETF' THEN
                       COALESCE(NULLIF(it.isin, ''), NULLIF(it.ticker, ''), it.name)
                   WHEN it.product_type = 'FUND' THEN
                       COALESCE(NULLIF(it.isin, ''), it.name)
               END AS asset_key
        FROM investment_transactions it
        WHERE it.type = 'SPLIT'
          AND it.split_ratio IS NOT NULL
    """

    GET_SETTLEMENTS_BASE = f"""
        SELECT h.entity_id,
               {_account_key("h")} AS ea_key,
               h.source,
               h.product_type,
               h.name AS asset_key,
               COALESCE(h.effective_maturity, h.last_tx_date) AS date,
               h.currency,
               COALESCE(
                   h.returned,
                   COALESCE(h.repaid, '0') + COALESCE(h.interests, '0')
               ) - COALESCE(h.fees, '0') - COALESCE(h.retentions, '0') AS net_proceeds
        FROM investment_historic h
        WHERE h.state IN ('COMPLETED', 'DEFAULTED')
          AND NOT EXISTS (
              SELECT 1
              FROM investment_historic_txs ht
                  JOIN investment_transactions it ON it.id = ht.tx_id
              WHERE ht.historic_entry_id = h.id
                AND (
                    it.type IN ('REPAYMENT', 'INTEREST')
                    OR it.ref LIKE 'manual-settlement-%'
                )
          )
    """

    GET_DATA_VERSION = """
        SELECT value
        FROM sys_config
        WHERE key = 'last_update'
    """
