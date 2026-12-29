import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from domain.instrument_exposure import ExposureSource, Region, Sector
from infrastructure.client.stock_profile.stock_profile_dataset_client import (
    StockProfileDatasetClient,
    StockProfilesUnavailable,
    parse_stock_profile_dataset,
)

APPLE, TESCO = "US0378331005", "GB00BLGZ9862"


def _raw(stocks, age=timedelta(days=1), **extra):
    updated_at = (datetime.now(timezone.utc) - age).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "v": 1,
        "updated_at": updated_at,
        "source": "financedatabase",
        "stocks": stocks,
        **extra,
    }


def _client(raw=None, error=None, status=200, stored=None):
    store = MagicMock()
    store.load = AsyncMock(return_value=json.dumps(stored) if stored else None)
    store.save = AsyncMock()
    client = StockProfileDatasetClient(store=store)
    response = MagicMock(ok=status == 200, status=status, headers={})
    response.json = AsyncMock(return_value=raw)
    response.text = AsyncMock(return_value="")
    session = MagicMock(get=AsyncMock(return_value=response, side_effect=error))
    client._loader._session = session
    return client, session.get


@pytest.mark.asyncio
async def test_downloads_only_the_file_of_the_country_of_the_isin():
    client, get = _client(_raw({APPLE: ["US", "TECHNOLOGY"]}))

    composition = await client.get_composition(APPLE)

    assert composition.source == ExposureSource.FINANCE_DATABASE
    assert composition.regions == {Region.UNITED_STATES: 100}
    assert composition.sectors == {Sector.TECHNOLOGY: 100}
    assert await client.get_composition("US5949181045") is None
    assert get.await_count == 1
    assert get.await_args.args[0].endswith("/stock-profiles/v1/US.json")


@pytest.mark.asyncio
async def test_tells_what_it_knows_of_a_company():
    client, _ = _client(_raw({TESCO: ["GB", None], APPLE: [None, None]}))

    composition = await client.get_composition(TESCO)

    assert (composition.regions, composition.sectors) == (
        {Region.UNITED_KINGDOM: 100},
        {},
    )


@pytest.mark.asyncio
async def test_an_old_file_is_better_than_none():
    client, get = _client(
        error=httpx.ConnectError("offline"),
        stored=_raw({APPLE: ["US", "TECHNOLOGY"]}, timedelta(days=90)),
    )

    assert await client.get_composition(APPLE) is not None
    get.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [{"error": httpx.ConnectError("offline")}, {"status": 404}]
)
async def test_without_the_file_it_cannot_tell(failure):
    client, _ = _client(**failure)

    with pytest.raises(StockProfilesUnavailable):
        await client.get_composition(APPLE)


@pytest.mark.parametrize(
    "raw", [[], {**_raw({APPLE: [None, None]}), "v": 2}, _raw({}), _raw([APPLE])]
)
def test_rejects_what_is_not_a_file_of_this_version(raw):
    assert parse_stock_profile_dataset("US", raw) is None
