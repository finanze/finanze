import datetime as dt
from dataclasses import field
from enum import Enum
from typing import Optional

from pydantic.dataclasses import dataclass

from domain.dezimal import Dezimal
from domain.money import round_money


@dataclass
class ManualPurchase:
    """A purchase that explains some of the shares of a manual holding."""

    date: dt.date
    shares: Dezimal
    price: Dezimal
    fees: Dezimal = Dezimal(0)
    # what was paid, when it was typed rather than shares times price
    amount: Optional[Dezimal] = None
    # received without paying for it (staking, airdrops): the price only tells
    # what it was worth that day
    received: bool = False

    def amount_in(self, currency: Optional[str]) -> Dezimal:
        """What the shares cost, as an amount of ``currency``."""
        if self.received:
            return Dezimal(0)
        paid = self.amount if self.amount is not None else self.shares * self.price
        return round_money(paid, currency)


class ShareChangeKind(str, Enum):
    # the shares were bought or sold
    TRADE = "TRADE"
    # the previous count was wrong, nothing was traded
    CORRECTION = "CORRECTION"
    # more units came in without paying for them (staking, airdrops)
    REWARD = "REWARD"


@dataclass
class ManualShareChange:
    """What a new share count on an existing manual holding means."""

    kind: ShareChangeKind
    date: Optional[dt.date] = None
    price: Optional[Dezimal] = None
    fees: Dezimal = Dezimal(0)


class AmountChangeKind(str, Enum):
    # more capital was put in
    CONTRIBUTION = "CONTRIBUTION"
    # the previous amount was wrong, nothing was paid
    CORRECTION = "CORRECTION"


@dataclass
class ManualAmountChange:
    """What a larger amount on an alternative investment already saved means."""

    kind: AmountChangeKind
    # the day the capital was put in, today without one
    date: Optional[dt.date] = None


@dataclass
class ManualEntryOptions:
    """Per entry choices sent along with a manual position save."""

    # record the transactions this entry implies (investment, purchases...)
    create_transactions: bool = True
    # purchases explaining the shares of a holding added by this save
    purchases: list[ManualPurchase] = field(default_factory=list)
    # how to read a change in the share count of an existing holding
    share_change: Optional[ManualShareChange] = None
    # how to read a larger amount of an existing alternative investment
    amount_change: Optional[ManualAmountChange] = None
