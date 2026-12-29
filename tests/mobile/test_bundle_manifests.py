"""The mobile app runs the backend in two Pyodide workers, each loading only the
files its manifests list (frontend/app/scripts/bundle-python.js). A module that
imports a file left out of its worker fails only on a device, so this mirrors
how the script sorts the files and checks every import resolves."""

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "frontend" / "app" / "scripts" / "bundle-python.js"
SOURCE_ROOT = REPO / "finanze"
CUSTOM_ROOT = REPO / "frontend" / "app" / "src" / "python"

PACKAGES = {"domain", "application", "infrastructure", "finanze"}

# written by the build, or imported only on paths the worker never takes
KNOWN_UNRESOLVED = {
    ("main", "finanze.build_config"),
    ("background", "finanze.build_config"),
    ("background", "infrastructure.cloud.backup.capacitor_backup_processor"),
}


def _patterns(script: str, name: str) -> list[str]:
    match = re.search(rf"const {name} = \[(.*?)\n\]", script, re.S)
    assert match, f"{name} not found in bundle-python.js"
    body = re.sub(r"//[^\n]*", "", match.group(1))
    return re.findall(r'"([^"]+)"', body)


def _matches(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern.endswith("/"):
            if path.startswith(pattern) or f"/{pattern}" in path:
                return True
        elif path == pattern or path.endswith(f"/{pattern}") or path.endswith(pattern):
            return True
    return False


def _bundled_files(script: str) -> dict[str, Path]:
    excluded_dirs = _patterns(script, "EXCLUDED_DIRS")
    included_dirs = _patterns(script, "INCLUDE_DIRS")
    excluded_paths = _patterns(script, "EXCLUDED_PATHS")
    excluded_files = set(_patterns(script, "EXCLUDED_FILES"))
    files: dict[str, Path] = {}
    for path in SOURCE_ROOT.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(SOURCE_ROOT).as_posix()
        included = any(relative.startswith(f"{d}/") for d in included_dirs)
        if any(d in relative for d in excluded_dirs) and not included:
            continue
        if path.name in excluded_files or _matches(relative, excluded_paths):
            continue
        files[f"finanze/{relative}"] = path
    for path in CUSTOM_ROOT.rglob("*.py"):
        if "__pycache__" not in path.parts:
            files[path.relative_to(CUSTOM_ROOT).as_posix()] = path
    return files


def _workers() -> dict[str, dict[str, Path]]:
    script = SCRIPT.read_text()
    files = _bundled_files(script)
    core = _patterns(script, "CORE_PATTERNS")
    lazy = _patterns(script, "LAZY_PATTERNS")
    background = _patterns(script, "BACKGROUND_PATTERNS")
    background_only = _patterns(script, "BACKGROUND_ONLY_PATTERNS")
    return {
        "main": {
            name: path
            for name, path in files.items()
            if _matches(name, core)
            or _matches(name, lazy)
            or not _matches(name, background_only)
        },
        "background": {
            name: path for name, path in files.items() if _matches(name, background)
        },
    }


def _resolves(module: str, available: dict[str, Path]) -> bool:
    for base in ("finanze/", ""):
        path = base + module.replace(".", "/")
        if f"{path}.py" in available or f"{path}/__init__.py" in available:
            return True
        if any(name.startswith(f"{path}/") for name in available):
            return True
    return False


def _unresolved(worker: str, available: dict[str, Path]) -> set[tuple[str, str]]:
    missing = set()
    for name, path in available.items():
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                modules = [node.module]
            else:
                continue
            for module in modules:
                if module.split(".")[0] not in PACKAGES:
                    continue
                if (worker, module) in KNOWN_UNRESOLVED:
                    continue
                if not _resolves(module, available):
                    missing.add((name, module))
    return missing


@pytest.mark.parametrize("worker", ["main", "background"])
def test_every_import_ships_with_its_worker(worker):
    available = _workers()[worker]

    assert _unresolved(worker, available) == set()


def test_the_instrument_providers_start_without_the_files_that_come_last():
    """They are created before the lazy files are on the phone."""
    script = SCRIPT.read_text()
    comes_last = _patterns(script, "LAZY_PATTERNS")
    background_only = _patterns(script, "BACKGROUND_ONLY_PATTERNS")
    at_start = {
        name: path
        for name, path in _workers()["main"].items()
        if _matches(name, _patterns(script, "CORE_PATTERNS"))
        or not _matches(name, comes_last + background_only)
    }
    providers = {
        name: path
        for name, path in at_start.items()
        if "infrastructure/client/instrument/" in name
    }

    missing = {
        (name, node.module)
        for name, path in providers.items()
        for node in ast.parse(path.read_text()).body
        if isinstance(node, ast.ImportFrom)
        and node.module.split(".")[0] in PACKAGES
        and not _resolves(node.module, at_start)
    }

    assert providers
    assert missing == set()


def test_the_gains_timeline_and_hand_kept_holdings_ship_where_they_run():
    workers = _workers()

    assert (
        "finanze/application/use_cases/get_gains_timeline.py" in workers["background"]
    )
    assert "finanze/application/use_cases/manual_holdings_common.py" in workers["main"]
    assert "finanze/application/use_cases/get_gains_timeline.py" not in workers["main"]
