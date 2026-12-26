from uuid import uuid4

import pytest

from domain.data_init import DatasourceInitParams
from domain.native_entities import BINANCE, KRAKEN
from domain.user import User
from infrastructure.repository.db import manager as manager_module
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.manager import DBManager
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.db.versions.v0.v13.v0130_7_kraken import V01307Kraken
from infrastructure.repository.entity.entity_repository import EntitySQLRepository


@pytest.mark.asyncio
@pytest.mark.parametrize("existing", [False, True])
async def test_kraken_is_registered_in_new_and_upgraded_databases(
    tmp_path, monkeypatch, existing
):
    user = User(id=uuid4(), username="test", path=tmp_path, last_login=None)
    params = DatasourceInitParams.build(user=user, password="test-password")
    client = DBClient()
    manager = DBManager(client)
    repo = EntitySQLRepository(client)

    if existing:
        added_in = [type(version) for version in versions].index(V01307Kraken)
        with monkeypatch.context() as patch:
            patch.setattr(manager_module, "versions", versions[:added_in])
            await manager.initialize(params)
            assert await repo.get_by_id(KRAKEN.id) is None
            await manager.lock()

    await manager.initialize(params)
    try:
        entities = {entity.id: entity for entity in await repo.get_all()}
        assert entities[KRAKEN.id].name == KRAKEN.name
        assert entities[KRAKEN.id].type == KRAKEN.type
        assert entities[KRAKEN.id].origin == KRAKEN.origin
        assert entities[BINANCE.id].name == BINANCE.name
    finally:
        await manager.lock()
