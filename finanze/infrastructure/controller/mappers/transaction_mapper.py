from datetime import datetime
from typing import Optional
from uuid import UUID

from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.global_position import ManualTransactionChanges, ProductType
from domain.transactions import (
    MAX_COUNTERPARTY_LENGTH,
    AccountTx,
    AddManualTransactionRequest,
    AlternativeTx,
    BaseTx,
    CryptoCurrencyTx,
    DepositTx,
    FactoringTx,
    FundPortfolioTx,
    FundTx,
    LabelOrigin,
    RealEstateCFTx,
    StockTx,
    TxLabel,
    TxType,
    UpdateManualTransactionRequest,
    is_valid_iban_format,
    normalize_iban,
)


def _parse_datetime(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tzlocal())
    return dt


def _parse_manual_labels(body: dict) -> Optional[list[TxLabel]]:
    raw_labels = body.get("labels")
    if raw_labels is None:
        return None
    if not isinstance(raw_labels, list):
        raise ValueError("labels must be a list of label IDs")
    label_ids = list(dict.fromkeys(UUID(str(label_id)) for label_id in raw_labels))
    return [
        TxLabel(label_id=label_id, origin=LabelOrigin.MANUAL) for label_id in label_ids
    ]


def _build_account(body: dict, base_kwargs: dict, tx_id: Optional[UUID]) -> BaseTx:
    counterparty = (body.get("counterparty") or "").strip() or None
    if counterparty and len(counterparty) > MAX_COUNTERPARTY_LENGTH:
        raise ValueError("Counterparty is too long")
    iban = normalize_iban(body.get("iban"))
    if iban and not is_valid_iban_format(iban):
        raise ValueError("Invalid IBAN")
    labels = _parse_manual_labels(body)
    return AccountTx(
        id=tx_id,
        fees=Dezimal(body.get("fees", 0)),
        retentions=Dezimal(body.get("retentions", 0)),
        interest_rate=Dezimal(body["interest_rate"])
        if body.get("interest_rate") is not None
        else None,
        avg_balance=Dezimal(body["avg_balance"])
        if body.get("avg_balance") is not None
        else None,
        net_amount=None,
        counterparty=counterparty,
        iban=iban,
        labels=labels,
        labels_locked=bool(labels),
        **base_kwargs,
    )


def _require(body: dict, product_label: str, required: list[str]):
    missing = [f for f in required if f not in body]
    if missing:
        raise ValueError(f"Missing fields for {product_label}: {', '.join(missing)}")


def _split_decimal(body: dict, field: str, default: Optional[str] = None):
    value = body.get(field)
    if value in (None, ""):
        return Dezimal(default) if default is not None else None
    try:
        return Dezimal(value)
    except Exception as e:
        raise ValueError(f"Invalid {field}: {e}") from e


def _split_fields(body: dict, base_kwargs: dict) -> dict:
    _require(body, "SPLIT", ["split_ratio"])
    if base_kwargs["amount"] < 0:
        raise ValueError("SPLIT amount cannot be negative")

    ratio = _split_decimal(body, "split_ratio")
    if not ratio.val.is_finite() or ratio <= 0:
        raise ValueError("SPLIT ratio must be greater than zero")

    price = _split_decimal(body, "price", "0")
    fees = _split_decimal(body, "fees", "0")
    retentions = _split_decimal(body, "retentions", "0")
    shares = _split_decimal(body, "shares")
    if price < 0 or fees < 0 or retentions < 0 or (shares is not None and shares < 0):
        raise ValueError("SPLIT price, shares, fees, and retentions cannot be negative")
    if base_kwargs["amount"] > 0 and price <= 0:
        raise ValueError(
            "SPLIT price must be greater than zero when amount is positive"
        )

    return {
        "shares": shares,
        "price": price,
        "fees": fees,
        "retentions": retentions,
        "split_ratio": ratio,
    }


def _build_stock(body: dict, base_kwargs: dict, tx_id: Optional[UUID]) -> BaseTx:
    split_fields = None
    if base_kwargs["type"] == TxType.SPLIT:
        if not body.get("isin") and not body.get("ticker"):
            raise ValueError("SPLIT requires an ISIN or ticker for STOCK_ETF")
        split_fields = _split_fields(body, base_kwargs)
    else:
        _require(body, "STOCK_ETF", ["shares", "price", "fees"])

    order_date = _parse_datetime(body["order_date"]) if body.get("order_date") else None
    return StockTx(
        id=tx_id,
        isin=body.get("isin"),
        ticker=body.get("ticker"),
        market=body.get("market"),
        shares=split_fields["shares"] if split_fields else Dezimal(body["shares"]),
        price=split_fields["price"] if split_fields else Dezimal(body["price"]),
        net_amount=None,
        fees=split_fields["fees"] if split_fields else Dezimal(body["fees"]),
        retentions=(
            split_fields["retentions"]
            if split_fields
            else Dezimal(body["retentions"])
            if body.get("retentions") is not None
            else None
        ),
        order_date=order_date,
        linked_tx=body.get("linked_tx"),
        equity_type=body.get("equity_type"),
        split_ratio=split_fields["split_ratio"] if split_fields else None,
        **base_kwargs,
    )


def _build_fund(body: dict, base_kwargs: dict, tx_id: Optional[UUID]) -> BaseTx:
    split_fields = None
    if base_kwargs["type"] == TxType.SPLIT:
        _require(body, "FUND", ["isin"])
        split_fields = _split_fields(body, base_kwargs)
    else:
        _require(body, "FUND", ["isin", "shares", "price", "fees"])

    order_date = _parse_datetime(body["order_date"]) if body.get("order_date") else None
    return FundTx(
        id=tx_id,
        isin=body["isin"],
        market=body.get("market"),
        shares=split_fields["shares"] if split_fields else Dezimal(body["shares"]),
        price=split_fields["price"] if split_fields else Dezimal(body["price"]),
        net_amount=None,
        fees=split_fields["fees"] if split_fields else Dezimal(body["fees"]),
        retentions=(
            split_fields["retentions"]
            if split_fields
            else Dezimal(body["retentions"])
            if body.get("retentions") is not None
            else None
        ),
        order_date=order_date,
        fund_type=body.get("fund_type"),
        split_ratio=split_fields["split_ratio"] if split_fields else None,
        **base_kwargs,
    )


def _build_fund_portfolio(
    body: dict, base_kwargs: dict, tx_id: Optional[UUID]
) -> BaseTx:
    _require(body, "FUND_PORTFOLIO", ["fees"])
    return FundPortfolioTx(
        id=tx_id,
        fees=Dezimal(body["fees"]),
        portfolio_name=body.get("portfolio_name"),
        iban=body.get("iban"),
        **base_kwargs,
    )


def _build_factoring_like(
    body: dict, base_kwargs: dict, tx_id: Optional[UUID], product_type: ProductType
) -> BaseTx:
    # net_amount removed; only fees and retentions required
    _require(body, product_type.value, ["fees", "retentions"])
    cls_map = {
        ProductType.FACTORING: FactoringTx,
        ProductType.REAL_ESTATE_CF: RealEstateCFTx,
        ProductType.DEPOSIT: DepositTx,
        ProductType.ALTERNATIVE: AlternativeTx,
    }
    cls = cls_map[product_type]
    return cls(
        id=tx_id,
        net_amount=None,
        fees=Dezimal(body["fees"]),
        retentions=Dezimal(body["retentions"]),
        **base_kwargs,
    )


def _build_crypto(body: dict, base_kwargs: dict, tx_id: Optional[UUID]) -> BaseTx:
    _require(body, "CRYPTO", ["symbol", "currency_amount", "price"])
    order_date = _parse_datetime(body["order_date"]) if body.get("order_date") else None
    return CryptoCurrencyTx(
        id=tx_id,
        symbol=body["symbol"],
        currency_amount=Dezimal(body["currency_amount"]),
        price=Dezimal(body["price"]),
        fees=Dezimal(body.get("fees", 0)),
        net_amount=None,
        retentions=Dezimal(body["retentions"])
        if body.get("retentions") is not None
        else None,
        order_date=order_date,
        contract_address=body.get("contract_address"),
        **base_kwargs,
    )


_DISPATCH = {
    ProductType.ACCOUNT: _build_account,
    ProductType.STOCK_ETF: _build_stock,
    ProductType.FUND: _build_fund,
    ProductType.FUND_PORTFOLIO: _build_fund_portfolio,
    ProductType.CRYPTO: _build_crypto,
}


def map_manual_transaction(body: dict, tx_id: Optional[UUID] = None) -> BaseTx:
    if not isinstance(body, dict):
        raise ValueError("Body must be a JSON object")

    try:
        product_type = ProductType(body["product_type"])
        entity_id = UUID(body["entity_id"])
        date_dt = _parse_datetime(body["date"])
    except KeyError as e:
        raise ValueError(f"Missing required field: {e.args[0]}") from e
    except TypeError as e:
        raise ValueError(str(e)) from e

    for field in ("ref", "name", "currency", "type"):
        if field not in body:
            raise ValueError(f"Missing required field: {field}")

    tx_type = TxType(body["type"])
    if tx_type == TxType.SPLIT and product_type not in (
        ProductType.STOCK_ETF,
        ProductType.FUND,
    ):
        raise ValueError("SPLIT is only supported for STOCK_ETF and FUND")

    if tx_type == TxType.REWARD and product_type != ProductType.CRYPTO:
        raise ValueError("REWARD is only supported for CRYPTO")

    raw_amount = body.get("amount")
    if tx_type == TxType.REWARD:
        # nothing is paid for a reward, whatever it was worth
        raw_amount = 0
        body = {
            **body,
            "fees": 0,
            "retentions": None,
            "price": body.get("price") or 0,
        }
    elif tx_type == TxType.SPLIT and raw_amount in (None, ""):
        raw_amount = 0
    elif raw_amount is None:
        raise ValueError("Missing required field: amount")

    try:
        amount = Dezimal(raw_amount)
    except Exception as e:
        raise ValueError(f"Invalid amount: {e}") from e

    entity_stub = Entity(
        id=entity_id,
        name="",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )

    base_kwargs = {
        "ref": body["ref"],
        "name": body["name"],
        "amount": amount,
        "currency": body["currency"],
        "type": tx_type,
        "date": date_dt,
        "entity": entity_stub,
        "source": DataSource.MANUAL,
        "product_type": product_type,
    }

    if product_type in (
        ProductType.FACTORING,
        ProductType.REAL_ESTATE_CF,
        ProductType.DEPOSIT,
        ProductType.ALTERNATIVE,
    ):
        return _build_factoring_like(body, base_kwargs, tx_id, product_type)

    builder = _DISPATCH.get(product_type)
    if not builder:
        raise ValueError("Unsupported product_type")

    return builder(body, base_kwargs, tx_id)


def _historic_entry_id_from_item(item: dict) -> Optional[UUID]:
    raw_historic_id = item.get("historic_entry_id")
    return UUID(raw_historic_id) if raw_historic_id else None


def _external_labeling_from_item(item: dict) -> Optional[bool]:
    value = item.get("external_labeling")
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ValueError("external_labeling must be a boolean")
    return value


def _balance_account_id_from_item(item: dict) -> Optional[UUID]:
    raw_account_id = item.get("balance_account_id")
    if raw_account_id in (None, ""):
        return None
    if not isinstance(raw_account_id, str):
        raise ValueError("balance_account_id must be a UUID string")
    return UUID(raw_account_id)


def map_update_manual_transaction(
    body: dict, tx_id: UUID
) -> UpdateManualTransactionRequest:
    return UpdateManualTransactionRequest(
        tx=map_manual_transaction(body, tx_id=tx_id),
        external_labeling=_external_labeling_from_item(body),
        adjust_position=_optional_bool(body, "adjust_position"),
    )


def _optional_bool(item, key: str) -> Optional[bool]:
    if not isinstance(item, dict) or item.get(key) is None:
        return None
    value = item[key]
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return bool(value)


def map_add_manual_transaction(body) -> AddManualTransactionRequest:
    if isinstance(body, list):
        if not body:
            raise ValueError("At least one transaction is required")
        txs = [map_manual_transaction(item) for item in body]
        historic_entry_id = next(
            (
                _historic_entry_id_from_item(item)
                for item in body
                if isinstance(item, dict) and item.get("historic_entry_id")
            ),
            None,
        )
        external_labeling = next(
            (
                _external_labeling_from_item(item)
                for item in body
                if isinstance(item, dict) and item.get("external_labeling") is not None
            ),
            None,
        )
        balance_account_id = next(
            (
                _balance_account_id_from_item(item)
                for item in body
                if isinstance(item, dict) and item.get("balance_account_id")
            ),
            None,
        )
        return AddManualTransactionRequest(
            txs=txs,
            historic_entry_id=historic_entry_id,
            external_labeling=external_labeling,
            balance_account_id=balance_account_id,
            update_position=next(
                (
                    _optional_bool(item, "update_position")
                    for item in body
                    if isinstance(item, dict)
                    and item.get("update_position") is not None
                ),
                None,
            ),
        )

    if isinstance(body, dict):
        return AddManualTransactionRequest(
            txs=[map_manual_transaction(body)],
            historic_entry_id=_historic_entry_id_from_item(body),
            external_labeling=_external_labeling_from_item(body),
            balance_account_id=_balance_account_id_from_item(body),
            update_position=_optional_bool(body, "update_position"),
        )

    raise ValueError("Body must be a JSON object or array")


def map_manual_transaction_changes(changes: ManualTransactionChanges) -> dict:
    return {
        "created": [str(tx_id) for tx_id in changes.created],
        "updated": [str(tx_id) for tx_id in changes.updated],
        "deleted": [str(tx_id) for tx_id in changes.deleted],
    }
