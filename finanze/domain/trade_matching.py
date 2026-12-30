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
from domain.global_position import ProductType
from domain.transactions import HOLDING_TRADE_TX_TYPES, TxType

QUANTITY_MATCH_TOLERANCE = Dezimal("0.02")
# units added to a quantity before taking the tolerance of it, so that small
# moves have some room for rounding. Shares are worth little each; a coin may be
# worth tens of thousands, so there the room is only that of the last decimals
SHARE_SLACK = Dezimal(1)
CRYPTO_SLACK = Dezimal("0.000001")
# below these many units nothing is left of a holding or of one of its lots
SHARE_DUST = Dezimal("0.000001")
CRYPTO_DUST = Dezimal("0.000000001")
# how close trades have to add up to a move for each to be shown on its own day,
# instead of waiting for the save that confirms them
DATED_MATCH_TOLERANCE = Dezimal("0.001")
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


def quantity_slack(product_type: ProductType) -> Dezimal:
    return CRYPTO_SLACK if product_type == ProductType.CRYPTO else SHARE_SLACK


def quantity_dust(product_type: ProductType) -> Dezimal:
    return CRYPTO_DUST if product_type == ProductType.CRYPTO else SHARE_DUST


def quantity_tolerance(quantity: Dezimal, slack: Dezimal = SHARE_SLACK) -> Dezimal:
    """How far from ``quantity`` another one can be and still be the same."""
    return QUANTITY_MATCH_TOLERANCE * (abs(quantity) + slack)


def exact_legs(
    legs: list[PendingLeg], remaining: Dezimal, slack: Dezimal = SHARE_SLACK
) -> Optional[set[int]]:
    """The legs adding up to the move. The fewest legs win, then the oldest:
    of two equal trades, the earlier one is the one the move reflects."""
    if (
        not legs
        or len(legs) > EXACT_SEARCH_LIMIT
        or abs(remaining) <= quantity_tolerance(Dezimal(0), slack)
    ):
        return None
    for size in range(1, len(legs) + 1):
        best: Optional[tuple[tuple[date, ...], tuple[int, ...]]] = None
        for combo in combinations(range(len(legs)), size):
            total = sum((legs[index].quantity for index in combo), Dezimal(0))
            if abs(total - remaining) > quantity_tolerance(remaining, slack):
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
        if leg.kind in HOLDING_TRADE_TX_TYPES and any(
            other_index != index
            and other_index not in selected
            and other.kind in HOLDING_TRADE_TX_TYPES
            and (other.quantity > 0) == (quantity > 0)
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
    legs: list[PendingLeg],
    remaining: Dezimal,
    exact: bool = True,
    slack: Dezimal = SHARE_SLACK,
) -> tuple[set[int], Dezimal]:
    """The legs the move of ``remaining`` accounts for, and what it leaves
    unexplained. With ``exact``, legs adding up to the move are preferred to
    the quick choice."""
    chosen = exact_legs(legs, remaining, slack) if exact else None
    if chosen is not None:
        return chosen, remaining - sum(
            (legs[index].quantity for index in chosen), Dezimal(0)
        )
    return greedy_legs(legs, remaining)


def dated_legs(quantities: list[Dezimal], late: int, move: Dezimal) -> slice:
    """Which of the trades around two saves, oldest first, add up to how much
    the holding moved from one to the other. The ``late`` first ones were made
    by the time of the earlier save, which may not show them yet: they only
    count when the ones after it do not add up without them. The last ones may
    be left out, as the later save may not show them either.

    None is told when nothing moved: trades that cancel out may as well be
    still settling."""
    if move == 0:
        return slice(0, 0)
    room = DATED_MATCH_TOLERANCE * abs(move)
    for start in range(late, -1, -1):
        total = sum(quantities[start:], Dezimal(0))
        for end in range(len(quantities), start, -1):
            if abs(total - move) <= room:
                return slice(start, end)
            total -= quantities[end - 1]
    return slice(0, 0)
