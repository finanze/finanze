import sqlite3
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from domain.data_init import DatasourceInitContext
from infrastructure.keychain.public_keychain_adapter import PublicKeychainAdapter
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v08.v080_7_public_keychain import (
    V0807PublicKeychain,
)
from infrastructure.repository.db.versions.v0.v13.v0130_6_crescenta_keychain import (
    V01306CrescentaKeychain,
)
from infrastructure.repository.keychain.public_keychain_repository import (
    PublicKeychainRepository,
)

CRESCENTA_KEY = "ef096d54fedf1d03"


async def _upgrade(client: DBClient, migration):
    async with client.tx(skip_last_update=True) as cursor:
        await migration.upgrade(cursor, DatasourceInitContext(config=None))


@pytest_asyncio.fixture
async def client():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    client = DBClient(conn)
    await _upgrade(client, V0807PublicKeychain())
    yield client
    conn.close()


@pytest.mark.asyncio
async def test_adds_the_secret_and_fetches_the_published_keys_right_away(client):
    await _upgrade(client, V01306CrescentaKeychain())
    fetcher = AsyncMock()
    fetcher.fetch.return_value = []

    keychain = await PublicKeychainAdapter(
        PublicKeychainRepository(client=client), fetcher
    ).load()

    assert len(keychain.get("CRESCENTA_SECRET").decode()) == 15
    assert keychain.get("MYI_SKEY") is not None
    fetcher.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_keeps_a_secret_downloaded_before_the_upgrade(client):
    async with client.tx(skip_last_update=True) as cursor:
        await cursor.execute(
            "INSERT INTO public_keychain VALUES (?, 'newer', 1, 3, '2026-12-26T00:00:00+00:00')",
            (CRESCENTA_KEY,),
        )

    await _upgrade(client, V01306CrescentaKeychain())

    entries = await PublicKeychainRepository(client=client).retrieve()
    stored = next(e for e in entries if e.key == CRESCENTA_KEY)
    assert (stored.value, stored.version) == ("newer", 3)
