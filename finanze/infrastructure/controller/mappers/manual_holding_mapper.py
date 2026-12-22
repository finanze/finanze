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
from domain.money import CRYPTO_DECIMALS, SHARE_DECIMALS, round_shares
from domain.transactions import HOLDING_TRADE_TX_TYPES, TxType
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)


def _number(value: Optional[Dezimal]) -> Optional[float]:
    return float(value) if value is not None else None


def map_entry_ids(entry_ids: dict[UUID, UUID]) -> dict[str, str]:
    """The id a save gave each entry, by the one it had."""
    return {str(previous): str(current) for previous, current in entry_ids.items()}


def _dezimal(value: Any, field: str) -> Dezimal:
    if value is None or value == "":
        raise ValueError(f"Missing {field}")
    return Dezimal(str(value))


def holding_product_type(raw: Any) -> ProductType:
    product_type = ProductType(raw)
    if product_type not in HOLDING_PRODUCT_TYPES:
        raise ValueError(f"Not a stock, fund or coin: {product_type.value}")
    return product_type


def _amount_and_shares(
    item: dict, product_type: ProductType
) -> tuple[Optional[Dezimal], Dezimal]:
    """The amount typed, if any, and the shares, which follow it when left
    out."""
    raw_amount = item.get("amount")
    amount = None if raw_amount in (None, "") else _dezimal(raw_amount, "amount")
    if item.get("shares") in (None, "") and amount is not None:
        price = _dezimal(item.get("price"), "price")
        if price > 0:
            return amount, round_shares(
                amount / price,
                CRYPTO_DECIMALS
                if product_type == ProductType.CRYPTO
                else SHARE_DECIMALS,
            )
    return amount, _dezimal(item.get("shares"), "shares")


def _price(item: dict, received: bool) -> Dezimal:
    # what was received has no price to tell when the day's is not known
    if received and item.get("price") in (None, ""):
        return Dezimal(0)
    return _dezimal(item.get("price"), "price")


def map_trade_request(body: dict) -> TradeManualPositionRequest:
    kind = TxType(body["kind"])
    if kind not in HOLDING_TRADE_TX_TYPES:
        raise ValueError("kind must be BUY, SELL or REWARD")
    product_type = holding_product_type(body["product_type"])
    received = kind == TxType.REWARD
    if received:
        amount, shares = None, _dezimal(body.get("shares"), "shares")
    else:
        amount, shares = _amount_and_shares(body, product_type)
    return TradeManualPositionRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=product_type,
        entry_id=UUID(body["entry_id"]),
        kind=kind,
        date=date.fromisoformat(body["date"]),
        shares=shares,
        price=_price(body, received),
        fees=Dezimal(0) if received else Dezimal(str(body.get("fees") or 0)),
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
                "received": lot.received,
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


def _map_purchase(item: dict, product_type: ProductType) -> ManualPurchase:
    received = bool(item.get("received", False))
    if received:
        amount, shares = None, _dezimal(item.get("shares"), "shares")
    else:
        amount, shares = _amount_and_shares(item, product_type)
    return ManualPurchase(
        date=date.fromisoformat(item["date"]),
        shares=shares,
        price=_price(item, received),
        fees=Dezimal(0) if received else Dezimal(str(item.get("fees") or 0)),
        amount=amount,
        received=received,
    )


def map_history_request(body: dict) -> CompleteManualHistoryRequest:
    product_type = holding_product_type(body["product_type"])
    return CompleteManualHistoryRequest(
        entity_id=UUID(body["entity_id"]),
        product_type=product_type,
        entry_id=UUID(body["entry_id"]),
        purchases=[
            _map_purchase(item, product_type) for item in body.get("purchases") or []
        ],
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
        "entry_ids": map_entry_ids(result.entry_ids),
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
