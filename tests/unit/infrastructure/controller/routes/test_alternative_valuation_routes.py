from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AlternativeInvestmentNotFound,
    AlternativeValuationNotFound,
    InvalidAlternativeValuation,
)
from domain.global_position import (
    AlternativeValuation,
    SaveAlternativeValuationRequest,
)
from infrastructure.controller.config import quart
from infrastructure.controller.routes.delete_alternative_valuation import (
    delete_alternative_valuation,
)
from infrastructure.controller.routes.save_alternative_valuation import (
    save_alternative_valuation,
)

ENTITY_ID, ACCOUNT_ID, VALUATION_ID = uuid4(), uuid4(), uuid4()


def _body(**changes):
    return {
        "entity_id": str(ENTITY_ID),
        "key": "acme",
        "date": "2025-06-01",
        "value": 1880.5,
        **changes,
    }


async def _save(use_case, body):
    app = quart(Path("."))
    async with app.test_request_context("/", method="POST", json=body):
        return await save_alternative_valuation(use_case)


async def _delete(use_case, valuation_id):
    app = quart(Path("."))
    async with app.test_request_context("/", method="DELETE"):
        return await delete_alternative_valuation(use_case, valuation_id)


class TestSaveRoute:
    @pytest.mark.asyncio
    async def test_saves_and_returns_it(self):
        use_case = AsyncMock()
        use_case.execute.return_value = AlternativeValuation(
            id=VALUATION_ID,
            entity_id=ENTITY_ID,
            entity_account_id=ACCOUNT_ID,
            asset_key="acme",
            date=date(2025, 6, 1),
            value=Dezimal("1880.5"),
            pending_amount=Dezimal(1000),
            note="Series A",
        )

        response, status = await _save(
            use_case, _body(entity_account_id=str(ACCOUNT_ID), note=" Series A ")
        )

        assert status == 200
        body = await response.get_json()
        assert body["id"] == str(VALUATION_ID)
        assert body["value"] == 1880.5
        assert body["date"] == "2025-06-01"
        use_case.execute.assert_awaited_once_with(
            SaveAlternativeValuationRequest(
                entity_id=ENTITY_ID,
                entity_account_id=ACCOUNT_ID,
                key="acme",
                date=date(2025, 6, 1),
                value=Dezimal("1880.5"),
                note="Series A",
            )
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "changes",
        [
            {"entity_id": "nope"},
            {"date": "01/06/2025"},
            {"date": None},
            {"value": None},
            {"value": "a lot"},
        ],
    )
    async def test_rejects_what_it_cannot_read(self, changes):
        use_case = AsyncMock()

        response, status = await _save(use_case, _body(**changes))

        assert status == 400
        assert (await response.get_json())["code"] == "INVALID_REQUEST"
        use_case.execute.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "error, status, code",
        [
            (InvalidAlternativeValuation("future"), 400, "INVALID_REQUEST"),
            (AlternativeInvestmentNotFound("acme"), 404, "NOT_FOUND"),
        ],
    )
    async def test_maps_the_errors(self, error, status, code):
        use_case = AsyncMock()
        use_case.execute.side_effect = error

        response, returned = await _save(use_case, _body())

        assert returned == status
        assert (await response.get_json())["code"] == code


class TestDeleteRoute:
    @pytest.mark.asyncio
    async def test_deletes_it(self):
        use_case = AsyncMock()

        assert await _delete(use_case, str(VALUATION_ID)) == ("", 204)
        use_case.execute.assert_awaited_once_with(VALUATION_ID)

    @pytest.mark.asyncio
    async def test_errors(self):
        use_case = AsyncMock()
        use_case.execute.side_effect = AlternativeValuationNotFound(VALUATION_ID)

        assert (await _delete(use_case, "nope"))[1] == 400
        assert (await _delete(use_case, str(VALUATION_ID)))[1] == 404
