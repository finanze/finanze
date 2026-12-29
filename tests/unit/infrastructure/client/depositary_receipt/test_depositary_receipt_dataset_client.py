import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from infrastructure.client.depositary_receipt.depositary_receipt_dataset_client import (
    DepositaryReceiptDatasetClient,
    parse_depositary_receipt_dataset,
)

TSMC, ALIBABA = "US8740391003", "US01609W1027"


def _raw(isins, age=timedelta(days=1), **extra):
    updated_at = (datetime.now(timezone.utc) - age).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "v": 1,
        "updated_at": updated_at,
        "source": "esma-firds",
        "isins": isins,
        **extra,
    }


def _client(raw=None, error=None, status=200, stored=None):
    store = MagicMock()
    store.load = AsyncMock(return_value=json.dumps(stored) if stored else None)
    store.save = AsyncMock()
    client = DepositaryReceiptDatasetClient(store=store)
    response = MagicMock(ok=status == 200, status=status, headers={})
    response.json = AsyncMock(return_value=raw)
    response.text = AsyncMock(return_value="")
    session = MagicMock()
    session.get = AsyncMock(return_value=response, side_effect=error)
    client._loader._session = session
    return client, session.get, store


@pytest.mark.asyncio
async def test_downloads_the_list_and_keeps_it():
    client, get, store = _client(_raw([TSMC, ALIBABA]))

    assert await client.get_shares() == {TSMC: None, ALIBABA: None}
    assert await client.get_shares() == {TSMC: None, ALIBABA: None}

    assert get.await_count == 1
    assert get.await_args.args[0].endswith("/depositary-receipts/v1/list.json")
    store.save.assert_awaited_once()


@pytest.mark.asyncio
async def test_tells_the_share_behind_the_ones_that_have_it():
    client, _, _ = _client(_raw([TSMC, ALIBABA], underlyings={TSMC: "TW0002330008"}))

    assert await client.get_shares() == {TSMC: "TW0002330008", ALIBABA: None}


@pytest.mark.asyncio
async def test_uses_the_stored_list_while_it_is_recent():
    client, get, _ = _client(stored=_raw([TSMC]))

    assert await client.get_shares() == {TSMC: None}

    get.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_old_list_is_better_than_none_when_it_cannot_be_downloaded():
    client, get, _ = _client(
        error=httpx.ConnectError("offline"), stored=_raw([TSMC], timedelta(days=90))
    )

    assert await client.get_shares() == {TSMC: None}

    get.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [{"error": httpx.ConnectError("offline")}, {"status": 404}]
)
async def test_is_empty_when_it_was_never_downloaded(failure):
    client, _, _ = _client(**failure)

    assert await client.get_shares() == {}


@pytest.mark.parametrize(
    "raw", [[], {**_raw([TSMC]), "v": 2}, _raw([]), _raw("US8740391003")]
)
def test_rejects_what_is_not_a_list_of_this_version(raw):
    assert parse_depositary_receipt_dataset("list", raw) is None
