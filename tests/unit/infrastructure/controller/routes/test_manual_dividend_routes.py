from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.dividends import (
    DiscardManualDividendRequest,
    DividendSearchStatus,
    DividendSuggestion,
    ManualDividends,
    NewManualDividend,
    RecordManualDividendsResult,
    SharesCertainty,
)
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.global_position import ManualTransactionChanges, ProductType
from domain.manual_holdings import (
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingRequest,
)
from infrastructure.controller.config import quart
from infrastructure.controller.routes.discard_manual_dividend import (
    discard_manual_dividend,
)
from infrastructure.controller.routes.find_manual_dividends import (
    find_manual_dividends,
)
from infrastructure.controller.routes.record_manual_dividends import (
    record_manual_dividends,
)

ENTITY_ID, ENTRY_ID = uuid4(), uuid4()


def _app():
    return quart(Path("."))


def _query(**overrides):
    return {"entity_id": str(ENTITY_ID), "product_type": "STOCK_ETF", **overrides}


def _body(**overrides):
    return {
        "entity_id": str(ENTITY_ID),
        "product_type": "STOCK_ETF",
        "entry_id": str(ENTRY_ID),
        **overrides,
    }


def _dividend(**overrides):
    return {
        "ex_date": "2025-04-10",
        "date": "2025-04-24",
        "shares": 100,
        "amount": 25,
        "currency": "eur",
        "retentions": 4.75,
        "price": 0.25,
        **overrides,
    }


class TestFindRoute:
    async def _get(self, use_case, query, entry_id=str(ENTRY_ID)):
        async with _app().test_request_context("/", query_string=query):
            return await find_manual_dividends(use_case, entry_id)

    @pytest.mark.asyncio
    async def test_lists_what_was_found(self):
        use_case = AsyncMock()
        use_case.execute.return_value = ManualDividends(
            status=DividendSearchStatus.DONE,
            suggestions=[
                DividendSuggestion(
                    ex_date=date(2025, 4, 10),
                    date=date(2025, 4, 24),
                    pay_date_known=True,
                    shares=Dezimal(100),
                    certainty=SharesCertainty.KNOWN,
                    per_share=Dezimal("0.5"),
                    per_share_currency="USD",
                    amount=Dezimal(25),
                    price=Dezimal("0.25"),
                    currency="EUR",
                )
            ],
            already_recorded=3,
            unknown_shares=2,
            first_recorded=date(2025, 3, 1),
            searched_since=date(2020, 3, 1),
            retention_rate=Dezimal(19),
            source="yfinance",
            symbol="SYM",
        )

        response, status = await self._get(use_case, _query())

        assert status == 200
        assert await response.get_json() == {
            "status": "DONE",
            "suggestions": [
                {
                    "ex_date": "2025-04-10",
                    "date": "2025-04-24",
                    "pay_date_known": True,
                    "shares": 100,
                    "certainty": "KNOWN",
                    "per_share": 0.5,
                    "per_share_currency": "USD",
                    "amount": 25,
                    "price": 0.25,
                    "currency": "EUR",
                    "discarded": False,
                }
            ],
            "already_recorded": 3,
            "unknown_shares": 2,
            "first_recorded": "2025-03-01",
            "searched_since": "2020-03-01",
            "retention_rate": 19,
            "source": "yfinance",
            "symbol": "SYM",
        }
        assert use_case.execute.await_args.args[0] == ManualHoldingRequest(
            ENTITY_ID, ProductType.STOCK_ETF, ENTRY_ID
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "query, entry_id",
        [
            (_query(product_type="CRYPTO"), str(ENTRY_ID)),
            (_query(entity_id="nope"), str(ENTRY_ID)),
            ({"product_type": "FUND"}, str(ENTRY_ID)),
            (_query(), "nope"),
        ],
    )
    async def test_rejects_what_is_not_a_holding(self, query, entry_id):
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


class TestRecordRoute:
    async def _post(self, use_case, body):
        async with _app().test_request_context("/", method="POST", json=body):
            return await record_manual_dividends(use_case)

    @pytest.mark.asyncio
    async def test_records_them(self):
        use_case, tx_id = AsyncMock(), uuid4()
        use_case.execute.return_value = RecordManualDividendsResult(
            ManualTransactionChanges(created=[tx_id], updated=[], deleted=[])
        )

        response, status = await self._post(
            use_case,
            _body(
                dividends=[
                    _dividend(),
                    _dividend(ex_date="2025-10-09", retentions=None, price=""),
                ]
            ),
        )

        assert status == 200
        assert (await response.get_json())["transactions"]["created"] == [str(tx_id)]
        request = use_case.execute.await_args.args[0]
        assert (request.entity_id, request.entry_id) == (ENTITY_ID, ENTRY_ID)
        assert request.dividends == [
            NewManualDividend(
                ex_date=date(2025, 4, 10),
                date=date(2025, 4, 24),
                shares=Dezimal(100),
                amount=Dezimal(25),
                currency="EUR",
                retentions=Dezimal("4.75"),
                price=Dezimal("0.25"),
            ),
            NewManualDividend(
                ex_date=date(2025, 10, 9),
                date=date(2025, 4, 24),
                shares=Dezimal(100),
                amount=Dezimal(25),
                currency="EUR",
            ),
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            [],
            _body(),
            _body(product_type="CRYPTO", dividends=[_dividend()]),
            _body(dividends=[_dividend(amount=None)]),
            _body(dividends=[_dividend(shares="NaN")]),
            _body(dividends=[_dividend(date="soon")]),
            _body(dividends=[_dividend(currency=None)]),
            _body(dividends=["2025-04-10"]),
        ],
    )
    async def test_rejects_what_is_not_a_dividend(self, body):
        use_case = AsyncMock()

        _, status = await self._post(use_case, body)

        assert status == 400
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_says_why_one_is_refused(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = InvalidManualTrade(
            InvalidManualTradeReason.IN_FUTURE, date(2025, 4, 1)
        )

        response, status = await self._post(use_case, _body(dividends=[_dividend()]))

        assert status == 400
        assert await response.get_json() == {
            "code": "INVALID_TRADE",
            "reason": "IN_FUTURE",
            "date": "2025-04-01",
            "limit": None,
        }


class TestDiscardRoute:
    async def _put(self, use_case, body):
        async with _app().test_request_context("/", method="PUT", json=body):
            return await discard_manual_dividend(use_case)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "extra, discarded", [({}, True), ({"discarded": False}, False)]
    )
    async def test_discards_or_restores_one(self, extra, discarded):
        use_case = AsyncMock()

        _, status = await self._put(use_case, _body(ex_date="2025-04-10", **extra))

        assert status == 204
        assert use_case.execute.await_args.args[0] == DiscardManualDividendRequest(
            entity_id=ENTITY_ID,
            product_type=ProductType.STOCK_ETF,
            entry_id=ENTRY_ID,
            ex_date=date(2025, 4, 10),
            discarded=discarded,
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        ["2025-04-10", _body(), _body(ex_date="2025-04-10", discarded="false")],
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

        _, status = await self._put(use_case, _body(ex_date="2025-04-10"))

        assert status == 404
