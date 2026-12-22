from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.global_position import ManualTransactionChanges, ProductType
from domain.manual_holdings import (
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingRequest,
)
from domain.splits import (
    ApplyManualSplitRequest,
    ApplyManualSplitResult,
    DiscardManualSplitRequest,
    ManualSplits,
    ShareSplit,
    SplitSuggestion,
)
from infrastructure.controller.config import quart
from infrastructure.controller.routes.apply_manual_split import apply_manual_split
from infrastructure.controller.routes.discard_manual_split import (
    discard_manual_split,
)
from infrastructure.controller.routes.find_manual_splits import find_manual_splits

ENTITY_ID, ENTRY_ID = uuid4(), uuid4()
SPLIT_DAY = date(2024, 6, 10)


def _app():
    return quart(Path("."))


def _query(**overrides):
    return {"entity_id": str(ENTITY_ID), "product_type": "STOCK_ETF", **overrides}


def _body(**overrides):
    return {
        "entity_id": str(ENTITY_ID),
        "product_type": "STOCK_ETF",
        "entry_id": str(ENTRY_ID),
        "date": "2024-06-10",
        **overrides,
    }


class TestFindRoute:
    async def _get(self, use_case, query, entry_id=str(ENTRY_ID)):
        async with _app().test_request_context("/", query_string=query):
            return await find_manual_splits(use_case, entry_id)

    @pytest.mark.asyncio
    async def test_lists_what_was_found(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ManualSplits(
            [
                SplitSuggestion(
                    split=ShareSplit(SPLIT_DAY, 10, 1),
                    shares=Dezimal(10),
                    shares_after=Dezimal(100),
                    market_value=Dezimal(1210),
                    market_value_after=Dezimal(12100),
                    currency="USD",
                )
            ]
        )

        response, status = await self._get(use_case, _query())

        assert status == 200
        assert await response.get_json() == {
            "suggestions": [
                {
                    "date": "2024-06-10",
                    "new": 10,
                    "old": 1,
                    "shares": 10,
                    "shares_after": 100,
                    "market_value": 1210,
                    "market_value_after": 12100,
                    "currency": "USD",
                    "discarded": False,
                }
            ]
        }
        assert use_case.execute.await_args.args[0] == ManualHoldingRequest(
            ENTITY_ID, ProductType.STOCK_ETF, ENTRY_ID
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "query, entry_id",
        [
            (_query(product_type="FUND"), str(ENTRY_ID)),
            (_query(entity_id="nope"), str(ENTRY_ID)),
            ({"product_type": "STOCK_ETF"}, str(ENTRY_ID)),
            (_query(), "nope"),
        ],
    )
    async def test_rejects_what_does_not_split(self, query, entry_id):
        use_case = AsyncMock()

        _, status = await self._get(use_case, query, entry_id)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unknown_holding(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = ManualInvestmentNotFound(ENTRY_ID)

        _, status = await self._get(use_case, _query())

        assert status == 404


class TestApplyRoute:
    async def _post(self, use_case, body):
        async with _app().test_request_context("/", method="POST", json=body):
            return await apply_manual_split(use_case)

    @pytest.mark.asyncio
    async def test_applies_it(self):
        use_case, new_entry_id, tx_id = AsyncMock(), uuid4(), uuid4()
        use_case.execute.return_value = ApplyManualSplitResult(
            {ENTRY_ID: new_entry_id},
            ManualTransactionChanges(created=[tx_id], updated=[], deleted=[]),
        )

        response, status = await self._post(use_case, _body(new=10, old=1))

        assert status == 200
        answer = await response.get_json()
        assert answer["entry_ids"] == {str(ENTRY_ID): str(new_entry_id)}
        assert answer["transactions"]["created"] == [str(tx_id)]
        assert use_case.execute.await_args.args[0] == ApplyManualSplitRequest(
            ENTITY_ID, ProductType.STOCK_ETF, ENTRY_ID, SPLIT_DAY, 10, 1
        )

    @pytest.mark.asyncio
    async def test_one_applied_already(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ApplyManualSplitResult()

        response, status = await self._post(use_case, _body(new=10, old=1))

        assert status == 200
        answer = await response.get_json()
        assert answer["entry_ids"] == {}
        assert answer["transactions"]["created"] == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            [],
            _body(),
            _body(new=10),
            _body(new=10.5, old=1),
            _body(new="10", old=1),
            _body(new=True, old=1),
            _body(new=10, old=1, date="soon"),
            _body(new=10, old=1, product_type="CRYPTO"),
        ],
    )
    async def test_rejects_what_is_not_a_split(self, body):
        use_case = AsyncMock()

        _, status = await self._post(use_case, body)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_says_why_one_is_refused(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = InvalidManualTrade(
            InvalidManualTradeReason.NOT_HELD, SPLIT_DAY
        )

        response, status = await self._post(use_case, _body(new=10, old=1))

        assert status == 400
        assert await response.get_json() == {
            "code": "INVALID_TRADE",
            "reason": "NOT_HELD",
            "date": "2024-06-10",
            "limit": None,
        }

    @pytest.mark.asyncio
    async def test_unknown_holding(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = ManualInvestmentNotFound(ENTRY_ID)

        _, status = await self._post(use_case, _body(new=10, old=1))

        assert status == 404


class TestDiscardRoute:
    async def _put(self, use_case, body):
        async with _app().test_request_context("/", method="PUT", json=body):
            return await discard_manual_split(use_case)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "extra, discarded", [({}, True), ({"discarded": False}, False)]
    )
    async def test_discards_or_restores_one(self, extra, discarded):
        use_case = AsyncMock()

        _, status = await self._put(use_case, _body(**extra))

        assert status == 204
        assert use_case.execute.await_args.args[0] == DiscardManualSplitRequest(
            ENTITY_ID, ProductType.STOCK_ETF, ENTRY_ID, SPLIT_DAY, discarded
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body", ["2024-06-10", _body(date=None), _body(discarded="false")]
    )
    async def test_rejects_what_is_not_one(self, body):
        use_case = AsyncMock()

        _, status = await self._put(use_case, body)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unknown_holding(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = ManualInvestmentNotFound(ENTRY_ID)

        _, status = await self._put(use_case, _body())

        assert status == 404
