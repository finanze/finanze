from datetime import date
from typing import Any
from uuid import UUID

from domain.global_position import ProductType
from domain.manual_holdings import ManualHoldingRequest
from domain.splits import (
    SPLIT_PRODUCT_TYPES,
    ApplyManualSplitRequest,
    ApplyManualSplitResult,
    DiscardManualSplitRequest,
    ManualSplits,
)
from infrastructure.controller.mappers.manual_holding_mapper import map_entry_ids
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)


def _product_type(raw: Any) -> ProductType:
    product_type = ProductType(raw)
    if product_type not in SPLIT_PRODUCT_TYPES:
        raise ValueError(f"Not a stock: {product_type.value}")
    return product_type


def _shares(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid {field}")
    return value


def map_find_splits_request(entry_id: str, args) -> ManualHoldingRequest:
    return ManualHoldingRequest(
        entity_id=UUID(args["entity_id"]),
        product_type=_product_type(args["product_type"]),
        entry_id=UUID(entry_id),
    )


def map_manual_splits(result: ManualSplits) -> dict:
    return {
        "suggestions": [
            {
                "date": suggestion.split.day.isoformat(),
                "new": suggestion.split.new,
                "old": suggestion.split.old,
                "shares": float(suggestion.shares),
                "shares_after": float(suggestion.shares_after),
                "market_value": float(suggestion.market_value),
                "market_value_after": float(suggestion.market_value_after),
                "currency": suggestion.currency,
                "discarded": suggestion.discarded,
            }
            for suggestion in result.suggestions
        ]
    }


def map_apply_split_request(body: dict) -> ApplyManualSplitRequest:
    return ApplyManualSplitRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        day=date.fromisoformat(body["date"]),
        new=_shares(body["new"], "new"),
        old=_shares(body["old"], "old"),
    )


def map_apply_split_result(result: ApplyManualSplitResult) -> dict:
    return {
        "entry_ids": map_entry_ids(result.entry_ids),
        "transactions": map_manual_transaction_changes(result.transactions),
    }


def map_discard_split_request(body: dict) -> DiscardManualSplitRequest:
    discarded = body.get("discarded", True)
    if not isinstance(discarded, bool):
        raise ValueError("discarded must be true or false")
    return DiscardManualSplitRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        day=date.fromisoformat(body["date"]),
        discarded=discarded,
    )
