from application.use_cases.manual_holdings_common import ManualHoldingLedger, today
from domain.manual_holdings import (
    HoldingLot,
    HoldingSale,
    ManualHoldingLots,
    ManualHoldingRequest,
    purchase_windows,
)
from domain.money import round_money
from domain.trade_matching import quantity_dust
from domain.use_cases.get_manual_holding_lots import GetManualHoldingLots


class GetManualHoldingLotsImpl(GetManualHoldingLots):
    """The lots of a hand-kept stock, fund or coin, its transactions and where more
    of its history can be filled in."""

    def __init__(self, holding_ledger: ManualHoldingLedger):
        self._ledger = holding_ledger

    async def execute(self, request: ManualHoldingRequest) -> ManualHoldingLots:
        holding = await self._ledger.find(
            request.entity_id, request.product_type, request.entry_id
        )
        state = await self._ledger.holding_state(holding)
        book = state.book
        currency = holding.currency
        # what units nothing explains cost is only known when the holding says so
        knows_cost = holding.cost is not None

        def money(value):
            return round_money(value, currency)

        def cost_of(value, explained):
            return money(value) if explained or knows_cost else None

        return ManualHoldingLots(
            shares=book.shares,
            cost=money(book.cost) if knows_cost else None,
            explained_shares=book.explained_shares,
            unexplained_shares=sum(
                (lot.shares for lot in book.lots if not lot.explained),
                type(book.shares)(0),
            ),
            unexplained_unit_cost=(book.unexplained_unit_cost if knows_cost else None),
            unexplained_cost_estimated=book.unexplained_cost_estimated,
            excess_shares=book.excess_shares,
            cost_mismatch=knows_cost and book.cost_mismatch,
            lots=[
                HoldingLot(
                    day=lot.day,
                    shares=lot.shares,
                    cost=cost_of(lot.cost, lot.explained),
                    tx_id=lot.tx_id,
                    received=lot.received,
                )
                for lot in book.lots
            ],
            sales=[
                HoldingSale(
                    day=sale.day,
                    shares=sale.shares,
                    proceeds=money(sale.proceeds),
                    cost=cost_of(sale.cost, book.unexplained_shares == 0),
                    tx_id=sale.tx_id,
                )
                for sale in book.sales
            ],
            transaction_ids=[tx.id for tx in state.transactions],
            first_recorded=state.history.first_recorded,
            trades_after=state.history.trades_after(today()),
            purchase_windows=purchase_windows(
                state.history,
                state.trades,
                state.split_factor,
                quantity_dust(holding.product_type),
            ),
        )
