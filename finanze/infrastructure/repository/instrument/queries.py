from enum import Enum


class InstrumentQueries(str, Enum):
    GET_ALL = """
        SELECT id, asset_key, kind, name, issuer, asset_type, checked_at, answered
        FROM instruments
        ORDER BY name, id
    """

    GET_BY_KEY = """
        SELECT id, asset_key, kind, name, issuer, asset_type, checked_at, answered
        FROM instruments
        WHERE asset_key = ?
    """

    GET_ALL_EXPOSURES = """
        SELECT instrument_id, dimension, weights, source, updated_at, is_manual, origin
        FROM instrument_exposures
        ORDER BY instrument_id, dimension, is_manual
    """

    GET_EXPOSURES = """
        SELECT instrument_id, dimension, weights, source, updated_at, is_manual, origin
        FROM instrument_exposures
        WHERE instrument_id = ?
        ORDER BY dimension, is_manual
    """

    SAVE = """
        INSERT INTO instruments (id, asset_key, kind, name, issuer, asset_type,
                                 checked_at, answered, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (id) DO UPDATE SET kind       = excluded.kind,
                                       name       = excluded.name,
                                       issuer     = excluded.issuer,
                                       asset_type = excluded.asset_type,
                                       checked_at = excluded.checked_at,
                                       answered   = excluded.answered,
                                       updated_at = excluded.updated_at
    """

    MARK_CHECKED = "UPDATE instruments SET checked_at = ?, answered = ? WHERE id = ?"

    SAVE_EXPOSURE = """
        INSERT INTO instrument_exposures (instrument_id, dimension, is_manual, weights,
                                          source, updated_at, origin)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (instrument_id, dimension, is_manual)
            DO UPDATE SET weights    = excluded.weights,
                          source     = excluded.source,
                          updated_at = excluded.updated_at,
                          origin     = excluded.origin
    """

    DELETE_CHOSEN_EXPOSURE = """
        DELETE FROM instrument_exposures
        WHERE instrument_id = ? AND dimension = ? AND (is_manual = 1 OR source = 'AI')
    """


class StockIdentityQueries(str, Enum):
    GET_BY_ENTITY = """
        SELECT sp.ticker, COALESCE(sp.isin, '') AS isin, sp.type
        FROM stock_positions sp
            JOIN global_positions gp ON gp.id = sp.global_position_id
        WHERE gp.entity_id = :entity_id AND gp.source = 'REAL'
        UNION
        SELECT COALESCE(it.ticker, ''), COALESCE(it.isin, ''), it.product_subtype
        FROM investment_transactions it
        WHERE it.entity_id = :entity_id AND it.source = 'REAL'
          AND it.product_type = 'STOCK_ETF'
    """

    CORRECT_POSITIONS = """
        UPDATE stock_positions
        SET isin = :right_isin, type = :right_type
        WHERE ticker = :ticker AND COALESCE(isin, '') = :isin AND type IS :type
          AND global_position_id IN (SELECT id
                                     FROM global_positions
                                     WHERE entity_id = :entity_id AND source = 'REAL')
    """

    CORRECT_TRANSACTIONS = """
        UPDATE investment_transactions
        SET isin = :right_isin, product_subtype = :right_type
        WHERE COALESCE(ticker, '') = :ticker AND COALESCE(isin, '') = :isin
          AND product_subtype IS :type
          AND entity_id = :entity_id AND source = 'REAL' AND product_type = 'STOCK_ETF'
    """

    MOVE_GOAL = """
        UPDATE investment_goals
        SET asset_key = :right_isin
        WHERE product_type = 'STOCK_ETF' AND UPPER(asset_key) = UPPER(:ticker)
          AND NOT EXISTS (SELECT 1
                          FROM investment_goals
                          WHERE product_type = 'STOCK_ETF'
                            AND UPPER(asset_key) = :right_isin)
    """

    MOVE_INSTRUMENT = """
        UPDATE instruments
        SET asset_key = :right_isin
        WHERE asset_key = UPPER(:ticker)
          AND NOT EXISTS (SELECT 1 FROM instruments WHERE asset_key = :right_isin)
    """
