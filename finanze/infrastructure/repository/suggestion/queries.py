from enum import Enum


class DiscardedSuggestionQueries(str, Enum):
    GET_DAYS = """
        SELECT day
        FROM discarded_suggestions
        WHERE kind = ? AND entity_id = ? AND product_type = ? AND asset_key = ?
    """

    INSERT = """
        INSERT INTO discarded_suggestions (id, kind, entity_id, product_type,
                                           asset_key, day, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (kind, entity_id, product_type, asset_key, day) DO NOTHING
    """

    DELETE = """
        DELETE FROM discarded_suggestions
        WHERE kind = ? AND entity_id = ? AND product_type = ? AND asset_key = ?
          AND day = ?
    """
