from dataclasses import dataclass, replace
from datetime import date
from typing import Iterable, Optional
from uuid import UUID

from dateutil.tz import tzlocal
from domain.dezimal import Dezimal
from domain.global_position import AlternativeDetail
from domain.manual_holdings import InvalidManualTrade, InvalidManualTradeReason
from domain.transactions import BaseInvestmentTx, TxType

_RETURN_TYPES = (TxType.REPAYMENT, TxType.SELL)


@dataclass
class AlternativeEdit:
    """An alternative investment kept by hand that is saved again."""

    before: AlternativeDetail
    # the day the capital it has now of more was put in. Without it, a new
    # amount is what the investment always cost
    contributed_on: Optional[date] = None
    # the day of the value that was told along with it
    valued_on: Optional[date] = None


def check_movement_day(
    entry: AlternativeDetail,
    day: date,
    today: date,
    earlier: Iterable[BaseInvestmentTx] = (),
) -> None:
    """Refuses a movement of an investment on a day when it could not happen.
    ``earlier`` are the ones it cannot come before."""
    start = entry.start.date()
    last = max((_day(tx) for tx in earlier), default=start)
    if day > today:
        raise InvalidManualTrade(InvalidManualTradeReason.IN_FUTURE, today)
    if day < start:
        raise InvalidManualTrade(InvalidManualTradeReason.BEFORE_PURCHASE, start)
    if day < last:
        raise InvalidManualTrade(InvalidManualTradeReason.BEFORE_LAST_MOVEMENT, last)


class CapitalHistory:
    """What an investment had cost, and how much of it was left to recover, at the
    end of each day."""

    def __init__(
        self, amount: Dezimal, currency: str, movements: list[BaseInvestmentTx]
    ):
        purchases = _purchases(movements)
        later = list(purchases)
        if _explain_cost(purchases, amount, currency):
            later.remove(min(purchases, key=_day))
        elif (
            any(tx.currency != currency for tx in purchases)
            or _total(purchases) > amount
        ):
            later = []
        # what nobody told when it was paid was there from the start
        self._paid = amount - _total(later)
        # those of a day stay as they were told
        self._moves = sorted(
            (
                (_day(tx), tx.amount if tx.type == TxType.INVESTMENT else -tx.amount)
                for tx in movements
                if tx in later or tx.type in _RETURN_TYPES
            ),
            key=lambda move: move[0],
        )

    def cost_on(self, day: date = date.max) -> Dezimal:
        put_in = (amount for moved_on, amount in self._moves if moved_on <= day)
        return self._paid + sum((a for a in put_in if a > 0), Dezimal(0))

    def pending_on(self, day: date = date.max) -> Dezimal:
        pending = self._paid
        for moved_on, amount in self._moves:
            if moved_on <= day:
                # a part can be sold for more than all of it cost
                pending = max(pending + amount, Dezimal(0))
        return pending


def followed_movements(
    movements: list[BaseInvestmentTx], edit: AlternativeEdit, entry: AlternativeDetail
) -> list[BaseInvestmentTx]:
    """The movements of an investment once its purchases say what its edit does. A
    purchase that already told something else than the investment is left as it
    is."""
    before = edit.before
    purchases = _purchases(movements)
    corrects = edit.contributed_on is None and _explain_cost(
        purchases, before.amount, before.currency
    )
    amounts = (
        _corrected_amounts(purchases, entry.amount - before.amount) if corrects else {}
    )

    followed = []
    for tx in movements:
        changes = {}
        if tx.type == TxType.INVESTMENT:
            if tx.name == before.name:
                changes["name"] = entry.name
            if _day(tx) == before.start.date() != entry.start.date():
                start = entry.start
                changes["date"] = (
                    start if start.tzinfo else start.replace(tzinfo=tzlocal())
                )
        if corrects and tx.currency == before.currency:
            changes["currency"] = entry.currency
        if tx.id in amounts:
            if amounts[tx.id] == 0 and len(purchases) > 1:
                continue
            changes["amount"] = amounts[tx.id]
        followed.append(replace(tx, **changes))
    return followed


def _corrected_amounts(
    purchases: list[BaseInvestmentTx], difference: Dezimal
) -> dict[UUID, Dezimal]:
    """What was told last is the most likely mistake, if it is large enough.
    Otherwise the last ones are left out until the cost is right."""
    latest_first = sorted(purchases, key=_day)[::-1]
    for tx in latest_first:
        if tx.amount + difference >= 0:
            return {tx.id: tx.amount + difference}
    amounts = {}
    for tx in latest_first:
        amounts[tx.id] = max(tx.amount + difference, Dezimal(0))
        difference += tx.amount - amounts[tx.id]
    return amounts


def _purchases(movements: list[BaseInvestmentTx]) -> list[BaseInvestmentTx]:
    return [tx for tx in movements if tx.type == TxType.INVESTMENT]


def _day(tx: BaseInvestmentTx) -> date:
    return tx.date.date()


def _total(txs: list[BaseInvestmentTx]) -> Dezimal:
    return sum((tx.amount for tx in txs), Dezimal(0))


def _explain_cost(
    purchases: list[BaseInvestmentTx], amount: Dezimal, currency: str
) -> bool:
    return (
        bool(purchases)
        and all(tx.currency == currency for tx in purchases)
        and _total(purchases) == amount
    )
