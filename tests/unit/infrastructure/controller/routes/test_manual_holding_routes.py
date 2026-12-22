from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.global_position import ManualTransactionChanges, ProductType
from domain.manual_holdings import (
    CompleteManualHistoryResult,
    HoldingLot,
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingLots,
    ManualHoldingTransactionsSummary,
    ManualTradeResult,
    PurchaseWindow,
)
from domain.transactions import TxType
from infrastructure.controller.config import quart
from infrastructure.controller.routes.delete_manual_transaction import (
    delete_manual_transaction,
)
from infrastructure.controller.routes.manual_holdings import (
    complete_manual_history,
    get_manual_holding_lots,
    get_manual_holding_transactions,
    trade_manual_position,
)
from infrastructure.controller.routes.update_position import update_position


def _app():
    return quart(Path("."))


def _trade_body(**overrides):
    body = {
        "entity_id": str(uuid4()),
        "product_type": "STOCK_ETF",
        "entry_id": str(uuid4()),
        "kind": "SELL",
        "date": "2025-03-20",
        "shares": 60,
        "price": "55",
        "fees": 5,
        "preview": True,
    }
    body.update(overrides)
    return body


class TestTradeRoute:
    @pytest.mark.asyncio
    async def test_previews_a_sale(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ManualTradeResult(
            kind=TxType.SELL,
            shares=Dezimal(60),
            initial_investment=Dezimal(2700),
            average_buy_price=Dezimal(45),
            market_value=Dezimal(3300),
            closes_position=False,
            realized_gain=Dezimal(-5),
            cost_sold=Dezimal(3300),
            proceeds=Dezimal(3295),
        )
        body = _trade_body()

        async with _app().test_request_context("/", method="POST", json=body):
            response, status = await trade_manual_position(use_case)

        assert status == 200
        payload = await response.get_json()
        assert payload["realized_gain"] == -5
        assert payload["initial_investment"] == 2700
        assert payload["entry_id"] is None
        assert payload["transactions"] == {"created": [], "updated": [], "deleted": []}
        request = use_case.execute.await_args.args[0]
        assert request.kind == TxType.SELL
        assert request.shares == Dezimal(60)
        assert request.price == Dezimal(55)
        assert request.date == date(2025, 3, 20)
        assert request.preview is True

    @pytest.mark.asyncio
    async def test_keeps_an_amount_typed_and_works_out_the_shares(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ManualTradeResult(
            kind=TxType.BUY,
            shares=Dezimal("20.528215"),
            initial_investment=Dezimal("1321.41"),
            average_buy_price=Dezimal("64.37"),
            market_value=Dezimal("1321.41"),
            closes_position=False,
        )
        body = _trade_body(
            product_type="FUND",
            kind="BUY",
            shares=None,
            price="64.2821",
            amount="500",
            fees=0,
        )

        async with _app().test_request_context("/", method="POST", json=body):
            _, status = await trade_manual_position(use_case)

        assert status == 200
        request = use_case.execute.await_args.args[0]
        assert request.amount == Dezimal(500)
        assert str(request.shares) == "7.778215"

    @pytest.mark.asyncio
    async def test_explains_why_a_trade_is_refused(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = InvalidManualTrade(
            InvalidManualTradeReason.BEFORE_FIRST_RECORD, date(2025, 3, 1)
        )

        async with _app().test_request_context("/", method="POST", json=_trade_body()):
            response, status = await trade_manual_position(use_case)

        assert status == 400
        assert await response.get_json() == {
            "code": "INVALID_TRADE",
            "reason": "BEFORE_FIRST_RECORD",
            "date": "2025-03-01",
            "limit": None,
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "overrides",
        [{"kind": "DIVIDEND"}, {"product_type": "DEPOSIT"}, {"shares": None}],
    )
    async def test_rejects_what_is_not_a_trade(self, overrides):
        use_case = AsyncMock()

        async with _app().test_request_context(
            "/", method="POST", json=_trade_body(**overrides)
        ):
            _, status = await trade_manual_position(use_case)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unknown_holding(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = ManualInvestmentNotFound(uuid4())

        async with _app().test_request_context("/", method="POST", json=_trade_body()):
            _, status = await trade_manual_position(use_case)

        assert status == 404


class TestLotsRoute:
    @pytest.mark.asyncio
    async def test_lists_lots_and_where_history_fits(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ManualHoldingLots(
            shares=Dezimal(120),
            cost=Dezimal(6000),
            explained_shares=Dezimal(80),
            unexplained_shares=Dezimal(40),
            unexplained_unit_cost=Dezimal(60),
            unexplained_cost_estimated=False,
            excess_shares=Dezimal(0),
            cost_mismatch=False,
            lots=[
                HoldingLot(day=None, shares=Dezimal(40), cost=Dezimal(2400)),
                HoldingLot(
                    day=date(2025, 2, 10), shares=Dezimal(80), cost=Dezimal(3600)
                ),
            ],
            sales=[],
            transaction_ids=[],
            first_recorded=date(2025, 3, 1),
            trades_after=date(2025, 3, 1),
            purchase_windows=[PurchaseWindow(None, date(2025, 3, 1), Dezimal(40))],
        )
        entity_id, entry_id = uuid4(), uuid4()

        async with _app().test_request_context(
            f"/?entity_id={entity_id}&product_type=FUND", method="GET"
        ):
            response, status = await get_manual_holding_lots(use_case, str(entry_id))

        assert status == 200
        payload = await response.get_json()
        assert payload["lots"][0] == {
            "date": None,
            "shares": 40,
            "cost": 2400,
            "tx_id": None,
            "received": False,
        }
        assert payload["purchase_windows"] == [
            {"after": None, "until": "2025-03-01", "shares": 40}
        ]
        request = use_case.execute.await_args.args[0]
        assert request.product_type == ProductType.FUND
        assert request.entry_id == entry_id


class TestHistoryRoute:
    @pytest.mark.asyncio
    async def test_records_the_purchases(self):
        created = [uuid4()]
        previous_id, new_id = uuid4(), uuid4()
        use_case = AsyncMock()
        use_case.execute.return_value = CompleteManualHistoryResult(
            explains_everything=True,
            cost=Dezimal(3600),
            current_cost=Dezimal(4000),
            transactions=ManualTransactionChanges(
                created=created, updated=[], deleted=[]
            ),
            entry_ids={previous_id: new_id},
        )
        body = {
            "entity_id": str(uuid4()),
            "product_type": "STOCK_ETF",
            "entry_id": str(uuid4()),
            "purchases": [{"date": "2025-01-10", "shares": 80, "price": 45}],
            "update_cost": True,
        }

        async with _app().test_request_context("/", method="POST", json=body):
            response, status = await complete_manual_history(use_case)

        assert status == 200
        payload = await response.get_json()
        assert payload["transactions"]["created"] == [str(created[0])]
        assert payload["cost"] == 3600
        assert payload["current_cost"] == 4000
        assert payload["can_update_cost"] is True
        assert payload["entry_id"] is None
        assert payload["entry_ids"] == {str(previous_id): str(new_id)}
        request = use_case.execute.await_args.args[0]
        assert request.purchases[0].shares == Dezimal(80)
        assert request.update_cost is True
        assert request.preview is False


class TestHoldingTransactionsRoute:
    @pytest.mark.asyncio
    async def test_lists_each_holding_with_its_transactions(self):
        entity_id, entry_id, tx_id = uuid4(), uuid4(), uuid4()
        use_case = AsyncMock()
        use_case.execute.return_value = [
            ManualHoldingTransactionsSummary(
                entity_id=entity_id,
                entry_id=entry_id,
                product_type=ProductType.STOCK_ETF,
                transaction_ids=[tx_id],
                can_complete_history=True,
            )
        ]

        async with _app().test_request_context(
            "/?product_type=STOCK_ETF", method="GET"
        ):
            response, status = await get_manual_holding_transactions(use_case)

        assert status == 200
        assert await response.get_json() == {
            "holdings": [
                {
                    "entity_id": str(entity_id),
                    "entry_id": str(entry_id),
                    "product_type": "STOCK_ETF",
                    "transaction_ids": [str(tx_id)],
                    "can_complete_history": True,
                }
            ]
        }


class TestSavesAndDeletes:
    @pytest.mark.asyncio
    async def test_a_save_refused_for_its_trades_says_why(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = InvalidManualTrade(
            InvalidManualTradeReason.PURCHASES_EXCEED_SHARES, limit=Dezimal(50)
        )
        body = {"entity_id": str(uuid4()), "products": {"STOCK_ETF": []}}

        async with _app().test_request_context("/", method="POST", json=body):
            response, status = await update_position(use_case)

        assert status == 400
        payload = await response.get_json()
        assert payload["reason"] == "PURCHASES_EXCEED_SHARES"
        assert payload["limit"] == "50"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "query, expected", [("", None), ("?adjust_position=true", True)]
    )
    async def test_deleting_a_transaction_can_adjust_its_holding(self, query, expected):
        use_case = AsyncMock()
        tx_id = uuid4()

        async with _app().test_request_context(f"/{query}", method="DELETE"):
            _, status = await delete_manual_transaction(use_case, str(tx_id))

        assert status == 204
        use_case.execute.assert_awaited_once_with(tx_id, expected)


class TestTransactionsHoldingFilter:
    @pytest.mark.asyncio
    async def test_filters_by_entity_and_asset(self):
        from domain.transactions import HoldingTransactionsFilter, TransactionsResult
        from infrastructure.controller.routes.transactions import transactions

        entity_id = uuid4()
        use_case = AsyncMock()
        use_case.execute.return_value = TransactionsResult(transactions=[])

        async with _app().test_request_context(
            f"/?entity={entity_id}&holding=STOCK_ETF:IE00B4L5Y983:X"
        ):
            _, status = await transactions(use_case)

        assert status == 200
        query = use_case.execute.await_args.args[0]
        assert query.entities == [entity_id]
        assert query.holding == HoldingTransactionsFilter(
            ProductType.STOCK_ETF, "IE00B4L5Y983:X"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holding", ["DEPOSIT:abc", "STOCK_ETF:", "nope"])
    async def test_rejects_what_is_not_a_holding(self, holding):
        from infrastructure.controller.routes.transactions import transactions

        use_case = AsyncMock()

        async with _app().test_request_context(f"/?holding={holding}"):
            _, status = await transactions(use_case)

        assert status == 400
        use_case.execute.assert_not_awaited()
