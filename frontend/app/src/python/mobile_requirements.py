import sys

import pyodide_js
from pyodide.ffi import create_proxy, to_js
from wheels_manifest import (
    LOCAL_WHEELS_BACKGROUND,
    LOCAL_WHEELS_CORE,
    LOCAL_WHEELS_DEFERRED,
    LOCAL_WHEELS_LAZY,
    PYODIDE_PACKAGES_BACKGROUND,
    PYODIDE_PACKAGES_CORE,
    PYODIDE_PACKAGES_DEFERRED,
    PYODIDE_PACKAGES_LAZY,
)


async def _install(stage: str, packages: list[str], wheels: list[str]) -> None:
    requested = [*packages, *wheels]
    if not requested:
        return

    # loadPackage only prints the packages it could not load
    errors: list[str] = []
    on_error = create_proxy(errors.append)
    try:
        await pyodide_js.loadPackage(to_js(requested), errorCallback=on_error)
    finally:
        on_error.destroy()

    if errors:
        raise RuntimeError(f"Failed to load {stage} packages: {'; '.join(errors)}")
    print(f"{stage.capitalize()} packages installed.")


async def install() -> None:
    print(f"Python: {sys.version}")
    print(f"Platform: {sys.platform}")
    await _install("core", PYODIDE_PACKAGES_CORE, LOCAL_WHEELS_CORE)


async def install_deferred() -> None:
    await _install("deferred", PYODIDE_PACKAGES_DEFERRED, LOCAL_WHEELS_DEFERRED)


async def install_lazy() -> None:
    await _install("lazy", PYODIDE_PACKAGES_LAZY, LOCAL_WHEELS_LAZY)


async def install_background() -> None:
    await _install("background", PYODIDE_PACKAGES_BACKGROUND, LOCAL_WHEELS_BACKGROUND)
