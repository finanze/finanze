from datetime import date
from typing import Any, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.dividends import (
    DIVIDEND_PRODUCT_TYPES,
    DiscardManualDividendRequest,
    ManualDividends,
    NewManualDividend,
    RecordManualDividendsRequest,
    RecordManualDividendsResult,
)
from domain.global_position import ProductType
from domain.manual_holdings import ManualHoldingRequest
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)


def _number(value: Optional[Dezimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _day(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value else None


def _dezimal(value: Any, field: str) -> Dezimal:
    if value is None or value == "":
        raise ValueError(f"Missing {field}")
    number = Dezimal(str(value))
    if not number.val.is_finite():
        raise ValueError(f"Invalid {field}")
    return number


def _product_type(raw: Any) -> ProductType:
    product_type = ProductType(raw)
    if product_type not in DIVIDEND_PRODUCT_TYPES:
        raise ValueError(f"Not a stock or fund: {product_type.value}")
    return product_type


def map_find_dividends_request(entry_id: str, args) -> ManualHoldingRequest:
    return ManualHoldingRequest(
        entity_id=UUID(args["entity_id"]),
        product_type=_product_type(args["product_type"]),
        entry_id=UUID(entry_id),
    )


def map_manual_dividends(result: ManualDividends) -> dict:
    return {
        "status": result.status.value,
        "suggestions": [
            {
                "ex_date": suggestion.ex_date.isoformat(),
                "date": suggestion.date.isoformat(),
                "pay_date_known": suggestion.pay_date_known,
                "shares": _number(suggestion.shares),
                "certainty": suggestion.certainty.value,
                "per_share": _number(suggestion.per_share),
                "per_share_currency": suggestion.per_share_currency,
                "amount": _number(suggestion.amount),
                "price": _number(suggestion.price),
                "currency": suggestion.currency,
                "discarded": suggestion.discarded,
            }
            for suggestion in result.suggestions
        ],
        "already_recorded": result.already_recorded,
        "unknown_shares": result.unknown_shares,
        "first_recorded": _day(result.first_recorded),
        "searched_since": _day(result.searched_since),
        "retention_rate": _number(result.retention_rate),
        "source": result.source,
        "symbol": result.symbol,
    }


def _map_new_dividend(item: dict) -> NewManualDividend:
    currency = item["currency"]
    if not isinstance(currency, str):
        raise ValueError("Invalid currency")
    price = item.get("price")
    return NewManualDividend(
        ex_date=date.fromisoformat(item["ex_date"]),
        date=date.fromisoformat(item["date"]),
        shares=_dezimal(item.get("shares"), "shares"),
        amount=_dezimal(item.get("amount"), "amount"),
        currency=currency.strip().upper(),
        retentions=_dezimal(item.get("retentions") or 0, "retentions"),
        price=None if price in (None, "") else _dezimal(price, "price"),
    )


def map_record_dividends_request(body: dict) -> RecordManualDividendsRequest:
    return RecordManualDividendsRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        dividends=[_map_new_dividend(item) for item in body["dividends"]],
    )


def map_record_dividends_result(result: RecordManualDividendsResult) -> dict:
    return {"transactions": map_manual_transaction_changes(result.transactions)}


def map_discard_dividend_request(body: dict) -> DiscardManualDividendRequest:
    discarded = body.get("discarded", True)
    if not isinstance(discarded, bool):
        raise ValueError("discarded must be true or false")
    return DiscardManualDividendRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        ex_date=date.fromisoformat(body["ex_date"]),
        discarded=discarded,
    )
