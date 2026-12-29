from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from application.ports.saved_calculation_port import SavedCalculationPort
from application.use_cases.create_saved_calculation import CreateSavedCalculationImpl
from application.use_cases.delete_saved_calculation import DeleteSavedCalculationImpl
from application.use_cases.get_saved_calculations import GetSavedCalculationsImpl
from application.use_cases.update_saved_calculation import UpdateSavedCalculationImpl
from domain.exception.exceptions import (
    InvalidSavedCalculation,
    SavedCalculationNotFound,
)
from domain.saved_calculation import (
    MAX_SAVED_CALCULATION_DATA_LENGTH,
    MAX_SAVED_CALCULATION_NAME_LENGTH,
    SavedCalculation,
    SavedCalculationType,
)


def _calculation(**overrides) -> SavedCalculation:
    values = {
        "id": None,
        "type": SavedCalculationType.RENTAL,
        "name": "Flat",
        "data": {"target": "6"},
    }
    return SavedCalculation(**{**values, **overrides})


def _port(existing=None) -> AsyncMock:
    port = AsyncMock(spec=SavedCalculationPort)
    port.get_by_id.return_value = existing
    port.save.side_effect = lambda calculation: calculation
    port.update.side_effect = lambda calculation: calculation
    return port


INVALID = [
    {"name": "   "},
    {"name": "x" * (MAX_SAVED_CALCULATION_NAME_LENGTH + 1)},
    {"data": {}},
    {"data": {"tax": float("nan")}},
    {"data": {"text": "x" * MAX_SAVED_CALCULATION_DATA_LENGTH}},
]


@pytest.mark.asyncio
async def test_get_returns_every_calculation():
    port = _port()
    port.get_all.return_value = [_calculation(id=uuid4())]

    assert await GetSavedCalculationsImpl(port).execute() is port.get_all.return_value


@pytest.mark.asyncio
async def test_create_ignores_the_given_id_and_trims_the_name():
    port = _port()

    created = await CreateSavedCalculationImpl(port).execute(
        _calculation(id=uuid4(), name="  Flat ")
    )

    assert created.id is None
    assert created.name == "Flat"
    port.save.assert_awaited_once_with(created)


@pytest.mark.asyncio
@pytest.mark.parametrize("overrides", INVALID)
async def test_invalid_calculations_are_never_written(overrides):
    port = _port(_calculation(id=uuid4()))

    with pytest.raises(InvalidSavedCalculation):
        await CreateSavedCalculationImpl(port).execute(_calculation(**overrides))
    with pytest.raises(InvalidSavedCalculation):
        await UpdateSavedCalculationImpl(port).execute(
            _calculation(id=uuid4(), **overrides)
        )

    port.save.assert_not_awaited()
    port.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_keeps_the_creation_date():
    created_at = datetime(2026, 12, 1, tzinfo=tzlocal())
    calculation_id = uuid4()
    port = _port(_calculation(id=calculation_id, created_at=created_at))

    updated = await UpdateSavedCalculationImpl(port).execute(
        _calculation(id=calculation_id, name=" Other ", data={"target": "7"})
    )

    assert updated.name == "Other"
    assert updated.data == {"target": "7"}
    assert updated.created_at == created_at
    port.update.assert_awaited_once_with(updated)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "existing", [None, _calculation(id=uuid4(), type=SavedCalculationType.SAVINGS)]
)
async def test_update_needs_one_of_the_same_calculator(existing):
    port = _port(existing)

    with pytest.raises(SavedCalculationNotFound):
        await UpdateSavedCalculationImpl(port).execute(_calculation(id=uuid4()))

    port.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete():
    calculation_id = uuid4()
    port = _port(_calculation(id=calculation_id))

    await DeleteSavedCalculationImpl(port).execute(calculation_id)

    port.delete.assert_awaited_once_with(calculation_id)


@pytest.mark.asyncio
async def test_delete_unknown():
    port = _port()

    with pytest.raises(SavedCalculationNotFound):
        await DeleteSavedCalculationImpl(port).execute(uuid4())

    port.delete.assert_not_awaited()
