import asyncio
import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from domain.platform import OS
from domain.status import FFStatus

_MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "frontend/app/src/python/finanze/infrastructure/client/features"
    / "capacitor_feature_flag_client.py"
)


class FakePreferences:
    def __init__(self, values=None, error=None):
        self.values = dict(values or {})
        self.error = error

    async def get(self, key):
        if self.error:
            raise self.error
        return self.values.get(key)

    async def set(self, key, value):
        if self.error:
            raise self.error
        self.values[key] = value


class FakeSession:
    def __init__(self, data=None, error=None, seconds=0.0):
        self.data = data
        self.error = error
        self.seconds = seconds

    async def get(self, *_, **__):
        await asyncio.sleep(self.seconds)
        if self.error:
            raise self.error

        async def read_json():
            return self.data

        return SimpleNamespace(json=read_json)


def _flags(**statuses):
    return {
        "features": {
            name: {status: {"target": [{"type": "ALL"}]}}
            for name, status in statuses.items()
        }
    }


SAVED = _flags(CLOUD="ON", RESTRICTED_COUNTRIES="ON")


@pytest.fixture
def make_client(monkeypatch):
    def make(preferences, session):
        js = ModuleType("js")
        js.jsBridge = SimpleNamespace(preferences=preferences)
        monkeypatch.setitem(sys.modules, "js", js)
        spec = spec_from_file_location("mobile_feature_flag_client", _MODULE_PATH)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        client = module.CapacitorFeatureFlagClient(operative_system=OS.ANDROID)
        client._session = session
        return client

    return make


def _saved_preferences():
    return FakePreferences({"feature_flags": json.dumps(SAVED)})


@pytest.mark.asyncio
async def test_saved_flags_are_known_before_the_fresh_ones_load(make_client):
    client = make_client(_saved_preferences(), FakeSession(_flags(), seconds=60))
    await client.restore()
    client.start_loading()

    async with asyncio.timeout(1):
        await client.wait_known()

    assert client.get_all() == {
        "CLOUD": FFStatus.ON,
        "RESTRICTED_COUNTRIES": FFStatus.ON,
    }


@pytest.mark.asyncio
async def test_without_saved_flags_they_are_known_when_loaded(make_client):
    preferences = FakePreferences()
    client = make_client(preferences, FakeSession(SAVED, seconds=0.02))
    await client.restore()
    client.start_loading()
    assert client.get_all() == {}

    await client.wait_known()

    assert client.get_value("RESTRICTED_COUNTRIES") == FFStatus.ON
    assert json.loads(preferences.values["feature_flags"]) == SAVED


@pytest.mark.asyncio
async def test_fresh_flags_replace_the_saved_ones(make_client):
    preferences = _saved_preferences()
    client = make_client(preferences, FakeSession(_flags(CLOUD="OFF")))
    await client.restore()
    client.start_loading()

    await client.wait_loaded()

    assert client.get_all() == {"CLOUD": FFStatus.OFF}
    assert json.loads(preferences.values["feature_flags"]) == _flags(CLOUD="OFF")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "session",
    [
        FakeSession(error=RuntimeError("offline")),
        FakeSession({"error": "login to the wifi"}),
        FakeSession(["unexpected"]),
        FakeSession({"features": {"CLOUD": "OFF"}}),
        FakeSession(None),
    ],
)
async def test_a_failed_load_keeps_the_saved_flags(make_client, session):
    preferences = _saved_preferences()
    client = make_client(preferences, session)
    await client.restore()
    client.start_loading()

    await client.wait_loaded()

    assert client.get_value("CLOUD") == FFStatus.ON
    assert json.loads(preferences.values["feature_flags"]) == SAVED


@pytest.mark.asyncio
async def test_a_load_that_never_ends_is_given_up(make_client, monkeypatch):
    client = make_client(FakePreferences(), FakeSession(SAVED, seconds=60))
    monkeypatch.setattr(type(client), "LOAD_TIMEOUT", 0.05)
    await client.restore()
    client.start_loading()

    async with asyncio.timeout(1):
        await client.wait_known()

    assert client.get_all() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "preferences",
    [
        FakePreferences({"feature_flags": "not json"}),
        FakePreferences({"feature_flags": '{"features": {"CLOUD": null}}'}),
        FakePreferences(error=RuntimeError("no storage")),
    ],
)
async def test_unreadable_saved_flags_do_not_break_the_start(make_client, preferences):
    client = make_client(preferences, FakeSession(SAVED))
    await client.restore()
    client.start_loading()

    await client.wait_known()

    assert client.get_value("CLOUD") == FFStatus.ON


@pytest.mark.asyncio
async def test_fixed_flags_win_over_the_loaded_ones(make_client):
    client = make_client(FakePreferences(), FakeSession(_flags(CONNECTIONS="ON")))
    client.fix("CONNECTIONS", "OFF")
    assert client.get_all() == {"CONNECTIONS": "OFF"}
    client.start_loading()

    await client.wait_loaded()

    assert client.get_value("CONNECTIONS") == "OFF"
    assert client.get_all() == {"CONNECTIONS": "OFF"}
