from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional
from uuid import UUID

from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.global_position import ProductType
from domain.historic import (
    DeleteManualHistoricEntryRequest,
    HistoricTxDeletion,
    PartialAmortizeManualInvestmentRequest,
    SettleManualInvestmentRequest,
    UnsettleManualInvestmentRequest,
)
from domain.manual_deposit import SettleManualDepositRequest
from domain.manual_holdings import InvalidManualTrade
from pydantic import Field

from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction_changes,
)
from infrastructure.mcp.registry import ToolRegistry
from infrastructure.mcp.tools.manual_holdings import trade_error
from infrastructure.mcp.use_cases import McpUseCases

EntityId = Annotated[UUID, Field(description="Manual entity ID (see list_entities).")]
EntryId = Annotated[
    UUID,
    Field(description="Position entry ID, from get_positions with real=false."),
]
HistoricEntryId = Annotated[
    UUID, Field(description="Historic entry ID, from get_historic_positions.")
]
ManualInvestmentType = Literal["FACTORING", "REAL_ESTATE_CF", "ALTERNATIVE"]
NonNegative = Annotated[Decimal, Field(ge=0)]
CreateInvestmentTx = Annotated[
    bool,
    Field(
        description="Also register the initial investment transaction if it does not exist yet."
    ),
]


def _datetime(value: Optional[date]) -> Optional[datetime]:
    if value is None:
        return None
    return datetime(value.year, value.month, value.day, tzinfo=tzlocal())


def register(registry: ToolRegistry, ucs: McpUseCases):
    @registry.write("Settle manual investment", category="positions")
    async def settle_manual_investment(
        entity_id: EntityId,
        entry_id: EntryId,
        product_type: ManualInvestmentType,
        maturity: Annotated[
            Optional[date], Field(description="Settlement date. Defaults to today.")
        ] = None,
        interests: Annotated[
            Optional[Decimal],
            Field(
                description="Gross interests received. Defaults to the expected ones from the entry profitability.",
                ge=0,
            ),
        ] = None,
        fees: NonNegative = Decimal(0),
        retentions: NonNegative = Decimal(0),
        pending_capital: Annotated[
            Decimal,
            Field(
                description="Capital not returned. Above zero marks the investment as DEFAULTED instead of COMPLETED.",
                ge=0,
            ),
        ] = Decimal(0),
        proceeds: Annotated[
            Optional[Decimal],
            Field(
                description="ALTERNATIVE with EQUITY structure only, instead of interests and pending_capital: what it was sold for. Zero or omitted marks it as lost (DEFAULTED).",
                ge=0,
            ),
        ] = None,
        create_investment_tx: CreateInvestmentTx = False,
    ):
        """Settle a manual Factoring, Real Estate Crowdfunding or Alternative investment: removes it from the current position and moves it to the historic, registering its repayment and interest transactions, or the sale of a stake."""
        try:
            await ucs.settle_manual_investment.execute(
                SettleManualInvestmentRequest(
                    entity_id=entity_id,
                    entry_id=entry_id,
                    product_type=ProductType(product_type),
                    maturity=_datetime(maturity),
                    interests=Dezimal(interests) if interests is not None else None,
                    fees=Dezimal(fees),
                    retentions=Dezimal(retentions),
                    pending_capital=Dezimal(pending_capital),
                    proceeds=Dezimal(proceeds) if proceeds is not None else None,
                    create_investment_tx=create_investment_tx,
                )
            )
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return {"settled": str(entry_id)}

    @registry.write("Settle manual deposit", category="positions")
    async def settle_manual_deposit(
        entity_id: EntityId,
        entry_id: EntryId,
        payout_date: Annotated[
            date,
            Field(
                description="Day the principal and interest were paid out, on or after the creation date and not in the future. Payouts often arrive some days after maturity."
            ),
        ],
        interests: Annotated[
            Decimal, Field(description="Gross interest received.", ge=0)
        ],
        retentions: Annotated[
            Decimal, Field(description="Tax withheld from the interest.", ge=0)
        ] = Decimal(0),
        create_investment_tx: CreateInvestmentTx = True,
    ):
        """Settle a manual term deposit that matured or was cancelled: registers the repayment of its principal and its interest on the payout date and removes it from the current position."""
        changes = await ucs.settle_manual_deposit.execute(
            SettleManualDepositRequest(
                entity_id=entity_id,
                entry_id=entry_id,
                payout_date=payout_date,
                interests=Dezimal(interests),
                retentions=Dezimal(retentions),
                create_investment_tx=create_investment_tx,
            )
        )
        return {
            "settled": str(entry_id),
            "transactions": map_manual_transaction_changes(changes),
        }

    @registry.write("Amortize manual investment", category="positions")
    async def amortize_manual_investment(
        entity_id: EntityId,
        entry_id: EntryId,
        product_type: ManualInvestmentType,
        amount: Annotated[
            Decimal,
            Field(
                description="Capital returned, or what the sold part of a stake was sold for.",
                ge=0,
            ),
        ],
        payment_date: Annotated[
            Optional[date], Field(description="Payment date. Defaults to today.")
        ] = None,
        interests: Annotated[
            Decimal, Field(description="Gross interests received.", ge=0)
        ] = Decimal(0),
        fees: NonNegative = Decimal(0),
        retentions: NonNegative = Decimal(0),
        remaining_value: Annotated[
            Optional[Decimal],
            Field(
                description="ALTERNATIVE with EQUITY structure only: what the part that was not sold is worth. Defaults to its value minus the amount.",
                ge=0,
            ),
        ] = None,
        create_investment_tx: CreateInvestmentTx = False,
    ):
        """Register a partial repayment of a manual Factoring, Real Estate Crowdfunding or Alternative investment that stays ongoing, or the sale of a part of a stake, reducing its pending amount and adding its transactions."""
        try:
            await ucs.partial_amortize_manual_investment.execute(
                PartialAmortizeManualInvestmentRequest(
                    entity_id=entity_id,
                    entry_id=entry_id,
                    product_type=ProductType(product_type),
                    amount=Dezimal(amount),
                    date=_datetime(payment_date),
                    interests=Dezimal(interests),
                    fees=Dezimal(fees),
                    retentions=Dezimal(retentions),
                    remaining_value=(
                        Dezimal(remaining_value)
                        if remaining_value is not None
                        else None
                    ),
                    create_investment_tx=create_investment_tx,
                )
            )
        except InvalidManualTrade as error:
            raise trade_error(error) from error
        return {"amortized": str(entry_id)}

    @registry.write("Unsettle manual investment", category="positions")
    async def unsettle_manual_investment(historic_entry_id: HistoricEntryId):
        """Revert the settlement of a manual Factoring, Real Estate Crowdfunding or Alternative investment: deletes its settlement transactions and moves it back to the current position."""
        await ucs.unsettle_manual_investment.execute(
            UnsettleManualInvestmentRequest(entry_id=historic_entry_id)
        )
        return {"unsettled": str(historic_entry_id)}

    @registry.write(
        "Delete manual historic entry",
        category="positions",
        destructive=True,
        idempotent=True,
    )
    async def delete_manual_historic_entry(
        historic_entry_id: HistoricEntryId,
        tx_deletion: Annotated[
            HistoricTxDeletion,
            Field(
                description="Related transactions to delete too: NONE, SETTLEMENT (only the settlement ones) or ALL."
            ),
        ] = HistoricTxDeletion.NONE,
    ):
        """Delete a manual historic Factoring, Real Estate Crowdfunding or Alternative entry, optionally with its related transactions."""
        await ucs.delete_manual_historic_entry.execute(
            DeleteManualHistoricEntryRequest(
                entry_id=historic_entry_id, tx_deletion=tx_deletion
            )
        )
        return {"deleted": str(historic_entry_id)}
