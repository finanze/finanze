import asyncio
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.get_exchange_rates import GetExchangeRatesImpl
from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import CommodityExchangeRate

_MOBILE_PATH = Path(__file__).resolve().parents[3] / "frontend/app/src/python/finanze"


def _load_mobile_module(name):
    spec = spec_from_file_location(f"mobile_{name}", _MOBILE_PATH / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_MODULE = _load_mobile_module("startup_exchange_rates")
_DEFERRED = _load_mobile_module("app_deferred")

EMPTY = {"EUR": {}, "USD": {}}
RATES = {"EUR": {"USD": Dezimal("1.1")}, "USD": {"EUR": Dezimal("0.9")}}


class FakeGetExchangeRates:
    def __init__(self, saved=None, load_seconds=0.0, error=None):
        self.rates = saved or EMPTY
        self.load_seconds = load_seconds
        self.error = error
        self.calls = []
        self.load_cancelled = False

    async def execute(self, initial_load=False, cached=False):
        self.calls.append((initial_load, cached))
        if cached:
            return self.rates
        try:
            await asyncio.sleep(self.load_seconds)
        except asyncio.CancelledError:
            self.load_cancelled = True
            raise
        if self.error:
            raise self.error
        self.rates = RATES
        return self.rates


async def _elapsed(coro):
    loop = asyncio.get_running_loop()
    start = loop.time()
    result = await coro
    return result, loop.time() - start


@pytest.mark.asyncio
async def test_saved_rates_are_served_without_waiting_for_the_load():
    saved = {"EUR": {"USD": Dezimal("1.05")}}
    rates = _MODULE.StartupExchangeRates(FakeGetExchangeRates(saved, load_seconds=60))
    rates.start_loading()

    result, elapsed = await _elapsed(rates.execute(cached=True))

    assert result == saved
    assert elapsed < 0.1


@pytest.mark.asyncio
async def test_without_saved_rates_it_waits_for_the_first_ones():
    rates = _MODULE.StartupExchangeRates(FakeGetExchangeRates(load_seconds=0.05))
    rates.start_loading()

    assert await rates.execute(cached=True) == RATES


@pytest.mark.asyncio
async def test_the_wait_for_the_first_rates_is_limited(monkeypatch):
    monkeypatch.setattr(_MODULE.StartupExchangeRates, "MAX_WAIT", 0.1)
    source = FakeGetExchangeRates(load_seconds=60)
    rates = _MODULE.StartupExchangeRates(source)
    rates.start_loading()

    result, elapsed = await _elapsed(rates.execute(cached=True))
    assert result == EMPTY
    assert 0.05 < elapsed < 1

    # The limit counts from the start, not from each request
    result, elapsed = await _elapsed(rates.execute(cached=True))
    assert result == EMPTY
    assert elapsed < 0.05
    assert source.load_cancelled is False


@pytest.mark.asyncio
async def test_a_load_that_never_ends_is_cancelled(monkeypatch):
    monkeypatch.setattr(_MODULE.StartupExchangeRates, "LOAD_TIMEOUT", 0.05)
    source = FakeGetExchangeRates(load_seconds=60)
    rates = _MODULE.StartupExchangeRates(source)
    rates.start_loading()

    result, elapsed = await _elapsed(rates.execute(cached=True))

    assert result == EMPTY
    assert elapsed < 1
    assert source.load_cancelled is True


@pytest.mark.asyncio
async def test_a_load_cut_short_keeps_the_prices_that_arrived(monkeypatch):
    monkeypatch.setattr(_MODULE.StartupExchangeRates, "LOAD_TIMEOUT", 0.05)

    async def metal_price(commodity, timeout):
        if commodity != CommodityType.GOLD:
            await asyncio.sleep(60)
        return CommodityExchangeRate(WeightUnit.TROY_OUNCE, "EUR", Dezimal(4000))

    fiat = AsyncMock()
    fiat.get_matrix.return_value = {"EUR": {"USD": Dezimal("1.1")}}
    storage = AsyncMock()
    storage.get.return_value = None
    storage.get_last_saved.return_value = None
    rates = _MODULE.StartupExchangeRates(
        GetExchangeRatesImpl(
            fiat,
            MagicMock(),
            MagicMock(get_price=metal_price),
            storage,
            AsyncMock(),
            job_scheduler=_DEFERRED._pyodide_job_scheduler,
        )
    )
    rates.start_loading()

    result, elapsed = await _elapsed(rates.execute(cached=True))

    assert elapsed < 1
    assert set(result["EUR"]) == {"USD", "XAU"}
    storage.save.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_failed_load_does_not_break_the_requests():
    rates = _MODULE.StartupExchangeRates(
        FakeGetExchangeRates(error=RuntimeError("offline"))
    )
    rates.start_loading()

    assert await rates.execute(cached=True) == EMPTY


@pytest.mark.asyncio
async def test_fresh_rates_are_asked_as_usual():
    source = FakeGetExchangeRates()
    rates = _MODULE.StartupExchangeRates(source)

    assert await rates.execute() == RATES
    assert source.calls == [(False, False)]
