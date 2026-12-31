from dataclasses import dataclass as plain_dataclass
from dataclasses import field
from datetime import date
from enum import Enum
from typing import Optional

from pydantic.dataclasses import dataclass

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.global_position import InstallmentFrequency


class AmortizationType(str, Enum):
    """What stays the same in every installment: all of it, or only its principal.
    When it is interest only, the principal is paid with the last one."""

    CONSTANT_INSTALLMENT = "CONSTANT_INSTALLMENT"
    CONSTANT_PRINCIPAL = "CONSTANT_PRINCIPAL"
    INTEREST_ONLY = "INTEREST_ONLY"


class RepaymentEffect(str, Enum):
    TERM = "TERM"
    INSTALLMENT = "INSTALLMENT"


@dataclass
class LoanRepayment:
    """Money given back ahead of time, once or with a frequency. It either makes
    the loan end sooner with the same installment, or lowers the installment. An
    interest-only loan just pays fewer interests with both."""

    amount: Dezimal
    date: date
    frequency: Optional[FlowFrequency] = None
    until: Optional[date] = None
    effect: RepaymentEffect = RepaymentEffect.TERM


@dataclass
class LoanRateChange:
    date: date
    interest_rate: Dezimal


@dataclass
class LoanSimulationParams:
    """A loan from one period before its first installment. Its length comes from
    the number of installments or, if it is constant, from what is paid in each one.
    The first installments may be interest only, and they count as part of the
    length. Rates are yearly fractions, and the fee is a fraction of what is repaid
    ahead of time. Each scenario is another set of repayments for the same loan, and
    the returns are the ones that money could get instead, after taxes."""

    principal: Dezimal
    interest_rate: Dezimal
    first_installment: date
    installments: Optional[int] = None
    installment: Optional[Dezimal] = None
    frequency: InstallmentFrequency = InstallmentFrequency.MONTHLY
    amortization: AmortizationType = AmortizationType.CONSTANT_INSTALLMENT
    interest_only_installments: int = 0
    rate_changes: list[LoanRateChange] = field(default_factory=list)
    repayment_fee_rate: Dezimal = Dezimal(0)
    scenarios: list[list[LoanRepayment]] = field(default_factory=list)
    returns: list[Dezimal] = field(default_factory=list)
    with_periods: bool = True


@plain_dataclass
class LoanPeriod:
    """An installment, with what was repaid since the previous one. The
    outstanding amount is what is left after both."""

    date: date
    interests: Dezimal
    principal: Dezimal
    repaid: Dezimal
    fee: Dezimal
    outstanding: Dezimal


@plain_dataclass
class LoanSchedule:
    """The first and last installments are the usual ones at each end, as the
    one that settles the loan may differ. The total is everything that is paid."""

    installments: int
    end: date
    first_installment: Dezimal
    last_installment: Dezimal
    interests: Dezimal
    total: Dezimal
    periods: Optional[list[LoanPeriod]]


@plain_dataclass
class LoanScenario(LoanSchedule):
    """The savings are the interests that are no longer paid, less the fees. The
    installment after is the first one that pays principal since the last repayment,
    or zero if nothing is left to pay, and the drop is how much lower it is than
    without repaying.

    The advantages are how much more money there would be, when the loan was
    going to end, than keeping the loan as it was and investing the repayments
    at each of the asked returns. What is no longer paid is invested too. The
    break-even return is the one that leaves both the same: repaying is better
    below it, and never if it is zero."""

    repaid: Dezimal
    fees: Dezimal
    savings: Dezimal
    installments_saved: int
    installment_after: Dezimal
    installment_drop: Dezimal
    break_even_return: Optional[Dezimal]
    advantages: list[Dezimal]


@plain_dataclass
class LoanSimulation:
    start: date
    loan: LoanSchedule
    scenarios: list[LoanScenario]
