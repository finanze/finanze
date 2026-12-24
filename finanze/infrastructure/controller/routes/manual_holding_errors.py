from quart import jsonify

from domain.manual_holdings import InvalidManualTrade


def invalid_holding_request_response(error: Exception):
    return jsonify({"code": "INVALID_REQUEST", "message": str(error)}), 400


def holding_not_found_response(error: Exception):
    return jsonify({"code": "NOT_FOUND", "message": str(error)}), 404


def invalid_manual_trade_response(error: InvalidManualTrade):
    """400 telling the client which rule the trade broke, so it can explain."""
    return jsonify(
        {
            "code": "INVALID_TRADE",
            "reason": error.reason.value,
            "date": error.day.isoformat() if error.day else None,
            "limit": str(error.limit) if error.limit is not None else None,
        }
    ), 400
