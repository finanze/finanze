import sqlite3

import pytest

from domain.data_init import DatasourceInitContext
from domain.native_entities import BTB_FINANCE
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.versions.v0.v13.v0130_3_btb_finance_integration import (
    V01303BtbFinanceIntegration,
)

_SCHEMA = """
CREATE TABLE external_integrations (
    id     VARCHAR(36) NOT NULL PRIMARY KEY,
    name   VARCHAR(48) NOT NULL,
    type   VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL
);
CREATE TABLE entities (
    id         CHAR(36) PRIMARY KEY,
    name       TEXT NOT NULL,
    natural_id TEXT,
    type       VARCHAR(64) NOT NULL,
    origin     VARCHAR(32) NOT NULL
);
"""


@pytest.mark.asyncio
async def test_adds_the_entity_and_the_integration_turned_off():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)

    async with DBClient(conn).tx(skip_last_update=True) as cursor:
        await V01303BtbFinanceIntegration().upgrade(
            cursor, DatasourceInitContext(config=None)
        )

    integration = conn.execute("SELECT * FROM external_integrations").fetchone()
    assert tuple(integration) == (
        "BTB_FINANCE",
        "BTB Finance",
        "CRYPTO_PROVIDER",
        "OFF",
    )
    entity = conn.execute("SELECT * FROM entities").fetchone()
    assert tuple(entity) == (
        str(BTB_FINANCE.id),
        "BTB Finance",
        None,
        "CRYPTO_WALLET",
        "NATIVE",
    )
