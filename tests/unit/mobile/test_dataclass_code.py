import builtins
import dataclasses
import inspect
import marshal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pydantic
import pytest

_MODULE_PATH = (
    Path(__file__).resolve().parents[3] / "frontend/app/src/python/dataclass_code.py"
)


@pytest.fixture
def loader(monkeypatch, tmp_path):
    # The module changes these three, and monkeypatch puts them back
    monkeypatch.setattr(dataclasses, "exec", builtins.exec, raising=False)
    monkeypatch.setattr(dataclasses, "inspect", inspect)
    monkeypatch.setenv("PYDANTIC_DISABLE_PLUGINS", "")
    spec = spec_from_file_location("mobile_dataclass_code", _MODULE_PATH)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_ROOT", str(tmp_path))
    return module


def _save(loader, monkeypatch, tmp_path, define):
    codes = {}

    def record(source, globals_, locals_):
        code = compile(source, "<string>", "exec", dont_inherit=True)
        codes[loader.digest(source)] = marshal.dumps(code)
        builtins.exec(code, globals_, locals_)

    with monkeypatch.context() as patch:
        patch.setattr(dataclasses, "exec", record)
        define()
    (tmp_path / "dataclass_code_core.bin").write_bytes(marshal.dumps(codes))
    return codes


def _define_plain():
    @dataclasses.dataclass
    class Plain:
        name: str
        tags: list = dataclasses.field(default_factory=list)

    return Plain


def _define_strict():
    @dataclasses.dataclass(frozen=True, order=True, kw_only=True, slots=True)
    class Strict:
        amount: int
        note: str = "none"

    return Strict


def _define_pydantic():
    @pydantic.dataclasses.dataclass
    class Validated:
        amount: int

    return Validated


@pytest.mark.parametrize("define", [_define_plain, _define_strict, _define_pydantic])
def test_uses_the_saved_code_instead_of_compiling(
    loader, monkeypatch, tmp_path, define
):
    # If this fails after updating Python or Pydantic, `dataclasses` has changed
    # what dataclass_code.py relies on
    assert _save(loader, monkeypatch, tmp_path, define)

    loader.load_saved(["core", "core_shared"])
    define()

    assert loader.compiled_here == 0


def test_classes_from_saved_code_behave_the_same(loader, monkeypatch, tmp_path):
    for define in (_define_plain, _define_strict, _define_pydantic):
        _save(loader, monkeypatch, tmp_path, define)
        loader.load_saved(["core"])

    plain = _define_plain()
    assert plain("a", ["b"]) == plain(name="a", tags=["b"])
    assert repr(plain("a")).endswith("Plain(name='a', tags=[])")
    assert plain("a").tags is not plain("a").tags

    strict = _define_strict()
    assert strict(amount=1) < strict(amount=2)
    assert hash(strict(amount=1)) == hash(strict(amount=1))
    assert not hasattr(strict(amount=1), "__dict__")
    with pytest.raises(dataclasses.FrozenInstanceError):
        strict(amount=1).amount = 2
    with pytest.raises(TypeError):
        strict(1)

    validated = _define_pydantic()
    assert validated(amount="3").amount == 3
    with pytest.raises(pydantic.ValidationError):
        validated(amount="x")
    assert loader.compiled_here == 0


def test_compiles_what_was_not_saved(loader, monkeypatch, tmp_path):
    _save(loader, monkeypatch, tmp_path, _define_plain)
    loader.load_saved(["core", "deferred"])

    strict = _define_strict()

    assert loader.compiled_here == 1
    assert strict(amount=1).note == "none"


def test_works_without_any_saved_code(loader):
    loader.load_saved(["core", "core_shared"])

    assert _define_plain()("a").name == "a"
    assert loader.compiled_here == 1


def test_keeps_written_docstrings_and_leaves_inspect_alone(loader):
    @dataclasses.dataclass
    class Documented:
        """Written by hand"""

        name: str

    assert Documented.__doc__ == "Written by hand"
    assert _define_plain().__doc__ == "Plain"
    assert list(inspect.signature(Documented).parameters) == ["name"]
