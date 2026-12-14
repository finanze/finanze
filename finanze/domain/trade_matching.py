"""Which waiting trades a change in a holding's quantity accounts for.

A trade is booked when a snapshot shows the position move its way. When
several trades wait, the move may be explained by only some of them (a trade
recorded late, an older one remembered afterwards). The gains timeline and
the checks run before saving a trade use this same choice, so what the checks
accept is what the timeline books.
"""

from dataclasses import dataclass
from datetime import date
from itertools import combinations
from typing import Optional

from domain.dezimal import Dezimal
from domain.transactions import TxType

QUANTITY_MATCH_TOLERANCE = Dezimal("0.02")
# beyond this many waiting trades, only the quick choice below is tried
EXACT_SEARCH_LIMIT = 12


@dataclass(frozen=True)
class PendingLeg:
    # signed: positive adds to the position, negative takes from it
    quantity: Dezimal
    day: date
    kind: TxType
    # the cash it moved, to tell apart legs of the same size
    cash: Optional[Dezimal] = None


def _explains(total: Dezimal, remaining: Dezimal) -> bool:
    return abs(total - remaining) <= QUANTITY_MATCH_TOLERANCE * (
        abs(remaining) + Dezimal(1)
    )


def exact_legs(legs: list[PendingLeg], remaining: Dezimal) -> Optional[set[int]]:
    """The legs adding up to the move. The fewest legs win, then the oldest:
    of two equal trades, the earlier one is the one the move reflects."""
    if (
        not legs
        or len(legs) > EXACT_SEARCH_LIMIT
        or abs(remaining) <= QUANTITY_MATCH_TOLERANCE
    ):
        return None
    for size in range(1, len(legs) + 1):
        best: Optional[tuple[tuple[date, ...], tuple[int, ...]]] = None
        for combo in combinations(range(len(legs)), size):
            total = sum((legs[index].quantity for index in combo), Dezimal(0))
            if not _explains(total, remaining):
                continue
            key = tuple(sorted(legs[index].day for index in combo))
            if best is None or key < best[0]:
                best = (key, combo)
        if best is not None:
            return set(best[1])
    return None


def greedy_legs(legs: list[PendingLeg], remaining: Dezimal) -> tuple[set[int], Dezimal]:
    """Settlement does not follow trade order, so the largest legs are matched
    against the move first, each only once the move is large enough and goes
    its way. Equal trades that cannot both fit are left for later."""
    selected: set[int] = set()
    for index in sorted(
        range(len(legs)), key=lambda index: abs(legs[index].quantity), reverse=True
    ):
        leg = legs[index]
        quantity = leg.quantity
        tolerance = QUANTITY_MATCH_TOLERANCE * abs(quantity)
        if leg.kind in (TxType.BUY, TxType.SELL) and any(
            other_index != index
            and other_index not in selected
            and other.kind == leg.kind
            and abs(other.quantity - quantity) <= tolerance
            and other.cash != leg.cash
            and abs(remaining) + tolerance < abs(quantity) + abs(other.quantity)
            for other_index, other in enumerate(legs)
        ):
            continue
        if quantity >= 0:
            if quantity > remaining + tolerance:
                continue
        elif quantity < remaining - tolerance:
            continue
        remaining -= quantity
        selected.add(index)
    return selected, remaining


def match_legs(
    legs: list[PendingLeg], remaining: Dezimal, exact: bool = True
) -> tuple[set[int], Dezimal]:
    """The legs the move of ``remaining`` accounts for, and what it leaves
    unexplained. With ``exact``, legs adding up to the move are preferred to
    the quick choice."""
    exact = exact_legs(legs, remaining) if exact else None
    if exact is not None:
        return exact, remaining - sum(
            (legs[index].quantity for index in exact), Dezimal(0)
        )
    return greedy_legs(legs, remaining)
