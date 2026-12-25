import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType

import pytest

_MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "frontend/app/src/python/mobile_requirements.py"
)


class FakeProxy:
    def __init__(self, function):
        self.function = function
        self.destroyed = False

    def __call__(self, *args):
        return self.function(*args)

    def destroy(self):
        self.destroyed = True


@pytest.fixture
def requirements(monkeypatch):
    calls = []
    failures = []
    proxies = []

    async def load_package(requested, errorCallback):
        calls.append(requested)
        for message in failures:
            errorCallback(message)

    def create_proxy(function):
        proxies.append(FakeProxy(function))
        return proxies[-1]

    pyodide_js = ModuleType("pyodide_js")
    pyodide_js.loadPackage = load_package
    pyodide = ModuleType("pyodide")
    ffi = ModuleType("pyodide.ffi")
    ffi.create_proxy = create_proxy
    ffi.to_js = list
    manifest = ModuleType("wheels_manifest")
    for stage in ("CORE", "DEFERRED", "LAZY", "BACKGROUND"):
        setattr(manifest, f"PYODIDE_PACKAGES_{stage}", [f"{stage.lower()}-package"])
        setattr(manifest, f"LOCAL_WHEELS_{stage}", [f"/{stage.lower()}.whl"])
    manifest.LOCAL_WHEELS_LAZY = manifest.PYODIDE_PACKAGES_LAZY = []
    for name, module in {
        "pyodide_js": pyodide_js,
        "pyodide": pyodide,
        "pyodide.ffi": ffi,
        "wheels_manifest": manifest,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    spec = spec_from_file_location("mobile_requirements_under_test", _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.calls, module.failures, module.proxies = calls, failures, proxies
    return module


@pytest.mark.asyncio
async def test_each_stage_loads_its_packages_in_one_call(requirements):
    await requirements.install()
    await requirements.install_deferred()
    await requirements.install_background()

    assert requirements.calls == [
        ["core-package", "/core.whl"],
        ["deferred-package", "/deferred.whl"],
        ["background-package", "/background.whl"],
    ]
    assert all(proxy.destroyed for proxy in requirements.proxies)


@pytest.mark.asyncio
async def test_a_stage_without_packages_loads_nothing(requirements):
    await requirements.install_lazy()

    assert requirements.calls == []


@pytest.mark.asyncio
async def test_a_package_that_does_not_load_is_an_error(requirements):
    requirements.failures.append("Failed to fetch /deferred.whl")

    with pytest.raises(RuntimeError, match="deferred packages.*Failed to fetch"):
        await requirements.install_deferred()

    assert requirements.proxies[0].destroyed
