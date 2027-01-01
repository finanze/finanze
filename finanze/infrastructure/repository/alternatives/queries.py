from enum import Enum


class AlternativeValuationQueries(str, Enum):
    GET_BY_ENTITY = """
        SELECT *
        FROM alternative_valuations
        WHERE entity_id = ?
          AND COALESCE(entity_account_id, '') = ?
        ORDER BY date
    """

    GET_BY_ID = "SELECT * FROM alternative_valuations WHERE id = ?"

    DELETE_SAME_DAY = """
        DELETE FROM alternative_valuations
        WHERE entity_id = ?
          AND COALESCE(entity_account_id, '') = ?
          AND asset_key = ?
          AND date = ?
    """

    INSERT = """
        INSERT INTO alternative_valuations (id, entity_id, entity_account_id, asset_key, date, value,
                                            pending_amount, note, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    DELETE = "DELETE FROM alternative_valuations WHERE id = ?"

    GET_SNAPSHOTS = """
        SELECT ap.id, gp.date, ap.structure, ap.currency, ap.amount, ap.pending_amount,
               ap.market_value, ap.value_source, ap.value_date
        FROM alternative_positions ap
            JOIN global_positions gp ON gp.id = ap.global_position_id
        WHERE ap.asset_key = ?
          AND gp.entity_id = ?
          AND COALESCE(gp.entity_account_id, '') = ?
        ORDER BY gp.date
    """

    UPDATE_SNAPSHOT = """
        UPDATE alternative_positions
        SET currency = ?, amount = ?, pending_amount = ?, market_value = ?, value_source = ?, value_date = ?
        WHERE id = ?
    """

    REMOVE_MANUAL_SNAPSHOTS = """
        DELETE FROM alternative_positions
        WHERE asset_key = ?
          AND global_position_id IN (
              SELECT id
              FROM global_positions
              WHERE entity_id = ?
                AND source = 'MANUAL'
                AND substr(date, 1, 10) >= ?
                AND substr(date, 1, 10) < ?
          )
    """

    GET_MANUAL_POSITIONS_WITHOUT = """
        SELECT gp.id
        FROM global_positions gp
        WHERE gp.entity_id = ?
          AND gp.source = 'MANUAL'
          AND substr(gp.date, 1, 10) >= ?
          AND NOT EXISTS (
              SELECT 1
              FROM alternative_positions ap
              WHERE ap.global_position_id = gp.id
                AND ap.asset_key = ?
          )
    """

    COPY_SNAPSHOT = """
        INSERT INTO alternative_positions (id, global_position_id, asset_key, name, structure, category, state,
                                           currency, amount, pending_amount, market_value, value_source, value_date,
                                           start, last_invest_date, interest_rate, maturity, info)
        SELECT ?, ?, asset_key, name, structure, category, state,
               currency, amount, pending_amount, market_value, value_source, value_date,
               start, last_invest_date, interest_rate, maturity, info
        FROM alternative_positions
        WHERE id = ?
    """
