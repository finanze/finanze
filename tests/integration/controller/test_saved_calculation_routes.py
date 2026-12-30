import json
import sqlite3
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio

from application.use_cases.create_saved_calculation import CreateSavedCalculationImpl
from application.use_cases.delete_saved_calculation import DeleteSavedCalculationImpl
from application.use_cases.get_saved_calculations import GetSavedCalculationsImpl
from application.use_cases.update_saved_calculation import UpdateSavedCalculationImpl
from domain.data_init import DatasourceInitContext
from infrastructure.controller.config import quart
from infrastructure.controller.routes.create_saved_calculation import (
    create_saved_calculation,
)
from infrastructure.controller.routes.delete_saved_calculation import (
    delete_saved_calculation,
)
from infrastructure.controller.routes.get_saved_calculations import (
    get_saved_calculations,
)
from infrastructure.controller.routes.update_saved_calculation import (
    update_saved_calculation,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.saved_calculations.saved_calculation_repository import (
    SavedCalculationRepository,
)

URL = "/api/v1/calculations/saved"
RENTAL = {
    "scenarios": [
        {
            "name": "Año nuevo",
            "inputs": {
                "price": "150000,5",
                "pledged": None,
                "tax": {"reduction_rate": 0.6, "building_amortization_rate": 0.03},
            },
        }
    ],
    "target": "",
}


@pytest_asyncio.fixture
async def http(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    repository = SavedCalculationRepository(client)
    get_uc = GetSavedCalculationsImpl(repository)
    create_uc = CreateSavedCalculationImpl(repository)
    update_uc = UpdateSavedCalculationImpl(repository)
    delete_uc = DeleteSavedCalculationImpl(repository)

    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = quart(static_dir)

    @app.route(URL, methods=["GET"])
    async def get_route():
        return await get_saved_calculations(get_uc)

    @app.route(URL, methods=["POST"])
    async def create_route():
        return await create_saved_calculation(create_uc)

    @app.route(f"{URL}/<calculation_id>", methods=["PUT"])
    async def update_route(calculation_id: str):
        return await update_saved_calculation(update_uc, calculation_id)

    @app.route(f"{URL}/<calculation_id>", methods=["DELETE"])
    async def delete_route(calculation_id: str):
        return await delete_saved_calculation(delete_uc, calculation_id)

    yield app.test_client()
    connection.close()


async def _all(http):
    response = await http.get(URL)
    assert response.status_code == 200
    return await response.get_json()


async def _create(http, **body):
    return await http.post(
        URL, json={"type": "RENTAL", "name": "Flat", "data": RENTAL, **body}
    )


@pytest.mark.asyncio
async def test_lifecycle(http):
    assert await _all(http) == []

    response = await _create(http, name=" Flat ")
    assert response.status_code == 201
    created = await response.get_json()
    assert created["name"] == "Flat"
    assert created["type"] == "RENTAL"
    # exactly what was sent, with its empty and missing values
    assert created["data"] == RENTAL
    assert created["created_at"] == created["updated_at"]
    assert await _all(http) == [created]

    response = await http.put(
        f"{URL}/{created['id']}",
        json={"type": "RENTAL", "name": "Other", "data": {"target": "7"}},
    )
    assert response.status_code == 200
    updated = await response.get_json()
    assert updated["name"] == "Other"
    assert updated["data"] == {"target": "7"}
    assert updated["created_at"] == created["created_at"]
    assert updated["updated_at"] > created["updated_at"]
    assert await _all(http) == [updated]

    savings = await (
        await _create(http, type="SAVINGS", data={"years": "10"})
    ).get_json()
    loan = await (
        await _create(http, type="LOAN", data={"principal": "150000"})
    ).get_json()
    assert [c["id"] for c in await _all(http)] == [
        created["id"],
        savings["id"],
        loan["id"],
    ]

    response = await http.delete(f"{URL}/{created['id']}")
    assert response.status_code == 204
    assert await _all(http) == [savings, loan]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"type": "OTHER"},
        {"type": None},
        {"name": None},
        {"name": 3},
        {"name": " "},
        {"data": None},
        {"data": [1]},
        {"data": {}},
    ],
)
async def test_rejects_invalid_calculations(http, body):
    created = await (await _create(http)).get_json()

    response = await _create(http, **body)
    assert response.status_code == 400
    response = await http.put(
        f"{URL}/{created['id']}",
        json={"type": "RENTAL", "name": "Flat", "data": RENTAL, **body},
    )
    assert response.status_code == 400
    assert await _all(http) == [created]


@pytest.mark.asyncio
async def test_rejects_numbers_that_no_browser_could_read_back(http):
    response = await http.post(
        URL,
        data=json.dumps(
            {"type": "RENTAL", "name": "Flat", "data": {"tax": float("nan")}}
        ),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert (await response.get_json())["code"] == "INVALID_SAVED_CALCULATION"
    assert await _all(http) == []


@pytest.mark.asyncio
async def test_unknown_calculations(http):
    created = await (await _create(http)).get_json()
    body = {"type": "RENTAL", "name": "Flat", "data": RENTAL}

    missing = await http.put(f"{URL}/{uuid4()}", json=body)
    other_calculator = await http.put(
        f"{URL}/{created['id']}", json={**body, "type": "SAVINGS"}
    )
    for response in (
        missing,
        other_calculator,
        await http.delete(f"{URL}/{uuid4()}"),
    ):
        assert response.status_code == 404
        assert (await response.get_json())["code"] == "SAVED_CALCULATION_NOT_FOUND"

    assert (await http.put(f"{URL}/nope", json=body)).status_code == 400
    assert (await http.delete(f"{URL}/nope")).status_code == 400
    assert await _all(http) == [created]
