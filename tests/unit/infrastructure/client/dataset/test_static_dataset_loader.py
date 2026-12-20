import json
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from infrastructure.client.dataset.static_dataset_loader import StaticDatasetLoader

BASE_URL = "https://static.example/datasets"


def _response(raw=None, status=200, headers=None):
    response = MagicMock()
    response.status = status
    response.ok = 200 <= status < 300
    response.headers = headers or {}
    response.json = AsyncMock(return_value=raw)
    response.text = AsyncMock(return_value="")
    return response


class MemoryStore:
    def __init__(self, initial=None):
        self.data = dict(initial or {})
        self.saved: list[str] = []

    async def load(self, key):
        return self.data.get(key)

    async def save(self, key, raw_text):
        self.saved.append(key)
        self.data[key] = raw_text


def _parse(_key, raw):
    return raw if isinstance(raw, dict) and "version" in raw else None


def _loader(*responses, store=None):
    """A loader whose datasets are always outdated and never on cooldown, so
    every load goes to the remote."""
    loader = StaticDatasetLoader(
        name="test",
        base_url=BASE_URL,
        parse=_parse,
        is_fresh=lambda _dataset: False,
        store=store,
    )
    loader.REFRESH_COOLDOWN = timedelta(0)
    session = MagicMock()
    session.get = AsyncMock(side_effect=list(responses))
    loader._session = session
    return loader, session


def _sent_etag(session, call: int):
    headers = session.get.await_args_list[call].kwargs.get("headers") or {}
    return headers.get("If-None-Match")


class TestConditionalRefresh:
    @pytest.mark.asyncio
    async def test_first_download_is_unconditional(self):
        loader, session = _loader(_response({"version": 1}, headers={"etag": 'W/"v1"'}))

        assert await loader.load("FX") == {"version": 1}
        assert "headers" not in session.get.await_args.kwargs
        assert session.get.await_args.args == (f"{BASE_URL}/FX.json",)

    @pytest.mark.asyncio
    async def test_unchanged_dataset_answered_with_304_keeps_the_copy(self):
        loader, session = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response(status=304),
        )
        parse = MagicMock(side_effect=_parse)
        loader._parse = parse

        first = await loader.load("FX")
        second = await loader.load("FX")

        assert second is first
        assert _sent_etag(session, 1) == 'W/"v1"'
        assert parse.call_count == 1

    @pytest.mark.asyncio
    async def test_304_does_not_persist_again(self):
        store = MemoryStore()
        loader, _ = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response(status=304),
            store=store,
        )

        await loader.load("FX")
        await loader.load("FX")

        assert store.saved == ["FX"]

    @pytest.mark.asyncio
    async def test_changed_dataset_replaces_the_copy_and_its_etag(self):
        loader, session = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response({"version": 2}, headers={"etag": 'W/"v2"'}),
            _response(status=304),
        )

        await loader.load("FX")
        assert await loader.load("FX") == {"version": 2}
        assert await loader.load("FX") == {"version": 2}

        assert _sent_etag(session, 1) == 'W/"v1"'
        assert _sent_etag(session, 2) == 'W/"v2"'

    @pytest.mark.asyncio
    async def test_etag_header_matched_whatever_its_case(self):
        loader, session = _loader(
            _response({"version": 1}, headers={"ETag": '"abc"'}),
            _response(status=304),
        )

        await loader.load("FX")
        await loader.load("FX")

        assert _sent_etag(session, 1) == '"abc"'

    @pytest.mark.asyncio
    async def test_response_without_etag_makes_the_next_request_unconditional(
        self,
    ):
        loader, session = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response({"version": 2}),
            _response({"version": 3}),
        )

        await loader.load("FX")
        await loader.load("FX")
        assert await loader.load("FX") == {"version": 3}

        assert _sent_etag(session, 2) is None

    @pytest.mark.asyncio
    async def test_copy_from_the_store_is_refreshed_unconditionally(self):
        store = MemoryStore({"FX": json.dumps({"version": 1})})
        loader, session = _loader(
            _response({"version": 2}, headers={"etag": 'W/"v2"'}), store=store
        )

        assert await loader.load("FX") == {"version": 2}
        assert "headers" not in session.get.await_args.kwargs

    @pytest.mark.asyncio
    async def test_invalid_new_version_keeps_the_old_copy_and_its_etag(self):
        loader, session = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response({"broken": True}, headers={"etag": 'W/"v2"'}),
            _response(status=304),
        )

        await loader.load("FX")
        assert await loader.load("FX") == {"version": 1}
        assert await loader.load("FX") == {"version": 1}

        assert _sent_etag(session, 2) == 'W/"v1"'

    @pytest.mark.asyncio
    async def test_failed_refresh_keeps_the_etag(self):
        loader, session = _loader(
            _response({"version": 1}, headers={"etag": 'W/"v1"'}),
            _response(status=503),
            _response(status=304),
        )

        await loader.load("FX")
        assert await loader.load("FX") == {"version": 1}
        assert await loader.load("FX") == {"version": 1}

        assert _sent_etag(session, 2) == 'W/"v1"'

    @pytest.mark.asyncio
    async def test_unexpected_304_without_a_copy_gives_nothing(self):
        loader, session = _loader(_response(status=304))

        assert await loader.load("FX") is None
        assert "headers" not in session.get.await_args.kwargs
