from enum import Enum


class GoalQueries(str, Enum):
    GET_ALL = """
        SELECT id, product_type, asset_key, asset_name, metric, target_amount,
               currency, start_date, target_date, created_at
        FROM investment_goals
        ORDER BY created_at, id
    """

    GET_BY_ID = """
        SELECT id, product_type, asset_key, asset_name, metric, target_amount,
               currency, start_date, target_date, created_at
        FROM investment_goals
        WHERE id = ?
    """

    INSERT = """
        INSERT INTO investment_goals (id, product_type, asset_key, asset_name, metric,
                                      target_amount, currency, start_date, target_date,
                                      created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    UPDATE = """
        UPDATE investment_goals
        SET asset_name = ?, metric = ?, target_amount = ?, currency = ?,
            start_date = ?, target_date = ?
        WHERE id = ?
    """

    DELETE = "DELETE FROM investment_goals WHERE id = ?"
