from enum import Enum

from infrastructure.repository.common.asset_keys import crypto_key


def _account_key(alias: str) -> str:
    # rows recorded without an account still belong to the entity's own account
    # whenever there is a single one to attribute them to
    return (
        f"COALESCE({alias}.entity_account_id, ("
        f" SELECT sa.id FROM entity_accounts sa"
        f" WHERE sa.entity_id = {alias}.entity_id"
        f" GROUP BY sa.entity_id HAVING COUNT(*) = 1), '')"
    )


def _stock_key(alias: str) -> str:
    return (
        f"COALESCE(NULLIF({alias}.isin, ''), NULLIF({alias}.ticker, ''), {alias}.name)"
    )


def _fund_key(alias: str) -> str:
    return f"COALESCE(NULLIF({alias}.isin, ''), {alias}.name)"


def _record_key(alias: str) -> str:
    # two rounds of the same startup share its name, so the alternatives kept by
    # hand are followed by the key of their record
    return (
        f"CASE WHEN {alias}.manual_key LIKE 'alternative:%'"
        f" THEN substr({alias}.manual_key, length('alternative:') + 1)"
        f" ELSE {alias}.name END"
    )


def _alternative_flow_key(alias: str) -> str:
    # a movement out of any record is of the last investment with its name, and a
    # purchase only if that one does not have its own
    return f"""
        CASE WHEN {alias}.source <> 'MANUAL' THEN {alias}.name ELSE COALESCE(
            (
                SELECT {_record_key("r")}
                FROM investment_historic_txs rt
                    JOIN investment_historic r ON r.id = rt.historic_entry_id
                WHERE rt.tx_id = {alias}.id
            ),
            (
                SELECT a.asset_key
                FROM alternative_positions a
                    JOIN global_positions ag ON ag.id = a.global_position_id
                WHERE a.name = {alias}.name
                  AND ag.entity_id = {alias}.entity_id
                  AND ag.source = 'MANUAL'
                  AND ({alias}.type <> 'INVESTMENT' OR NOT EXISTS (
                      SELECT 1
                      FROM investment_historic r
                          JOIN investment_historic_txs rt ON rt.historic_entry_id = r.id
                          JOIN investment_transactions own ON own.id = rt.tx_id
                      WHERE r.manual_key = 'alternative:' || a.asset_key
                        AND own.type = 'INVESTMENT'
                  ))
                ORDER BY ag.date DESC
                LIMIT 1
            ),
            {alias}.name
        ) END
    """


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
               {crypto_key("p.contract_address", "p.symbol", "p.name")} AS asset_key,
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
        UNION ALL
        SELECT global_position_id,
               'ALTERNATIVE' AS product_type,
               CASE WHEN EXISTS (
                   SELECT 1 FROM global_positions gp
                   WHERE gp.id = global_position_id AND gp.source = 'MANUAL'
               ) THEN COALESCE(asset_key, name) ELSE name END AS asset_key,
               NULL AS portfolio_name,
               NULL AS equity_type,
               currency,
               market_value,
               NULL AS quantity,
               NULL AS quantity_unit,
               NULL AS commodity_type,
               NULL AS weight,
               NULL AS weight_unit,
               pending_amount AS cost_basis,
               interest_rate,
               start AS start_date,
               maturity,
               NULL AS extended_maturity,
               NULL AS extended_interest_rate,
             NULL AS late_interest_rate,
             NULL AS wallet_id,
             NULL AS purchase_date,
             NULL AS piece_row_id,
             NULL AS piece_key,
             NULL AS cost_currency
        FROM alternative_positions
    """

    # what a movement does not say about its asset is taken from the snapshots that
    # hold it. They are read once, and the snapshots in a row that say the same are
    # a single stretch: looking them up again for every movement blocks a phone for
    # seconds. MIN(f.rowid) makes SQLite take the type of the first row
    GET_FLOWS = f"""
        WITH single_accounts AS MATERIALIZED (
            SELECT entity_id, MIN(id) AS id
            FROM entity_accounts
            GROUP BY entity_id
            HAVING COUNT(*) = 1
        ),
        flows AS MATERIALIZED (
            SELECT it.*,
                   COALESCE(it.entity_account_id, sa.id, '') AS ea_key,
                   CASE it.product_type
                       WHEN 'STOCK_ETF' THEN {_stock_key("it")}
                       WHEN 'FUND' THEN {_fund_key("it")}
                       WHEN 'CRYPTO' THEN
                           {crypto_key("it.asset_contract_address", "it.ticker", "it.name")}
                       WHEN 'ALTERNATIVE' THEN {_alternative_flow_key("it")}
                       ELSE it.name
                   END AS own_key,
                   CASE
                       WHEN it.product_type = 'FUND'
                           AND COALESCE(it.portfolio_name, '') = '' THEN 'PORTFOLIO'
                       WHEN it.product_type = 'STOCK_ETF'
                           AND COALESCE(it.product_subtype, '') NOT IN ('STOCK', 'ETF')
                           THEN 'EQUITY_TYPE'
                       WHEN it.product_type = 'DEPOSIT' AND it.source = 'REAL'
                           THEN 'DEPOSIT'
                   END AS missing
            FROM investment_transactions it
                LEFT JOIN single_accounts sa ON sa.entity_id = it.entity_id
            WHERE it.product_type IN ({{product_types}})
              AND it.entity_id IN ({{entity_ids}})
              AND (it.entity_id NOT IN ({{disconnected_ids}}) OR it.source <> 'REAL')
        ),
        snapshots AS MATERIALIZED (
            SELECT gp.id, gp.entity_id, gp.source, gp.date,
                   COALESCE(gp.entity_account_id, sa.id, '') AS ea_key
            FROM global_positions gp
                LEFT JOIN single_accounts sa ON sa.entity_id = gp.entity_id
            WHERE gp.entity_id IN (
                SELECT entity_id FROM flows WHERE missing IS NOT NULL
            )
        ),
        funds_seen AS MATERIALIZED (
            SELECT s.entity_id, s.ea_key, s.source, f.currency,
                   {_fund_key("f")} AS asset_key,
                   s.date,
                   MAX(p.name) AS portfolio_name
            FROM snapshots s
                JOIN fund_positions f ON f.global_position_id = s.id
                LEFT JOIN fund_portfolios p ON p.id = f.portfolio_id
            WHERE {_fund_key("f")} IN (
                SELECT own_key FROM flows WHERE missing = 'PORTFOLIO'
            )
            GROUP BY 1, 2, 3, 4, 5, 6
            HAVING COUNT(DISTINCT COALESCE(p.name, '')) = 1
        ),
        funds_held AS MATERIALIZED (
            SELECT entity_id, ea_key, source, currency, asset_key, portfolio_name,
                   MIN(date) AS since, MAX(date) AS until
            FROM (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY entity_id, ea_key, source, currency, asset_key
                           ORDER BY date
                       ) - ROW_NUMBER() OVER (
                           PARTITION BY entity_id, ea_key, source, currency, asset_key,
                                        portfolio_name
                           ORDER BY date
                       ) AS run
                FROM funds_seen
            )
            GROUP BY 1, 2, 3, 4, 5, 6, run
        ),
        stocks_seen AS MATERIALIZED (
            SELECT s.entity_id, s.ea_key, s.source,
                   {_stock_key("f")} AS asset_key,
                   s.date,
                   CASE WHEN f.type IN ('STOCK', 'ETF') THEN f.type END AS equity_type,
                   MIN(f.rowid) AS position
            FROM snapshots s
                JOIN stock_positions f ON f.global_position_id = s.id
            WHERE {_stock_key("f")} IN (
                SELECT own_key FROM flows WHERE missing = 'EQUITY_TYPE'
            )
            GROUP BY 1, 2, 3, 4, 5
        ),
        stocks_held AS MATERIALIZED (
            SELECT entity_id, ea_key, source, asset_key, equity_type,
                   MIN(date) AS since, MAX(date) AS until
            FROM (
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY entity_id, ea_key, source, asset_key
                           ORDER BY date
                       ) - ROW_NUMBER() OVER (
                           PARTITION BY entity_id, ea_key, source, asset_key,
                                        equity_type
                           ORDER BY date
                       ) AS run
                FROM stocks_seen
            )
            GROUP BY 1, 2, 3, 4, 5, run
        ),
        deposits_seen AS MATERIALIZED (
            SELECT s.entity_id, s.ea_key, s.date, d.currency, d.maturity,
                   substr(d.creation, 1, 10) AS created,
                   'DEPOSIT:' || substr(d.creation, 1, 10) || ':' || d.maturity || ':' || d.amount || ':' || d.currency AS asset_key,
                   d.rowid AS position
            FROM snapshots s
                JOIN deposit_positions d ON d.global_position_id = s.id
            WHERE EXISTS (SELECT 1 FROM flows WHERE missing = 'DEPOSIT')
        )
        SELECT fl.entity_id,
               fl.ea_key,
               fl.source,
               fl.product_type,
               fl.type,
               fl.date,
               fl.name AS asset_name,
               fl.amount,
               fl.price,
               fl.currency,
               fl.shares AS quantity,
               fl.split_ratio,
               fl.net_amount,
               COALESCE(fl.fees, '0') AS fees,
               COALESCE(fl.retentions, '0') AS retentions,
               CASE
                   WHEN fl.missing = 'DEPOSIT' THEN (
                       SELECT s.asset_key
                       FROM deposits_seen s
                       WHERE s.entity_id = fl.entity_id
                         AND s.ea_key = fl.ea_key
                         AND s.currency = fl.currency
                         AND (
                             (
                                 fl.type = 'INVESTMENT'
                                 AND s.created = substr(fl.date, 1, 10)
                             )
                             OR (
                                 fl.type IN ('REPAYMENT', 'INTEREST')
                                 AND s.maturity = substr(fl.date, 1, 10)
                             )
                         )
                       ORDER BY s.date ASC, s.position ASC
                       LIMIT 1
                   )
                   ELSE fl.own_key
               END AS asset_key,
               CASE
                   WHEN fl.product_type = 'FUND' THEN COALESCE(
                       NULLIF(fl.portfolio_name, ''),
                       (
                           SELECT s.portfolio_name
                           FROM funds_held s
                           WHERE s.entity_id = fl.entity_id
                             AND s.ea_key = fl.ea_key
                             AND s.source = fl.source
                             AND s.currency = fl.currency
                             AND s.asset_key = fl.own_key
                             AND s.until >= fl.date
                           ORDER BY s.until ASC
                           LIMIT 1
                       ),
                       (
                           SELECT s.portfolio_name
                           FROM funds_held s
                           WHERE s.entity_id = fl.entity_id
                             AND s.ea_key = fl.ea_key
                             AND s.source = fl.source
                             AND s.currency = fl.currency
                             AND s.asset_key = fl.own_key
                             AND s.since < fl.date
                           ORDER BY s.since DESC
                           LIMIT 1
                       )
                   )
               END AS portfolio_name,
               CASE
                   WHEN fl.product_type = 'STOCK_ETF' THEN COALESCE(
                       CASE
                           WHEN fl.product_subtype IN ('STOCK', 'ETF') THEN fl.product_subtype
                       END,
                       (
                           SELECT s.equity_type
                           FROM stocks_held s
                           WHERE s.entity_id = fl.entity_id
                             AND s.ea_key = fl.ea_key
                             AND s.source = fl.source
                             AND s.asset_key = fl.own_key
                             AND s.until >= fl.date
                           ORDER BY s.until ASC
                           LIMIT 1
                       ),
                       (
                           SELECT s.equity_type
                           FROM stocks_held s
                           WHERE s.entity_id = fl.entity_id
                             AND s.ea_key = fl.ea_key
                             AND s.source = fl.source
                             AND s.asset_key = fl.own_key
                           ORDER BY s.until DESC
                           LIMIT 1
                       )
                   )
               END AS equity_type,
               CASE
                   WHEN fl.product_type = 'ALTERNATIVE' AND fl.source = 'MANUAL' THEN (
                       SELECT r.effective_maturity
                       FROM investment_historic r
                       WHERE r.entity_id = fl.entity_id
                         AND r.manual_key = 'alternative:' || fl.own_key
                       LIMIT 1
                   )
               END AS closed_on,
               CASE
                   WHEN fl.product_type = 'ALTERNATIVE' AND fl.source = 'MANUAL' THEN (
                       SELECT rt.rowid
                       FROM investment_historic_txs rt
                           JOIN investment_historic r ON r.id = rt.historic_entry_id
                       WHERE rt.tx_id = fl.id
                         AND r.manual_key LIKE 'alternative:%'
                   )
               END AS told_order
        FROM flows fl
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
               {_record_key("h")} AS asset_key,
               COALESCE(h.effective_maturity, h.last_tx_date) AS date,
               h.currency,
               CASE WHEN r.last_date IS NULL THEN
                   COALESCE(
                       h.returned,
                       COALESCE(h.repaid, '0') + COALESCE(h.interests, '0')
                   ) - COALESCE(h.fees, '0') - COALESCE(h.retentions, '0')
               ELSE 0 END AS net_proceeds
        FROM investment_historic h
            LEFT JOIN (
                SELECT ht.historic_entry_id, MAX(substr(it.date, 1, 10)) AS last_date
                FROM investment_historic_txs ht
                    JOIN investment_transactions it ON it.id = ht.tx_id
                WHERE it.type IN ('REPAYMENT', 'INTEREST', 'SELL')
                   OR it.ref LIKE 'manual-settlement-%'
                GROUP BY ht.historic_entry_id
            ) r ON r.historic_entry_id = h.id
        WHERE h.state IN ('COMPLETED', 'DEFAULTED')
          -- its movements tell what came back, but not that the rest was lost
          AND (
              r.last_date IS NULL
              OR (
                  h.state = 'DEFAULTED'
                  AND (
                      r.last_date <= substr(h.effective_maturity, 1, 10)
                      OR h.manual_key LIKE 'alternative:%'
                  )
              )
          )
    """

    GET_DATA_VERSION = """
        SELECT value
        FROM sys_config
        WHERE key = 'last_update'
    """
