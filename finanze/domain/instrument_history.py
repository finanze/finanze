from dataclasses import dataclass as plain_dataclass, replace
from datetime import date
from fractions import Fraction
from statistics import median
from typing import Optional

from domain.dezimal import Dezimal
from pydantic.dataclasses import dataclass

# a split trades shares for others in small numbers: 10 for 1, 8 for 9
MAX_SPLIT_TERM = 20
_SPLIT_TERM_TOLERANCE = Fraction(1, 10_000)
_DIVIDEND_DECIMALS = 6
# dividends this close are the same one listed twice, unless it pays that often
_REPEATED_DIVIDEND_DAYS = 10
_REPEATED_DIVIDEND_TOLERANCE = Dezimal("0.02")
_USUAL_DIVIDEND_GAP_DAYS = 20


# plain because there is one for each day: checking its types takes seconds on a phone
@plain_dataclass
class InstrumentPricePoint:
    date: date
    price: Dezimal
    currency: str
    # the provider the price came from, when known
    source: Optional[str] = None


@dataclass
class InstrumentSplit:
    date: date
    ratio: Dezimal


def changes_share_count(ratio: Dezimal) -> bool:
    """Whether a split a provider reports gave shares. They also report spin-offs
    and rights issues as one, only to adjust old prices, with ratios such as
    1.0435 that no split has."""
    if ratio <= 0:
        return False
    exact = Fraction(str(ratio))
    exact = max(exact, 1 / exact)
    terms = exact.limit_denominator(MAX_SPLIT_TERM)
    return exact != 1 and abs(terms - exact) <= exact * _SPLIT_TERM_TOLERANCE


@dataclass
class InstrumentDividend:
    # shares held before this day are paid
    ex_date: date
    # for each share as they were that day, whatever splits came later
    amount: Dezimal
    currency: str
    pay_date: Optional[date] = None


@dataclass
class InstrumentDividends:
    dividends: list[InstrumentDividend]
    # the provider they came from and the listing it knows the instrument by
    source: Optional[str] = None
    symbol: Optional[str] = None


def dividends_as_paid(
    dividends: list[InstrumentDividend], splits: list[InstrumentSplit]
) -> list[InstrumentDividend]:
    """Undoes what a provider that gives everything in today's shares did to
    old dividends, with every split it reports, true or not, as it used all of
    them."""
    paid = []
    for dividend in dividends:
        amount = dividend.amount
        for split in splits:
            if split.date > dividend.ex_date and split.ratio > 0:
                amount *= split.ratio
        paid.append(replace(dividend, amount=round(amount, _DIVIDEND_DECIMALS)))
    return paid


def without_repeated(dividends: list[InstrumentDividend]) -> list[InstrumentDividend]:
    """Leaves out a dividend listed again a few days later, which happens when
    its date changes. Those of something that does pay that often stay."""
    dividends = sorted(dividends, key=lambda dividend: dividend.ex_date)
    gaps = [
        (later.ex_date - earlier.ex_date).days
        for earlier, later in zip(dividends, dividends[1:])
    ]
    if not gaps or median(gaps) < _USUAL_DIVIDEND_GAP_DAYS:
        return dividends
    kept = dividends[:1]
    for dividend in dividends[1:]:
        last = kept[-1]
        if (
            dividend.currency == last.currency
            and (dividend.ex_date - last.ex_date).days <= _REPEATED_DIVIDEND_DAYS
            and abs(dividend.amount - last.amount)
            <= last.amount * _REPEATED_DIVIDEND_TOLERANCE
        ):
            continue
        kept.append(dividend)
    return kept


@dataclass
class InstrumentHistoryQuery:
    instrument_key: str
    from_date: date
    to_date: date
    isin: Optional[str] = None
    ticker: Optional[str] = None
    name: Optional[str] = None
