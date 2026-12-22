from enum import Enum


class DiscardedDividendQueries(str, Enum):
    GET_EX_DATES = """
        SELECT ex_date
        FROM discarded_dividends
        WHERE entity_id = ? AND product_type = ? AND asset_key = ?
    """

    INSERT = """
        INSERT INTO discarded_dividends (id, entity_id, product_type, asset_key,
                                         ex_date, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (entity_id, product_type, asset_key, ex_date) DO NOTHING
    """

    DELETE = """
        DELETE FROM discarded_dividends
        WHERE entity_id = ? AND product_type = ? AND asset_key = ? AND ex_date = ?
    """
