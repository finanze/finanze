from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from domain.dezimal import Dezimal

# ISO 4217 minor units of the currencies that do not use two decimals
_MINOR_UNITS = {
    "BIF": 0,
    "CLP": 0,
    "DJF": 0,
    "GNF": 0,
    "ISK": 0,
    "JPY": 0,
    "KMF": 0,
    "KRW": 0,
    "PYG": 0,
    "RWF": 0,
    "UGX": 0,
    "UYI": 0,
    "VND": 0,
    "VUV": 0,
    "XAF": 0,
    "XOF": 0,
    "XPF": 0,
    "BHD": 3,
    "IQD": 3,
    "JOD": 3,
    "KWD": 3,
    "LYD": 3,
    "OMR": 3,
    "TND": 3,
    "CLF": 4,
    "UYW": 4,
}

# the hundredths some listings are quoted in
_HUNDREDTHS = {"GBX": "GBP", "ZAC": "ZAR", "ILA": "ILS"}

# a share or unit can be split this finely
SHARE_DECIMALS = 6
# and a coin this finely, when the amount is worked out from what was paid
CRYPTO_DECIMALS = 8


def currency_precision(currency: Optional[str]) -> int:
    """The decimals amounts of ``currency`` are kept with."""
    return _MINOR_UNITS.get((currency or "").strip().upper(), 2)


def in_main_units(
    amount: Optional[Dezimal], currency: str
) -> tuple[Optional[Dezimal], str]:
    """``amount`` and its currency as providers label them, out of pence and the
    like. London is quoted in both, and only the case tells GBp from GBP."""
    label = currency.strip()
    main = "GBP" if label == "GBp" else _HUNDREDTHS.get(label.upper())
    if main is None:
        return amount, label.upper()
    return None if amount is None else amount / Dezimal(100), main


def round_money(value: Dezimal, currency: Optional[str]) -> Dezimal:
    """``value`` as an amount of ``currency``: to its minor unit, halves up."""
    exponent = Decimal(1).scaleb(-currency_precision(currency))
    return Dezimal(value.val.quantize(exponent, rounding=ROUND_HALF_UP))


def round_shares(value: Dezimal, decimals: int = SHARE_DECIMALS) -> Dezimal:
    exponent = Decimal(1).scaleb(-decimals)
    return Dezimal(value.val.quantize(exponent, rounding=ROUND_HALF_UP))
