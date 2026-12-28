from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from domain.dezimal import Dezimal
from domain.forecast import ForecastResult
from infrastructure.controller.config import quart
from infrastructure.controller.routes.forecast import forecast


async def _forecast(**body):
    use_case = AsyncMock()
    use_case.execute.return_value = ForecastResult(
        target_date=date(2027, 12, 31),
        positions={"positions": {}},
        cash_delta=[],
        real_estate=[],
        crypto_appreciation=Dezimal(0),
        commodity_appreciation=Dezimal(0),
    )
    async with quart(Path(".")).test_request_context(
        "/", method="POST", json={"target_date": "2027-12-31", **body}
    ):
        _, status = await forecast(use_case)
    return status, use_case.execute.await_args


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body, expected",
    [
        ({}, "0.19"),
        ({"interest_withholding_rate": None}, "0.19"),
        ({"interest_withholding_rate": 0}, "0"),
        ({"interest_withholding_rate": 0.26375}, "0.26375"),
    ],
)
async def test_reads_the_withholding_of_the_interests(body, expected):
    status, call = await _forecast(**body)

    assert status == 200
    assert call.args[0].interest_withholding_rate == Dezimal(expected)


@pytest.mark.asyncio
async def test_rejects_a_withholding_that_is_not_a_number():
    status, call = await _forecast(interest_withholding_rate="a lot")

    assert (status, call) == (400, None)
