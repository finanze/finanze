"""The codes an instrument is known by everywhere: an ISIN, or the number the
Spanish supervisor gives to a pension plan, which has no ISIN."""

import re
from typing import Optional

_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_PENSION_PLAN = re.compile(r"N[0-9]{4,5}")


def is_isin(value: str) -> bool:
    """Whether its last character is the check digit of the others."""
    if not _ISIN.fullmatch(value):
        return False
    digits = "".join(str(int(char, 36)) for char in value)
    total = 0
    for position, digit in enumerate(reversed(digits)):
        number = int(digit) * (1 + position % 2)
        total += number // 10 + number % 10
    return total % 10 == 0


def instrument_code(value: Optional[str]) -> Optional[str]:
    """``value`` as the code of an instrument, None when it is something else,
    like a ticker or a made up code."""
    code = (value or "").strip().upper()
    if is_isin(code) or _PENSION_PLAN.fullmatch(code):
        return code
    return None
