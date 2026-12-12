from datetime import date
from typing import Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.goal import Goal, GoalMetric


def _optional_str(value, field: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    return value.strip() or None


def _optional_date(value, field: str) -> Optional[date]:
    text = _optional_str(value, field)
    return date.fromisoformat(text[:10]) if text else None


def _amount(value) -> Dezimal:
    if value is None or isinstance(value, bool):
        raise ValueError("target_amount is required")
    amount = Dezimal(value if isinstance(value, (int, float)) else str(value))
    if not amount.val.is_finite():
        raise ValueError("target_amount must be a finite number")
    return amount


def _currency(value) -> str:
    if not isinstance(value, str):
        raise ValueError("currency is required")
    return value


def map_goal(body: dict, goal_id: Optional[UUID] = None) -> Goal:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")
    return Goal(
        id=goal_id,
        product_type=ProductType(body["product_type"]),
        target_amount=_amount(body.get("target_amount")),
        currency=_currency(body.get("currency")),
        metric=GoalMetric(body.get("metric") or GoalMetric.VALUE),
        asset_key=_optional_str(body.get("asset_key"), "asset_key"),
        asset_name=_optional_str(body.get("asset_name"), "asset_name"),
        start_date=_optional_date(body.get("start_date"), "start_date"),
        target_date=_optional_date(body.get("target_date"), "target_date"),
    )
