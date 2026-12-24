import builtins
import dataclasses
import inspect
import marshal
import os
import types
from hashlib import blake2b

# `dataclasses` writes the methods of each class as text and compiles it when the
# class is defined, a good part of the start-up on a slow phone. That code is
# compiled at build time (scripts/save-dataclass-code.mjs) and looked up here by
# its exact text; whatever is not found is compiled as usual.

_ROOT = os.path.dirname(os.path.abspath(__file__))
_saved: dict[bytes, bytes] = {}
compiled_here = 0


def digest(source: str) -> bytes:
    return blake2b(source.encode(), digest_size=16).digest()


def load_saved(bundles: list[str]) -> None:
    for bundle in bundles:
        path = f"{_ROOT}/dataclass_code_{bundle}.bin"
        if os.path.exists(path):
            with open(path, "rb") as file:
                _saved.update(marshal.loads(file.read()))


def _exec(source, globals_, locals_):
    global compiled_here
    code = _saved.get(digest(source))
    if code is None:
        compiled_here += 1
        builtins.exec(source, globals_, locals_)
    else:
        builtins.exec(marshal.loads(code), globals_, locals_)


def _no_signature(*_, **__):
    raise TypeError


dataclasses.exec = _exec
# It only goes in the docstring of the classes without one, which nobody reads
dataclasses.inspect = types.SimpleNamespace(
    **{**vars(inspect), "signature": _no_signature}
)
# Pydantic looks for plugins in every installed package, and there are none
os.environ["PYDANTIC_DISABLE_PLUGINS"] = "__all__"
