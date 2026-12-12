from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.manual_holdings import (
    HoldingLot,
    HoldingSale,
    ManualHoldingLots,
    ManualHoldingRequest,
    purchase_windows,
)
from domain.money import round_money
from domain.use_cases.get_manual_holding_lots import GetManualHoldingLots


class GetManualHoldingLotsImpl(GetManualHoldingLots):
    """The lots of a hand-kept stock or fund, its transactions and where more
    of its history can be filled in."""

    def __init__(self, holding_ledger: ManualHoldingLedger):
        self._ledger = holding_ledger

    async def execute(self, request: ManualHoldingRequest) -> ManualHoldingLots:
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        state = await self._ledger.holding_state(holding)
        book = state.book
        currency = holding.entry.currency

        def money(value):
            return round_money(value, currency)

        return ManualHoldingLots(
            shares=book.shares,
            cost=money(book.cost),
            explained_shares=book.explained_shares,
            unexplained_shares=sum(
                (lot.shares for lot in book.lots if not lot.explained),
                type(book.shares)(0),
            ),
            unexplained_unit_cost=book.unexplained_unit_cost,
            unexplained_cost_estimated=book.unexplained_cost_estimated,
            excess_shares=book.excess_shares,
            cost_mismatch=book.cost_mismatch,
            lots=[
                HoldingLot(
                    day=lot.day,
                    shares=lot.shares,
                    cost=money(lot.cost),
                    tx_id=lot.tx_id,
                )
                for lot in book.lots
            ],
            sales=[
                HoldingSale(
                    day=sale.day,
                    shares=sale.shares,
                    proceeds=money(sale.proceeds),
                    cost=money(sale.cost),
                    tx_id=sale.tx_id,
                )
                for sale in book.sales
            ],
            transaction_ids=[tx.id for tx in state.transactions],
            first_recorded=state.history.first_recorded,
            trades_after=state.history.trades_after(today()),
            purchase_windows=purchase_windows(
                state.history, state.trades, state.split_factor
            ),
        )
