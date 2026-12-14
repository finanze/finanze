from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from infrastructure.mcp.tools.crypto import CommodityInput, register


class _Registry:
    def __init__(self):
        self.tools = {}

    def _keep(self, *args, **kwargs):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator

    read = _keep
    write = _keep


def _input(**extra):
    return CommodityInput(
        name="Coin", type="GOLD", amount="1", unit="TROY_OUNCE", **extra
    )


@pytest.mark.asyncio
async def test_save_commodities_passes_the_piece_key_when_given():
    registry = _Registry()
    ucs = MagicMock()
    ucs.save_commodities = AsyncMock()
    register(registry, ucs)
    kept = uuid4()

    await registry.tools["save_commodities"]([_input(piece_key=kept), _input()])

    registers = ucs.save_commodities.execute.await_args.args[0].registers
    assert registers[0].piece_key == kept
    assert registers[1].piece_key is None
