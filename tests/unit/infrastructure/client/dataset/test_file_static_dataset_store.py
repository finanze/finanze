import os

import pytest

from infrastructure.client.dataset.file_static_dataset_store import (
    FileStaticDatasetStore,
)


@pytest.mark.asyncio
async def test_round_trip_creates_namespace_directory(tmp_path):
    store = FileStaticDatasetStore(str(tmp_path), "benchmarks")

    assert await store.load("SP500") is None
    await store.save("SP500", '{"v":1}')

    assert await store.load("SP500") == '{"v":1}'
    assert os.path.exists(tmp_path / "datasets" / "benchmarks" / "SP500.json")
    assert not os.path.exists(tmp_path / "datasets" / "benchmarks" / "SP500.json.tmp")


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["../escape", "a/b", "", "with space"])
async def test_rejects_unsafe_keys(tmp_path, key):
    store = FileStaticDatasetStore(str(tmp_path), "benchmarks")

    await store.save(key, "{}")

    assert await store.load(key) is None
    assert not os.path.exists(tmp_path / "escape.json")


@pytest.mark.asyncio
async def test_empty_file_is_treated_as_missing(tmp_path):
    store = FileStaticDatasetStore(str(tmp_path), "fx")
    await store.save("USD", "")

    assert await store.load("USD") is None
