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
        SELECT ap.id, gp.date, ap.structure, ap.pending_amount, ap.market_value,
               ap.value_source, ap.value_date
        FROM alternative_positions ap
            JOIN global_positions gp ON gp.id = ap.global_position_id
        WHERE ap.asset_key = ?
          AND gp.entity_id = ?
          AND COALESCE(gp.entity_account_id, '') = ?
        ORDER BY gp.date
    """

    UPDATE_SNAPSHOT_VALUE = """
        UPDATE alternative_positions
        SET market_value = ?, value_source = ?, value_date = ?
        WHERE id = ?
    """
