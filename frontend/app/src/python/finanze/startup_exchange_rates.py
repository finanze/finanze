import asyncio
import logging

from domain.exchange_rate import ExchangeRates
from domain.use_cases.get_exchange_rates import GetExchangeRates


class StartupExchangeRates(GetExchangeRates):
    """Loads the rates in the background when the app starts: the login must not
    wait for the network, and the rates saved from the last run are used until
    the fresh ones arrive."""

    LOAD_TIMEOUT = 30
    # Only without saved rates: the amounts in other currencies need some
    MAX_WAIT = 5

    def __init__(self, get_exchange_rates: GetExchangeRates):
        self._get_exchange_rates = get_exchange_rates
        self._load_task: asyncio.Task | None = None
        self._wait_until = 0.0
        self._log = logging.getLogger(__name__)

    def start_loading(self):
        self._wait_until = asyncio.get_running_loop().time() + self.MAX_WAIT
        self._load_task = asyncio.create_task(self._load())

    async def _load(self):
        try:
            async with asyncio.timeout(self.LOAD_TIMEOUT):
                await self._get_exchange_rates.execute(initial_load=True)
        except Exception:
            self._log.exception("Failed initial exchange rates load")

    async def execute(
        self, initial_load: bool = False, cached: bool = False
    ) -> ExchangeRates:
        if cached:
            await self._wait_for_first_rates()
        return await self._get_exchange_rates.execute(
            initial_load=initial_load, cached=cached
        )

    async def _wait_for_first_rates(self):
        if self._load_task is None or await self._has_rates():
            return
        remaining = self._wait_until - asyncio.get_running_loop().time()
        if remaining > 0:
            await asyncio.wait({self._load_task}, timeout=remaining)

    async def _has_rates(self) -> bool:
        rates = await self._get_exchange_rates.execute(cached=True)
        return any(rates.values())
