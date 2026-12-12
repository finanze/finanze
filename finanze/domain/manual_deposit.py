from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.transactions import TxType
from pydantic.dataclasses import dataclass

# refs of the transactions the app records for a hand-entered deposit
DEPOSIT_TX_REF_PREFIX = "manual-deposit-"

# payouts are booked when they reach the account, often after maturity
DEPOSIT_PAYOUT_GRACE_DAYS = 31

_DAYS_IN_YEAR = Dezimal(365)


@dataclass(frozen=True)
class DepositTerms:
    key: str
    source: str
    creation: date
    maturity: date
    amount: Dezimal
    interest_rate: Dezimal

    def expected_interest(self) -> Dezimal:
        return contractual_interest(
            self.amount, self.interest_rate, self.creation, self.maturity
        )


def contractual_interest(
    amount: Dezimal, interest_rate: Dezimal, start: date, end: date
) -> Dezimal:
    days = (end - start).days
    if days <= 0:
        return Dezimal(0)
    return amount * interest_rate * Dezimal(days) / _DAYS_IN_YEAR


def match_deposit(
    candidates: list[DepositTerms],
    tx_type: TxType,
    day: date,
    amount: Dezimal,
    source: str,
) -> Optional[DepositTerms]:
    """Picks the deposit a leg belongs to among one entity's deposits in its
    currency.

    Days are local. The investment lands on the creation day, payouts anywhere
    from creation until a grace period after maturity. Amounts, and for interest
    the contractual yield, tell apart deposits sharing those days; a deposit of
    the leg's own source wins over another one's.
    """
    if tx_type == TxType.INVESTMENT:
        eligible = [terms for terms in candidates if terms.creation == day]
    elif tx_type in (TxType.REPAYMENT, TxType.INTEREST):
        eligible = [
            terms
            for terms in candidates
            if terms.creation
            <= day
            <= terms.maturity + timedelta(days=DEPOSIT_PAYOUT_GRACE_DAYS)
        ]
    else:
        return None
    if not eligible:
        return None

    def rank(terms: DepositTerms) -> tuple:
        if tx_type == TxType.INTEREST:
            expected = terms.expected_interest()
            fit = abs(amount - expected) / max(expected, Dezimal("0.01"))
        else:
            fit = Dezimal(0) if amount == terms.amount else Dezimal(1)
        matured = day >= terms.maturity
        distance = abs((day - terms.maturity).days)
        return terms.source != source, fit, not matured, distance

    return min(eligible, key=rank)


@dataclass
class SettleManualDepositRequest:
    entity_id: UUID
    entry_id: UUID
    payout_date: date
    interests: Dezimal
    retentions: Dezimal = Dezimal(0)
    create_investment_tx: bool = True


@dataclass
class ManualDepositTransactionsRequest:
    entity_id: UUID
    entry_id: UUID
