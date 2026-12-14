from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType
from domain.exception.exceptions import (
    InvalidDepositSettlement,
    ManualInvestmentNotFound,
)
from domain.fetch_record import DataSource
from domain.global_position import (
    ManualTransactionChanges,
    ProductType,
    UpdatePositionResult,
)
from domain.transactions import DepositTx, TransactionsResult, TxType
from infrastructure.controller.config import quart
from infrastructure.controller.routes.get_manual_deposit_transactions import (
    get_manual_deposit_transactions,
)
from infrastructure.controller.routes.settle_manual_deposit import (
    settle_manual_deposit,
)
from infrastructure.controller.routes.transactions import transactions
from infrastructure.controller.routes.update_position import update_position


def _app():
    return quart(Path("."))


def _settle_body(**overrides):
    body = {
        "entity_id": str(uuid4()),
        "entry_id": str(uuid4()),
        "payout_date": "2025-04-03",
        "interests": 24.66,
        "retentions": 4.68,
        "create_investment_tx": False,
    }
    body.update(overrides)
    return body


class TestSettleManualDepositRoute:
    @pytest.mark.asyncio
    async def test_settles_and_reports_the_created_transactions(self):
        created = [uuid4(), uuid4()]
        use_case = AsyncMock()
        use_case.execute.return_value = ManualTransactionChanges(
            created=created, updated=[], deleted=[]
        )
        body = _settle_body()

        async with _app().test_request_context("/", method="POST", json=body):
            response, status = await settle_manual_deposit(use_case)

        assert status == 200
        assert await response.get_json() == {
            "transactions": {
                "created": [str(tx_id) for tx_id in created],
                "updated": [],
                "deleted": [],
            }
        }
        request = use_case.execute.await_args.args[0]
        assert str(request.entry_id) == body["entry_id"]
        assert request.payout_date == date(2025, 4, 3)
        assert request.interests == Dezimal("24.66")
        assert request.retentions == Dezimal("4.68")
        assert request.create_investment_tx is False

    @pytest.mark.asyncio
    async def test_rejects_a_malformed_payout_date(self):
        use_case = AsyncMock()

        async with _app().test_request_context(
            "/", method="POST", json=_settle_body(payout_date="03/04/2025")
        ):
            response, status = await settle_manual_deposit(use_case)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_reports_why_a_settlement_is_rejected(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = InvalidDepositSettlement("PAYOUT_IN_FUTURE")

        async with _app().test_request_context("/", method="POST", json=_settle_body()):
            response, status = await settle_manual_deposit(use_case)

        assert status == 400
        assert (await response.get_json())["code"] == "PAYOUT_IN_FUTURE"

    @pytest.mark.asyncio
    async def test_unknown_deposit(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = ManualInvestmentNotFound(uuid4())

        async with _app().test_request_context("/", method="POST", json=_settle_body()):
            _, status = await settle_manual_deposit(use_case)

        assert status == 404


class TestManualDepositTransactionsRoute:
    @pytest.mark.asyncio
    async def test_lists_the_linked_transactions(self):
        entity = Entity(
            id=uuid4(),
            name="Bank",
            natural_id=None,
            type=EntityType.FINANCIAL_INSTITUTION,
            origin=EntityOrigin.MANUAL,
            icon_url=None,
        )
        tx = DepositTx(
            id=uuid4(),
            ref="manual-deposit-1",
            name="Term deposit",
            amount=Dezimal(5000),
            currency="EUR",
            type=TxType.INVESTMENT,
            date=datetime(2025, 1, 1, tzinfo=tzlocal()),
            entity=entity,
            source=DataSource.MANUAL,
            product_type=ProductType.DEPOSIT,
            fees=Dezimal(0),
            retentions=Dezimal(0),
            net_amount=Dezimal(5000),
        )
        use_case = AsyncMock()
        use_case.execute.return_value = [tx]
        entry_id = uuid4()

        async with _app().test_request_context(f"/?entity_id={entity.id}"):
            response, status = await get_manual_deposit_transactions(
                use_case, str(entry_id)
            )

        assert status == 200
        [listed] = (await response.get_json())["transactions"]
        assert listed["id"] == str(tx.id)
        assert listed["type"] == "INVESTMENT"
        assert listed["amount"] == 5000
        request = use_case.execute.await_args.args[0]
        assert request.entity_id == entity.id
        assert request.entry_id == entry_id

    @pytest.mark.asyncio
    async def test_requires_the_entity(self):
        use_case = AsyncMock()

        async with _app().test_request_context("/"):
            _, status = await get_manual_deposit_transactions(use_case, str(uuid4()))

        assert status == 400


class TestUpdatePositionRoute:
    @pytest.mark.asyncio
    async def test_returns_the_transaction_changes_and_takes_discards(self):
        entity_id = uuid4()
        discarded = uuid4()
        created = uuid4()
        use_case = AsyncMock()
        use_case.execute.return_value = UpdatePositionResult(
            entity_id=entity_id,
            transactions=ManualTransactionChanges(
                created=[created], updated=[], deleted=[]
            ),
        )

        async with _app().test_request_context(
            "/",
            method="POST",
            json={
                "entity_id": str(entity_id),
                "products": {"DEPOSIT": {"entries": []}},
                "create_investment_txs": True,
                "discard_transactions_of": [str(discarded)],
            },
        ):
            response, status = await update_position(use_case)

        assert status == 200
        assert await response.get_json() == {
            "entity_id": str(entity_id),
            "transactions": {
                "created": [str(created)],
                "updated": [],
                "deleted": [],
            },
        }
        request = use_case.execute.await_args.args[0]
        assert request.discard_transactions_of == [discarded]


class TestTransactionsIdFilter:
    @pytest.mark.asyncio
    async def test_filters_by_transaction_ids(self):
        ids = [uuid4(), uuid4()]
        use_case = AsyncMock()
        use_case.execute.return_value = TransactionsResult(transactions=[])

        async with _app().test_request_context(f"/?id={ids[0]}&id={ids[1]}&limit=20"):
            _, status = await transactions(use_case)

        assert status == 200
        assert use_case.execute.await_args.args[0].ids == ids

    @pytest.mark.asyncio
    async def test_rejects_malformed_ids(self):
        use_case = AsyncMock()

        async with _app().test_request_context("/?id=nope"):
            _, status = await transactions(use_case)

        assert status == 400
