from datetime import date
from typing import Any, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    HOLDING_PRODUCT_TYPES,
    CompleteManualHistoryRequest,
    CompleteManualHistoryResult,
    ManualHoldingLots,
    ManualHoldingRequest,
    ManualHoldingTransactionsSummary,
    ManualTradeResult,
    TradeManualPositionRequest,
)
from domain.money import round_shares
from domain.transactions import TxType
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)


def _number(value: Optional[Dezimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _dezimal(value: Any, field: str) -> Dezimal:
    if value is None or value == "":
        raise ValueError(f"Missing {field}")
    return Dezimal(str(value))


def holding_product_type(raw: Any) -> ProductType:
    product_type = ProductType(raw)
    if product_type not in HOLDING_PRODUCT_TYPES:
        raise ValueError(f"Not a stock or fund: {product_type.value}")
    return product_type


def _amount_and_shares(item: dict) -> tuple[Optional[Dezimal], Dezimal]:
    """The amount typed, if any, and the shares, which follow it when left
    out."""
    raw_amount = item.get("amount")
    amount = None if raw_amount in (None, "") else _dezimal(raw_amount, "amount")
    if item.get("shares") in (None, "") and amount is not None:
        price = _dezimal(item.get("price"), "price")
        if price > 0:
            return amount, round_shares(amount / price)
    return amount, _dezimal(item.get("shares"), "shares")


def map_trade_request(body: dict) -> TradeManualPositionRequest:
    kind = TxType(body["kind"])
    if kind not in (TxType.BUY, TxType.SELL):
        raise ValueError("kind must be BUY or SELL")
    amount, shares = _amount_and_shares(body)
    return TradeManualPositionRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=holding_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        kind=kind,
        date=date.fromisoformat(body["date"]),
        shares=shares,
        price=_dezimal(body.get("price"), "price"),
        fees=Dezimal(str(body.get("fees") or 0)),
        preview=bool(body.get("preview", False)),
        amount=amount,
    )


def map_trade_result(result: ManualTradeResult) -> dict:
    return {
        "kind": result.kind.value,
        "shares": _number(result.shares),
        "initial_investment": _number(result.initial_investment),
        "average_buy_price": _number(result.average_buy_price),
        "market_value": _number(result.market_value),
        "closes_position": result.closes_position,
        "realized_gain": _number(result.realized_gain),
        "cost_sold": _number(result.cost_sold),
        "proceeds": _number(result.proceeds),
        "entry_id": str(result.entry_id) if result.entry_id else None,
        "transactions": map_manual_transaction_changes(result.transactions),
    }


def map_holding_request(entry_id: str, args) -> ManualHoldingRequest:
    return ManualHoldingRequest(
        entity_id=UUID(args["entity_id"]),
        product_type=holding_product_type(args["product_type"]),
        entry_id=UUID(entry_id),
    )


def map_lots(lots: ManualHoldingLots) -> dict:
    return {
        "shares": _number(lots.shares),
        "cost": _number(lots.cost),
        "explained_shares": _number(lots.explained_shares),
        "unexplained_shares": _number(lots.unexplained_shares),
        "unexplained_unit_cost": _number(lots.unexplained_unit_cost),
        "unexplained_cost_estimated": lots.unexplained_cost_estimated,
        "excess_shares": _number(lots.excess_shares),
        "cost_mismatch": lots.cost_mismatch,
        "lots": [
            {
                "date": lot.day.isoformat() if lot.day else None,
                "shares": _number(lot.shares),
                "cost": _number(lot.cost),
                "tx_id": str(lot.tx_id) if lot.tx_id else None,
            }
            for lot in lots.lots
        ],
        "sales": [
            {
                "date": sale.day.isoformat(),
                "shares": _number(sale.shares),
                "proceeds": _number(sale.proceeds),
                "cost": _number(sale.cost),
                "tx_id": str(sale.tx_id) if sale.tx_id else None,
            }
            for sale in lots.sales
        ],
        "transaction_ids": [str(tx_id) for tx_id in lots.transaction_ids],
        "first_recorded": lots.first_recorded.isoformat()
        if lots.first_recorded
        else None,
        "trades_after": lots.trades_after.isoformat() if lots.trades_after else None,
        "purchase_windows": [
            {
                "after": window.after.isoformat() if window.after else None,
                "until": window.until.isoformat(),
                "shares": _number(window.shares),
            }
            for window in lots.purchase_windows
        ],
    }


def _map_purchase(item: dict) -> ManualPurchase:
    amount, shares = _amount_and_shares(item)
    return ManualPurchase(
        date=date.fromisoformat(item["date"]),
        shares=shares,
        price=_dezimal(item.get("price"), "price"),
        fees=Dezimal(str(item.get("fees") or 0)),
        amount=amount,
    )


def map_history_request(body: dict) -> CompleteManualHistoryRequest:
    return CompleteManualHistoryRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=holding_product_type(body["product_type"]),
        entry_id=UUID(body["entry_id"]),
        purchases=[_map_purchase(item) for item in body.get("purchases") or []],
        update_cost=bool(body.get("update_cost", False)),
        preview=bool(body.get("preview", False)),
    )


def map_history_result(result: CompleteManualHistoryResult) -> dict:
    return {
        "explains_everything": result.explains_everything,
        "cost": _number(result.cost),
        "current_cost": _number(result.current_cost),
        "can_update_cost": result.can_update_cost,
        "entry_id": str(result.entry_id) if result.entry_id else None,
        "transactions": map_manual_transaction_changes(result.transactions),
    }


def map_holding_transactions(
    summaries: list[ManualHoldingTransactionsSummary],
) -> list[dict]:
    return [
        {
            "entity_id": str(summary.entity_id),
            "entry_id": str(summary.entry_id),
            "product_type": summary.product_type.value,
            "transaction_ids": [str(tx_id) for tx_id in summary.transaction_ids],
            "can_complete_history": summary.can_complete_history,
        }
        for summary in summaries
    ]
