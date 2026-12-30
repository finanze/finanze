from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.instrument_exposure import (
    AssetBucket,
    ExposureSource,
    InstrumentComposition,
    InstrumentKind,
    RegisteredInstrument,
    Region,
    Sector,
)
from infrastructure.client.instrument.instrument_exposure_adapter import (
    InstrumentExposureAdapter,
)

ISIN = "IE00B4L5Y983"
SOURCES = ("stock_profiles", "yahoo", "etf_list", "finect", "extraetf", "ft")
HUNDRED = Dezimal(100)
WHOLE = InstrumentComposition(
    ExposureSource.FINECT,
    {AssetBucket.EQUITY: HUNDRED},
    {Region.JAPAN: HUNDRED},
    {Sector.ENERGY: HUNDRED},
)
REGIONS_ONLY = InstrumentComposition(
    ExposureSource.FINECT, {AssetBucket.EQUITY: HUNDRED}, {Region.JAPAN: HUNDRED}
)


def _adapter(**answers):
    clients = {
        name: SimpleNamespace(
            get_composition=AsyncMock(
                side_effect=answers.get(name)
                if isinstance(answers.get(name), Exception)
                else None,
                return_value=answers.get(name),
            )
        )
        for name in SOURCES
    }

    def asked():
        return [
            name for name in SOURCES if clients[name].get_composition.await_count == 1
        ]

    return InstrumentExposureAdapter(**clients), asked


def _instrument(kind, key=ISIN):
    return RegisteredInstrument(id=uuid4(), key=key, kind=kind, name="Name")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "sources"),
    [
        (InstrumentKind.STOCK, ["stock_profiles", "yahoo"]),
        (InstrumentKind.ETF, ["etf_list", "finect", "extraetf"]),
        (InstrumentKind.MUTUAL_FUND, ["finect", "ft"]),
        (InstrumentKind.PENSION_FUND, ["finect"]),
    ],
)
async def test_asks_the_ones_that_know_each_kind(kind, sources):
    adapter, asked = _adapter()

    lookup = await adapter.lookup(_instrument(kind))

    assert asked() == sources
    assert (lookup.compositions, lookup.answered) == ([], True)


@pytest.mark.asyncio
async def test_stops_once_it_is_all_told():
    adapter, asked = _adapter(finect=WHOLE)

    lookup = await adapter.lookup(_instrument(InstrumentKind.ETF))

    assert lookup.compositions == [WHOLE]
    assert "extraetf" not in asked()


@pytest.mark.asyncio
async def test_asks_the_next_one_for_what_is_missing():
    adapter, _ = _adapter(finect=REGIONS_ONLY, ft=WHOLE)

    lookup = await adapter.lookup(_instrument(InstrumentKind.MUTUAL_FUND))

    assert lookup.compositions == [REGIONS_ONLY, WHOLE]


@pytest.mark.asyncio
async def test_a_source_that_fails_does_not_stop_the_others():
    adapter, _ = _adapter(finect=RuntimeError("down"), extraetf=WHOLE)

    lookup = await adapter.lookup(_instrument(InstrumentKind.ETF))

    assert (lookup.compositions, lookup.answered) == ([WHOLE], True)


@pytest.mark.asyncio
async def test_it_is_not_answered_while_one_that_could_tell_fails():
    adapter, _ = _adapter(finect=REGIONS_ONLY, ft=RuntimeError("down"))

    lookup = await adapter.lookup(_instrument(InstrumentKind.MUTUAL_FUND))

    assert (lookup.compositions, lookup.answered) == ([REGIONS_ONLY], False)


@pytest.mark.asyncio
async def test_does_not_ask_for_what_has_no_code():
    adapter, asked = _adapter()

    lookup = await adapter.lookup(_instrument(InstrumentKind.STOCK, "SAN"))

    assert (lookup.compositions, asked()) == ([], [])


@pytest.mark.asyncio
async def test_works_without_the_financial_times():
    finect = SimpleNamespace(get_composition=AsyncMock(return_value=None))
    adapter = InstrumentExposureAdapter(None, None, None, finect, None)

    lookup = await adapter.lookup(_instrument(InstrumentKind.MUTUAL_FUND))

    assert lookup.answered
