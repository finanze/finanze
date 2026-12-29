"""What the clients share to tell what an instrument holds as the app names it."""

from typing import Callable, Iterable, Optional

from domain.dezimal import Dezimal
from domain.instrument_exposure import (
    HUNDRED,
    ExposureSource,
    InstrumentComposition,
    Sector,
    region_of,
)

_SECTORS = {sector.value: sector for sector in Sector}


def add_up(weights: Iterable[tuple[str, Dezimal]], code_of: Callable) -> dict:
    """The weights by the code of the app, without the names that have none."""
    by_code = {}
    for name, weight in weights:
        code = code_of(name)
        if code is not None:
            by_code[code] = by_code.get(code, Dezimal(0)) + weight
    return by_code


def company_composition(
    source: ExposureSource, country: Optional[str], sector: Optional[str]
) -> Optional[InstrumentComposition]:
    """Of a single company, by the ISO code of its country and the code of its
    sector. None when neither is known."""
    region = region_of(country)
    known_sector = _SECTORS.get(sector)
    if region is None and known_sector is None:
        return None
    return InstrumentComposition(
        source=source,
        regions={region: HUNDRED} if region else {},
        sectors={known_sector: HUNDRED} if known_sector else {},
    )
