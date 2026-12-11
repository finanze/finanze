import datetime as dt
from dataclasses import field
from enum import Enum
from typing import Optional

from pydantic.dataclasses import dataclass

from domain.dezimal import Dezimal


@dataclass
class ManualPurchase:
    """A purchase that explains some of the shares of a manual holding."""

    date: dt.date
    shares: Dezimal
    price: Dezimal
    fees: Dezimal = Dezimal(0)

    @property
    def amount(self) -> Dezimal:
        return self.shares * self.price


class ShareChangeKind(str, Enum):
    # the shares were bought or sold
    TRADE = "TRADE"
    # the previous count was wrong, nothing was traded
    CORRECTION = "CORRECTION"


@dataclass
class ManualShareChange:
    """What a new share count on an existing manual holding means."""

    kind: ShareChangeKind
    date: Optional[dt.date] = None
    price: Optional[Dezimal] = None
    fees: Dezimal = Dezimal(0)


@dataclass
class ManualEntryOptions:
    """Per entry choices sent along with a manual position save."""

    # record the transactions this entry implies (investment, purchases...)
    create_transactions: bool = True
    # purchases explaining the shares of a holding added by this save
    purchases: list[ManualPurchase] = field(default_factory=list)
    # how to read a change in the share count of an existing holding
    share_change: Optional[ManualShareChange] = None
