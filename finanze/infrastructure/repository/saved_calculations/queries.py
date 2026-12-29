from enum import Enum


class SavedCalculationQueries(str, Enum):
    GET_ALL = """
        SELECT id, type, name, data, created_at, updated_at
        FROM saved_calculations
        ORDER BY created_at, id
    """

    GET_BY_ID = """
        SELECT id, type, name, data, created_at, updated_at
        FROM saved_calculations
        WHERE id = ?
    """

    INSERT = """
        INSERT INTO saved_calculations (id, type, name, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """

    UPDATE = """
        UPDATE saved_calculations
        SET name = ?, data = ?, updated_at = ?
        WHERE id = ?
    """

    DELETE = "DELETE FROM saved_calculations WHERE id = ?"
