import logging
from typing import Any, Awaitable, Callable, Optional

from application.ports.instrument_exposure_provider import InstrumentExposureProvider
from domain.instrument_exposure import (
    ExposureLookup,
    InstrumentComposition,
    InstrumentKind,
    RegisteredInstrument,
    tells_all,
)

_Source = Callable[[str], Awaitable[Optional[InstrumentComposition]]]


class InstrumentExposureAdapter(InstrumentExposureProvider):
    """Asks for each kind of instrument the sources that know it, the most
    reliable first, until one of them tells it all."""

    def __init__(
        self,
        stock_profiles: Any,
        yahoo: Any,
        etf_list: Any,
        finect: Any,
        extraetf: Any,
        # the app of some systems is built without it
        ft: Any = None,
    ):
        self._stock_profiles = stock_profiles
        self._yahoo = yahoo
        self._etf_list = etf_list
        self._finect = finect
        self._extraetf = extraetf
        self._ft = ft
        self._log = logging.getLogger(__name__)

    def _sources(self, kind: InstrumentKind) -> list[tuple[str, _Source]]:
        finect = (
            "Finect",
            lambda code: self._finect.get_composition(code, kind),
        )
        if kind == InstrumentKind.STOCK:
            return [
                ("stock profiles", self._stock_profiles.get_composition),
                ("Yahoo", self._yahoo.get_composition),
            ]
        if kind == InstrumentKind.ETF:
            return [
                ("ETF list", self._etf_list.get_composition),
                finect,
                ("extraETF", self._extraetf.get_composition),
            ]
        if kind == InstrumentKind.PENSION_FUND or self._ft is None:
            return [finect]
        return [finect, ("FT", self._ft.get_composition)]

    async def lookup(self, instrument: RegisteredInstrument) -> ExposureLookup:
        code = instrument.code
        if code is None:
            return ExposureLookup([])
        found = []
        failed = False
        for name, ask in self._sources(instrument.kind):
            try:
                composition = await ask(code)
            except Exception as e:
                self._log.warning(
                    "%s could not tell what %s holds: %s", name, code, type(e).__name__
                )
                failed = True
                continue
            if composition is None:
                continue
            found.append(composition)
            if tells_all(found):
                return ExposureLookup(found)
        return ExposureLookup(found, answered=not failed)
