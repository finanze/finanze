from enum import Enum


class TransactionQueries(str, Enum):
    INSERT_INVESTMENT = """
        INSERT INTO investment_transactions (id, ref, name, amount, currency, type, date,
                                             entity_id, is_real, source, product_type, created_at,
                                             isin, ticker, market, shares, price, net_amount,
                                             fees, retentions, order_date, linked_tx, interests,
                                             iban, portfolio_name, product_subtype, asset_contract_address,
                                             entity_account_id, split_ratio, retentions_estimated)
        VALUES (:id, :ref, :name, :amount, :currency, :type, :date,
                :entity_id, :is_real, :source, :product_type, :created_at,
                :isin, :ticker, :market, :shares, :price, :net_amount,
                :fees, :retentions, :order_date, :linked_tx, :interests,
                :iban, :portfolio_name, :product_subtype, :asset_contract_address,
                :entity_account_id, :split_ratio, :retentions_estimated)
    """

    INSERT_ACCOUNT = """
        INSERT INTO account_transactions (id, ref, name, amount, currency, type, date,
                                          entity_id, is_real, source, created_at,
                                          fees, retentions, interest_rate, avg_balance, net_amount,
                                          entity_account_id, counterparty, iban, linked_tx, labels_locked,
                                          retentions_estimated)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    INVESTMENT_SELECT_BASE = """
        SELECT it.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.type       as entity_type,
               e.origin     as entity_origin,
               e.natural_id AS entity_natural_id,
               e.icon_url   AS icon_url
        FROM investment_transactions it
            JOIN entities e ON it.entity_id = e.id
            LEFT JOIN entity_accounts ea ON it.entity_account_id = ea.id
        WHERE (it.entity_account_id IS NULL OR ea.deleted_at IS NULL)
    """

    ACCOUNT_SELECT_BASE = """
        SELECT at.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.natural_id AS entity_natural_id,
               e.type       as entity_type,
               e.origin     as entity_origin,
               e.icon_url   AS icon_url
        FROM account_transactions at
            JOIN entities e ON at.entity_id = e.id
            LEFT JOIN entity_accounts ea ON at.entity_account_id = ea.id
        WHERE (at.entity_account_id IS NULL OR ea.deleted_at IS NULL)
    """

    ACCOUNT_COUNT_BASE = """
        SELECT COUNT(*)
        FROM account_transactions at
            LEFT JOIN entity_accounts ea ON at.entity_account_id = ea.id
        WHERE (at.entity_account_id IS NULL OR ea.deleted_at IS NULL)
    """

    GET_REFS_BY_ENTITY = """
        SELECT ref
        FROM investment_transactions
        WHERE entity_id = ?
        UNION
        SELECT ref
        FROM account_transactions
        WHERE entity_id = ?
    """

    GET_REF_KEYS_BY_ENTITIES = """
        SELECT entity_id, product_type, ref
        FROM investment_transactions
        WHERE entity_id IN ({entities})
        UNION
        SELECT entity_id, 'ACCOUNT', ref
        FROM account_transactions
        WHERE entity_id IN ({entities})
    """

    GET_LATEST_REAL_ACCOUNT_TX_DATE = """
        SELECT MAX(date)
        FROM account_transactions
        WHERE entity_id = ? AND source = 'REAL'
    """

    INVESTMENT_SELECT_BY_ENTITY = """
        SELECT it.*,
               e.name       AS entity_name,
               e.id         AS entity_id,
               e.type       as entity_type,
               e.origin     AS entity_origin,
               e.natural_id AS entity_natural_id,
               e.icon_url   AS icon_url
        FROM investment_transactions it
            JOIN entities e ON it.entity_id = e.id
        WHERE it.entity_id = ?
    """

    ACCOUNT_SELECT_BY_ENTITY = """
        SELECT at.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.natural_id AS entity_natural_id,
               e.type       AS entity_type,
               e.origin     AS entity_origin,
               e.icon_url   AS icon_url
        FROM account_transactions at
            JOIN entities e ON at.entity_id = e.id
        WHERE at.entity_id = ?
    """

    GET_REFS_BY_ENTITY_ACCOUNT = """
        SELECT ref
        FROM investment_transactions
        WHERE entity_account_id = ?
        UNION
        SELECT ref
        FROM account_transactions
        WHERE entity_account_id = ?
    """

    INVESTMENT_AND_ACCOUNT_BY_ENTITY_AND_SOURCE = """
        SELECT it.*,
               e.name       AS entity_name,
               e.id         AS entity_id,
               e.type       as entity_type,
               e.origin     AS entity_origin,
               e.natural_id AS entity_natural_id,
               e.icon_url   AS icon_url
        FROM investment_transactions it
            JOIN entities e ON it.entity_id = e.id
        WHERE it.entity_id = ? AND it.source = ?
    """

    ACCOUNT_BY_ENTITY_AND_SOURCE = """
        SELECT at.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.natural_id AS entity_natural_id,
               e.type       AS entity_type,
               e.origin     AS entity_origin,
               e.icon_url   AS icon_url
        FROM account_transactions at
            JOIN entities e ON at.entity_id = e.id
        WHERE at.entity_id = ? AND at.source = ?
    """

    GET_REFS_BY_SOURCE_TYPE = """
        SELECT ref
        FROM investment_transactions
        WHERE is_real = ?
        UNION
        SELECT ref
        FROM account_transactions
        WHERE is_real = ?
    """

    GET_BY_FILTERS_BASE = """
        SELECT tx.*,
               e.name       AS entity_name,
               e.type       as entity_type,
               e.origin     as entity_origin,
               e.natural_id as entity_natural_id,
               e.icon_url   AS icon_url
        FROM (
            SELECT id,
                   ref,
                   name,
                   amount,
                   currency,
                   type,
                   date,
                   entity_id,
                   is_real,
                   source,
                   product_type,
                   fees,
                   retentions,
                   retentions_estimated,
                   NULL AS interest_rate,
                   NULL AS avg_balance,
                   isin,
                   ticker,
                   asset_contract_address,
                   market,
                   shares,
                   price,
                   net_amount,
                   order_date,
                   linked_tx,
                   interests,
                   iban,
                   portfolio_name,
                   product_subtype,
                   entity_account_id,
                   split_ratio,
                   NULL      AS counterparty,
                   FALSE     AS labels_locked
            FROM investment_transactions
            UNION ALL
            SELECT id,
                   ref,
                   name,
                   amount,
                   currency,
                   type,
                   date,
                   entity_id,
                   is_real,
                   source,
                   'ACCOUNT' AS product_type,
                   fees,
                   retentions,
                   retentions_estimated,
                   interest_rate,
                   avg_balance,
                   NULL      AS isin,
                   NULL      AS ticker,
                   NULL      AS asset_contract_address,
                   NULL      AS market,
                   NULL      AS shares,
                   NULL      AS price,
                   net_amount,
                   NULL      AS order_date,
                   linked_tx,
                   NULL      AS interests,
                   iban,
                   NULL      AS portfolio_name,
                   NULL      AS product_subtype,
                   entity_account_id,
                   NULL      AS split_ratio,
                   counterparty,
                   labels_locked
            FROM account_transactions
        ) tx
            JOIN entities e ON tx.entity_id = e.id
            LEFT JOIN entity_accounts ea ON tx.entity_account_id = ea.id
        WHERE (tx.entity_account_id IS NULL OR ea.deleted_at IS NULL)
    """

    DELETE_INVESTMENT_BY_SOURCE = "DELETE FROM investment_transactions WHERE source = ?"
    DELETE_ACCOUNT_BY_SOURCE = "DELETE FROM account_transactions WHERE source = ?"

    GET_INVESTMENT_BY_ID = """
        SELECT it.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.type       AS entity_type,
               e.origin     AS entity_origin,
               e.natural_id AS entity_natural_id,
               e.icon_url   AS icon_url
        FROM investment_transactions it
            JOIN entities e ON it.entity_id = e.id
        WHERE it.id = ?
    """

    GET_ACCOUNT_BY_ID = """
        SELECT at.*,
               e.id         AS entity_id,
               e.name       AS entity_name,
               e.type       AS entity_type,
               e.origin     AS entity_origin,
               e.natural_id AS entity_natural_id,
               e.icon_url   AS icon_url
        FROM account_transactions at
            JOIN entities e ON at.entity_id = e.id
        WHERE at.id = ?
    """

    DELETE_BY_ID_INVESTMENT = "DELETE FROM investment_transactions WHERE id = ?"
    DELETE_BY_ID_ACCOUNT = "DELETE FROM account_transactions WHERE id = ?"

    RENAME_INVESTMENT = """
        UPDATE investment_transactions
        SET name = ?
        WHERE entity_account_id = ?
          AND ref = ?
    """

    DELETE_INVESTMENT_BY_ENTITY_ACCOUNT = (
        "DELETE FROM investment_transactions WHERE entity_account_id = ?"
    )
    DELETE_ACCOUNT_BY_ENTITY_ACCOUNT = (
        "DELETE FROM account_transactions WHERE entity_account_id = ?"
    )
    WITH_REF_IN = " AND ref IN (SELECT value FROM json_each(?))"

    DELETE_INVESTMENT_BY_ENTITY_AND_SOURCE = (
        "DELETE FROM investment_transactions WHERE entity_id = ? AND source = ?"
    )
    DELETE_ACCOUNT_BY_ENTITY_AND_SOURCE = (
        "DELETE FROM account_transactions WHERE entity_id = ? AND source = ?"
    )
