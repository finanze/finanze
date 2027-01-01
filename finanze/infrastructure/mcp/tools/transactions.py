from datetime import datetime, time
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID, uuid4

from domain.global_position import EquityType, FundType
from domain.labeling import UpdateTransactionLabelsRequest
from domain.transactions import (
    TransactionQueryRequest,
    TransactionSortBy,
    TransactionSortOrder,
    TxType,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_add_manual_transaction,
    map_update_manual_transaction,
)
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from domain.manual_holdings import InvalidManualTrade
from infrastructure.mcp.registry import ToolRegistry
from infrastructure.mcp.tools.manual_holdings import trade_error
from infrastructure.mcp.serialization import to_jsonable
from infrastructure.mcp.tools.common import (
    EntityIds,
    FromDate,
    Page,
    ProductTypes,
    ToDate,
)
from infrastructure.mcp.use_cases import McpUseCases

ManualProductType = Literal[
    "ACCOUNT",
    "STOCK_ETF",
    "FUND",
    "FUND_PORTFOLIO",
    "CRYPTO",
    "DEPOSIT",
    "FACTORING",
    "REAL_ESTATE_CF",
    "ALTERNATIVE",
]


class ManualTransactionInput(BaseModel):
    entity_id: UUID = Field(description="Entity ID (see list_entities).")
    product_type: ManualProductType
    type: TxType = Field(
        description="ACCOUNT: INFLOW, OUTFLOW, INTEREST, FEE, TRANSFER_IN, TRANSFER_OUT. Investments: BUY, SELL, DIVIDEND, INTEREST, FEE, INVESTMENT, REPAYMENT, SPLIT, TRANSFER_IN, TRANSFER_OUT. CRYPTO also REWARD, for units received without paying for them (staking, airdrop): its amount is always 0."
    )
    date: str = Field(description="ISO 8601 date or datetime.")
    name: str = Field(min_length=1)
    amount: Decimal = Field(description="Gross amount, positive.")
    currency: str = Field(min_length=3, max_length=3)
    ref: Optional[str] = Field(
        default=None,
        description="Transaction reference. Generated when creating if omitted, required when updating.",
    )
    fees: Optional[Decimal] = Field(
        default=None,
        description="Required for STOCK_ETF, FUND, FUND_PORTFOLIO, DEPOSIT, FACTORING, REAL_ESTATE_CF and ALTERNATIVE.",
    )
    retentions: Optional[Decimal] = Field(
        default=None,
        description="Tax withholdings. Required for DEPOSIT, FACTORING, REAL_ESTATE_CF and ALTERNATIVE.",
    )
    interest_rate: Optional[Decimal] = Field(default=None, description="ACCOUNT only.")
    avg_balance: Optional[Decimal] = Field(default=None, description="ACCOUNT only.")
    counterparty: Optional[str] = Field(default=None, description="ACCOUNT only.")
    iban: Optional[str] = Field(
        default=None, description="ACCOUNT and FUND_PORTFOLIO only."
    )
    label_ids: Optional[list[UUID]] = Field(
        default=None, description="ACCOUNT only. Label IDs (see list_labels)."
    )
    isin: Optional[str] = Field(
        default=None, description="STOCK_ETF (isin or ticker) and FUND (required)."
    )
    ticker: Optional[str] = Field(default=None, description="STOCK_ETF only.")
    market: Optional[str] = Field(default=None, description="STOCK_ETF and FUND.")
    shares: Optional[Decimal] = Field(
        default=None, description="Required for STOCK_ETF and FUND."
    )
    price: Optional[Decimal] = Field(
        default=None,
        description="Unit price. Required for STOCK_ETF, FUND and CRYPTO.",
    )
    order_date: Optional[str] = Field(
        default=None, description="ISO 8601. STOCK_ETF, FUND and CRYPTO."
    )
    equity_type: Optional[EquityType] = Field(
        default=None, description="STOCK_ETF only."
    )
    fund_type: Optional[FundType] = Field(default=None, description="FUND only.")
    split_ratio: Optional[Decimal] = Field(
        default=None, description="Required for SPLIT (new shares per old share)."
    )
    portfolio_name: Optional[str] = Field(
        default=None, description="FUND_PORTFOLIO only."
    )
    symbol: Optional[str] = Field(default=None, description="Required for CRYPTO.")
    currency_amount: Optional[Decimal] = Field(
        default=None, description="CRYPTO only. Amount of crypto units. Required."
    )
    contract_address: Optional[str] = Field(
        default=None, description="CRYPTO token contract address."
    )


def _to_body(tx: ManualTransactionInput) -> dict:
    body = tx.model_dump(mode="json", exclude_none=True)
    label_ids = body.pop("label_ids", None)
    if label_ids is not None:
        body["labels"] = label_ids
    return body


def _compact_tx(tx) -> dict:
    data = to_jsonable(tx)
    entity = data.pop("entity", None)
    if entity:
        data["entity_id"] = entity.get("id")
        data["entity_name"] = entity.get("name")
    return data


def register(registry: ToolRegistry, ucs: McpUseCases):
    @registry.read("Search transactions", category="transactions")
    async def search_transactions(
        entities: EntityIds = None,
        product_types: ProductTypes = None,
        types: Annotated[
            Optional[list[TxType]], Field(description="Filter by transaction types.")
        ] = None,
        from_date: FromDate = None,
        to_date: ToDate = None,
        labels: Annotated[
            Optional[list[UUID]],
            Field(description="Only transactions with any of these label IDs."),
        ] = None,
        excluded_labels: Annotated[
            Optional[list[UUID]],
            Field(description="Exclude transactions with any of these label IDs."),
        ] = None,
        unlabeled: Annotated[
            bool, Field(description="Only transactions without labels.")
        ] = False,
        search: Annotated[
            Optional[str],
            Field(
                description="Free text search over name, counterparty and references.",
                max_length=100,
            ),
        ] = None,
        page: Page = 1,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
        sort_by: Annotated[
            TransactionSortBy,
            Field(
                description="Sort by date or stored gross amount, without currency conversion."
            ),
        ] = TransactionSortBy.DATE,
        sort_order: Annotated[
            TransactionSortOrder, Field(description="Sort direction; defaults to desc.")
        ] = TransactionSortOrder.DESC,
    ):
        """Search transactions and account movements across all entities, sorted by date descending by default. Supports date or amount sorting in either direction. Account movements include counterparty, IBAN and labels; investment transactions include shares, price, fees and taxes."""
        result = await ucs.get_transactions.execute(
            TransactionQueryRequest(
                page=page,
                limit=limit,
                entities=entities,
                product_types=product_types,
                from_date=datetime.combine(from_date, time.min) if from_date else None,
                to_date=datetime.combine(to_date, time.max) if to_date else None,
                types=types,
                labels=labels,
                excluded_labels=excluded_labels,
                unlabeled=unlabeled,
                search=(search or "").strip() or None,
                sort_by=sort_by,
                sort_order=sort_order,
            )
        )
        return {
            "page": page,
            "limit": limit,
            "transactions": [_compact_tx(tx) for tx in result.transactions],
        }

    @registry.write("Add transactions", category="transactions")
    async def add_transactions(
        transactions: Annotated[
            list[ManualTransactionInput], Field(min_length=1, max_length=100)
        ],
        update_position: Annotated[
            bool,
            Field(
                description="When adding a single BUY, SELL or REWARD of a stock, fund or coin the entity tracks manually, also change that holding (shares, invested amount, market value). Ignored otherwise."
            ),
        ] = True,
    ):
        """Add one or more manual account or investment transactions. Required fields depend on product_type; see each field description."""
        bodies = [_to_body(tx) for tx in transactions]
        for body in bodies:
            body.setdefault("ref", str(uuid4()))
        request = map_add_manual_transaction(bodies)
        request.update_position = update_position
        try:
            await ucs.add_manual_transaction.execute(request)
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return {"created": len(bodies)}

    @registry.write(
        "Update manual transaction", category="transactions", idempotent=True
    )
    async def update_manual_transaction(
        tx_id: Annotated[UUID, Field(description="Transaction ID.")],
        transaction: Annotated[
            ManualTransactionInput,
            Field(description="Complete transaction data, replaces the existing one."),
        ],
        adjust_position: Annotated[
            bool,
            Field(
                description="For a BUY, SELL or REWARD of a manually tracked stock, fund or coin whose share count changes, also change the holding's shares. Price, fee and date changes always update its invested amount."
            ),
        ] = True,
    ):
        """Replace a manual transaction. Only source MANUAL transactions can be updated with this tool; transactions fetched from connected entities (REAL) or imported from Google Sheets (SHEETS) cannot be updated here."""
        if not transaction.ref:
            raise ToolError("ref is required, use the one from search_transactions.")
        request = map_update_manual_transaction(_to_body(transaction), tx_id)
        request.adjust_position = adjust_position
        try:
            await ucs.update_manual_transaction.execute(request)
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return {"updated": str(tx_id)}

    @registry.write(
        "Delete manual transaction",
        category="transactions",
        destructive=True,
        idempotent=True,
    )
    async def delete_manual_transaction(
        tx_id: Annotated[UUID, Field(description="Transaction ID.")],
        adjust_position: Annotated[
            bool,
            Field(
                description="For a BUY, SELL or REWARD of a manually tracked stock, fund or coin, also take its shares off (or back onto) the holding."
            ),
        ] = True,
    ):
        """Delete a manual transaction. Only source MANUAL transactions can be deleted with this tool; transactions fetched from connected entities (REAL) or imported from Google Sheets (SHEETS) cannot be deleted here."""
        try:
            await ucs.delete_manual_transaction.execute(tx_id, adjust_position)
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return {"deleted": str(tx_id)}

    @registry.write(
        "Set transaction labels", category="activity_labels", idempotent=True
    )
    async def set_transaction_labels(
        tx_id: Annotated[UUID, Field(description="Account transaction ID.")],
        label_ids: Annotated[
            list[UUID],
            Field(description="Label IDs to set (see list_labels). Empty clears them."),
        ],
    ):
        """Set the labels of an account transaction, replacing the current ones. The labels get locked so automatic rules won't override them."""
        await ucs.update_transaction_labels.execute(
            UpdateTransactionLabelsRequest(tx_id=tx_id, label_ids=label_ids)
        )
        return {"updated": str(tx_id), "label_ids": label_ids}
