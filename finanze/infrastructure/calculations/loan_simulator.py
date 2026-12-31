from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Optional

from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.loan_simulator_port import LoanSimulatorPort
from dateutil.relativedelta import relativedelta
from domain.dezimal import Dezimal
from domain.earnings_expenses import PAYMENTS_PER_YEAR
from domain.exception.exceptions import CalculationInputError
from domain.loan_simulation import (
    AmortizationType,
    LoanPeriod,
    LoanRepayment,
    LoanScenario,
    LoanSchedule,
    LoanSimulation,
    LoanSimulationParams,
    RepaymentEffect,
)

ZERO = Decimal(0)
ONE = Decimal(1)
CENT = Decimal("0.01")
MAX_YEARS = 50
MAX_SCENARIOS = 100
MAX_RETURNS = 100
MAX_BREAK_EVEN = Decimal(100)
BREAK_EVEN_PRECISION = Decimal("0.000001")


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _date_at(first: date, payments_per_year: int, position: int) -> date:
    """Always counted from the first date, so that a day 31 is not lost after a
    shorter month."""
    if payments_per_year == 365:
        return first + relativedelta(days=position)
    if payments_per_year in (52, 26):
        return first + relativedelta(weeks=position * 52 // payments_per_year)
    if payments_per_year == 24:
        return first + relativedelta(months=position // 2, days=15 * (position % 2))
    return first + relativedelta(months=position * 12 // payments_per_year)


def _repayment_dates(repayment: LoanRepayment, end: date) -> Iterator[date]:
    if repayment.frequency is None:
        yield repayment.date
        return
    last = min(end, repayment.until) if repayment.until else end
    payments_per_year = PAYMENTS_PER_YEAR[repayment.frequency]
    position = 0
    while (day := _date_at(repayment.date, payments_per_year, position)) <= last:
        yield day
        position += 1


def _installments_to_pay(debt: Decimal, rate: Decimal, installment: Decimal) -> int:
    if rate == ZERO:
        needed = debt / installment
    else:
        needed = -(ONE - debt * rate / installment).ln() / (ONE + rate).ln()
    return max(1, int(needed.to_integral_value(rounding=ROUND_CEILING)))


class _Terms:
    """The loan that every scenario shares, with the dates it has when nothing is
    repaid ahead of time."""

    def __init__(self, params: LoanSimulationParams, calculator: LoanCalculatorPort):
        self._calculator = calculator
        self._payments_per_year = params.frequency.payments_per_year
        self.is_interest_only = params.amortization == AmortizationType.INTEREST_ONLY
        self.has_constant_principal = (
            params.amortization == AmortizationType.CONSTANT_PRINCIPAL
        )
        self.interest_only = params.interest_only_installments
        self.principal = params.principal.val
        self.fee_rate = params.repayment_fee_rate.val
        self.rate = self._period_rate(params.interest_rate)
        self.rate_changes = [
            (change.date, self._period_rate(change.interest_rate))
            for change in sorted(params.rate_changes, key=lambda change: change.date)
        ]

        max_installments = MAX_YEARS * self._payments_per_year
        if params.installments is not None:
            self.installments = params.installments
            if not 0 < self.installments <= max_installments:
                raise CalculationInputError(
                    f"the loan must last between one installment and {MAX_YEARS} years"
                )
            if self.is_interest_only:
                self.interest_only = self.installments - 1
            if self.interest_only >= self.installments:
                raise CalculationInputError(
                    "the interest-only installments must be fewer than the total"
                )
            self.constant = self.constant_for(
                self.principal, self.rate, self.installments - self.interest_only
            )
        else:
            self.constant = _cents(params.installment.val)
            if self.constant <= self.principal * self.rate:
                raise CalculationInputError(
                    "the installment does not cover the interests"
                )
            self.installments = self.interest_only + _installments_to_pay(
                self.principal, self.rate, self.constant
            )
            if self.installments > max_installments:
                raise CalculationInputError(
                    f"with that installment the loan lasts more than {MAX_YEARS} years"
                )

        self.dates = [
            _date_at(params.first_installment, self._payments_per_year, position)
            for position in range(-1, self.installments)
        ]

    @property
    def start(self) -> date:
        return self.dates[0]

    @property
    def end(self) -> date:
        return self.dates[-1]

    def constant_for(self, debt: Decimal, rate: Decimal, left: int) -> Decimal:
        """The part that is the same in every installment that pays principal."""
        if self.has_constant_principal:
            return _cents(debt / left)
        return _cents(
            self._calculator.installment(Dezimal(debt), Dezimal(rate), left).val
        )

    def _period_rate(self, annual_rate: Dezimal) -> Decimal:
        return annual_rate.val / self._payments_per_year


class _Run:
    """Pays the loan installment by installment with a set of repayments."""

    def __init__(self, terms: _Terms, repayments: list[LoanRepayment]):
        self._terms = terms
        self._debt = terms.principal
        self._rate = terms.rate
        self._left = terms.installments
        self._interest_only_left = terms.interest_only
        self._constant = terms.constant
        # Interests since the last installment, and the share of the period to come
        self._accrued, self._share = ZERO, ONE
        self._repaid = self._fee = ZERO

        self.installments = 0
        self.interests = self.repaid = self.fees = ZERO
        self.periods: list[LoanPeriod] = []
        self.payments: list[Decimal] = []
        # What is due in each period, even if there is less than that left to pay
        self.usual: list[Decimal] = []
        # What was repaid in each period with its fee, and how much of that money
        # was given for the whole period
        self.repayments: list[tuple[Decimal, Decimal]] = []

        changes = iter([*terms.rate_changes, (date.max, ZERO)])
        self._changes, self._next_change = changes, next(changes)
        self._pay(self._in_order(repayments))

    @property
    def _amortizing_left(self) -> int:
        return self._left - self._interest_only_left

    def _in_order(
        self, repayments: list[LoanRepayment]
    ) -> list[tuple[date, LoanRepayment]]:
        days = [
            (day, repayment)
            for repayment in repayments
            for day in _repayment_dates(repayment, self._terms.end)
        ]
        return sorted(days, key=lambda item: item[0], reverse=True)

    def _pay(self, pending: list[tuple[date, LoanRepayment]]) -> None:
        dates = self._terms.dates
        for since, day in zip(dates, dates[1:]):
            self._apply_rate_changes(since)
            self._repaid = self._fee = early = ZERO
            paid_on = day
            while self._debt and pending and pending[-1][0] < day:
                paid_on, repayment = pending.pop()
                share = Decimal((day - paid_on).days) / (day - since).days
                early += self._repay(repayment, share) * share

            if self._debt:
                paid_on = day
                interests, principal = self._pay_installment()
            else:
                interests, principal = _cents(self._accrued), ZERO
                self.usual.append(self._due(interests))

            while self._debt and pending and pending[-1][0] == day:
                self._repay(pending.pop()[1], ONE)

            self.interests += interests
            self.repaid += self._repaid
            self.fees += self._fee
            self.payments.append(interests + principal)
            self.repayments.append((self._repaid + self._fee, early))
            self.periods.append(
                LoanPeriod(
                    date=paid_on,
                    interests=Dezimal(interests),
                    principal=Dezimal(principal),
                    repaid=Dezimal(self._repaid),
                    fee=Dezimal(self._fee),
                    outstanding=Dezimal(self._debt),
                )
            )
            if not self._debt:
                return

    def _apply_rate_changes(self, since: date) -> None:
        changed = False
        while self._next_change[0] <= since:
            self._rate = self._next_change[1]
            self._next_change = next(self._changes)
            changed = True
        if changed and not self._terms.has_constant_principal:
            self._constant = self._terms.constant_for(
                self._debt, self._rate, self._amortizing_left
            )

    def _due(self, interests: Decimal) -> Decimal:
        if self._interest_only_left or self._terms.is_interest_only:
            return interests
        if self._terms.has_constant_principal:
            return self._constant + interests
        return self._constant

    def _pay_installment(self) -> tuple[Decimal, Decimal]:
        interests = _cents(self._accrued + self._debt * self._rate * self._share)
        due = self._due(interests)
        principal = due - interests
        if self._left == 1 or principal > self._debt:
            principal = self._debt
        self.usual.append(due)
        self._debt -= principal
        self._left -= 1
        self._interest_only_left = max(self._interest_only_left - 1, 0)
        self._accrued, self._share = ZERO, ONE
        self.installments += 1
        return interests, principal

    def _repay(self, repayment: LoanRepayment, share: Decimal) -> Decimal:
        self._accrued += self._debt * self._rate * (self._share - share)
        self._share = share
        amount = min(repayment.amount.val, self._debt)
        fee = _cents(amount * self._terms.fee_rate)
        self._debt -= amount
        self._repaid += amount
        self._fee += fee
        if self._debt:
            self._recalculate(repayment.effect)
        return amount + fee

    def _recalculate(self, effect: RepaymentEffect) -> None:
        debt, rate, left = self._debt, self._rate, self._amortizing_left
        if self._terms.has_constant_principal:
            rate = ZERO
        elif not self._interest_only_left:
            # The debt that would get to the next installment with the same interests
            interests = self._accrued + debt * rate * self._share
            debt = (debt + interests) / (ONE + rate)
        if effect == RepaymentEffect.INSTALLMENT:
            self._constant = self._terms.constant_for(debt, rate, left)
        elif self._constant > debt * rate:
            # The cents lost by rounding every installment do not need another one
            needed = _installments_to_pay(debt - CENT * left, rate, self._constant)
            self._left = self._interest_only_left + min(left, needed)


@dataclass
class _Flow:
    """The same money for some periods in a row. The early part is what was
    moved at the start of the period and not at its end."""

    amount: Decimal
    early: Decimal
    periods: int = 1


class _Difference:
    """What a scenario pays less than the loan as it was, period by period."""

    def __init__(self, loan: _Run, scenario: _Run, payments_per_year: int):
        self._growth_exponent = ONE / payments_per_year
        self._flows: list[_Flow] = []
        for position, payment in enumerate(loan.payments):
            early = ZERO
            if position < len(scenario.payments):
                repaid, early = scenario.repayments[position]
                payment = payment - scenario.payments[position] - repaid
            last = self._flows[-1] if self._flows else None
            if last and last.amount == payment and last.early == -early:
                last.periods += 1
            else:
                self._flows.append(_Flow(payment, -early))

    def value(self, annual_return: Decimal) -> Decimal:
        """How much more money there is at the end than investing the repayments,
        when what is no longer paid is invested too."""
        growth = (ONE + annual_return) ** self._growth_exponent
        rate = growth - ONE
        total = ZERO
        for flow in self._flows:
            amount = flow.amount + flow.early * rate
            if flow.periods == 1:
                total = total * growth + amount
            elif rate == ZERO:
                total += amount * flow.periods
            else:
                grown = growth**flow.periods
                total = total * grown + amount * (grown - ONE) / rate
        return total

    def break_even_return(self) -> Decimal:
        if self.value(ZERO) <= ZERO:
            return ZERO
        low, high = ZERO, Decimal("0.05")
        while self.value(high) > ZERO:
            if high >= MAX_BREAK_EVEN:
                return high
            low, high = high, high * 2
        while high - low > BREAK_EVEN_PRECISION:
            middle = (low + high) / 2
            if self.value(middle) > ZERO:
                low = middle
            else:
                high = middle
        return _rate((low + high) / 2)


def _rate(value: Decimal) -> Decimal:
    return value.quantize(BREAK_EVEN_PRECISION, rounding=ROUND_HALF_UP)


class LoanSimulator(LoanSimulatorPort):
    """
    Pays a loan and repeats it with the repayments of each scenario.

    - Installments are rounded to cents, and the last one settles what is left.
    - The interest-only installments go first, and the rest pay the whole principal.
      An interest-only loan is one where only the last installment pays it.
    - A repayment made between two installments saves interests from that day. The
      ones on the day of an installment come right after it.
    - A new rate applies from the first installment that starts to count on its
      date or later, and changes the installment, never the term. With constant
      principal only the interests change.
    - Lowering the installment spreads the debt over the installments that are
      left at that moment, so it keeps what earlier repayments shortened.
    """

    def __init__(self, loan_calculator: LoanCalculatorPort):
        self._loan_calculator = loan_calculator

    def simulate(self, params: LoanSimulationParams) -> LoanSimulation:
        self._validate(params)
        terms = _Terms(params, self._loan_calculator)
        for repayments in params.scenarios:
            for repayment in repayments:
                if repayment.date < terms.start:
                    raise CalculationInputError(
                        f"nothing can be repaid before the loan starts, on {terms.start}"
                    )

        loan = _Run(terms, [])
        return LoanSimulation(
            start=terms.start,
            loan=LoanSchedule(**self._schedule(loan, params)),
            scenarios=[
                self._scenario(loan, _Run(terms, repayments), params)
                for repayments in params.scenarios
            ],
        )

    @staticmethod
    def _validate(params: LoanSimulationParams) -> None:
        zero = Dezimal(0)
        if params.principal <= zero:
            raise CalculationInputError("the principal must be positive")
        if (params.installments is None) == (params.installment is None):
            raise CalculationInputError(
                "either the installments or the installment is needed, not both"
            )
        if (
            params.installment is not None
            and params.amortization != AmortizationType.CONSTANT_INSTALLMENT
        ):
            raise CalculationInputError(
                "only a constant installment tells how long the loan lasts"
            )
        if params.interest_only_installments < 0:
            raise CalculationInputError(
                "the interest-only installments cannot be negative"
            )
        rates = [params.interest_rate, params.repayment_fee_rate]
        if any(
            rate < zero
            for rate in [*rates, *(c.interest_rate for c in params.rate_changes)]
        ):
            raise CalculationInputError("rates cannot be negative")
        if any(value <= Dezimal(-1) for value in params.returns):
            raise CalculationInputError("a return cannot be -100% or lower")
        if len(params.scenarios) > MAX_SCENARIOS:
            raise CalculationInputError(f"no more than {MAX_SCENARIOS} scenarios")
        if len(params.returns) > MAX_RETURNS:
            raise CalculationInputError(f"no more than {MAX_RETURNS} returns")
        if any(
            repayment.amount <= zero
            for repayments in params.scenarios
            for repayment in repayments
        ):
            raise CalculationInputError("repayments must be positive")

    @staticmethod
    def _installment_after(
        loan: _Run, run: _Run, first: int
    ) -> tuple[Decimal, Decimal]:
        """The usual installment that follows the last repayment, not before the
        first one that counts, and how much lower it is than in the loan."""
        repaid = [i for i, (amount, _) in enumerate(run.repayments) if amount]
        with_debt_left = [i for i in repaid if run.periods[i].outstanding.val]
        if repaid and not with_debt_left:
            return ZERO, loan.usual[min(repaid[0] + 1, len(loan.usual) - 1)]
        position = max([first, *(i + 1 for i in with_debt_left)])
        position = min(position, len(run.usual) - 1)
        return run.usual[position], loan.usual[position] - run.usual[position]

    @staticmethod
    def _schedule(run: _Run, params: LoanSimulationParams) -> dict:
        return dict(
            installments=run.installments,
            end=run.periods[-1].date,
            first_installment=Dezimal(run.usual[0]),
            last_installment=Dezimal(run.usual[-1]),
            interests=Dezimal(run.interests),
            total=params.principal + Dezimal(run.interests + run.fees),
            periods=run.periods if params.with_periods else None,
        )

    def _scenario(
        self, loan: _Run, run: _Run, params: LoanSimulationParams
    ) -> LoanScenario:
        difference = _Difference(loan, run, params.frequency.payments_per_year)
        break_even: Optional[Dezimal] = None
        if run.repaid:
            break_even = Dezimal(difference.break_even_return())
        installment_after, installment_drop = self._installment_after(
            loan,
            run,
            first=0
            if params.amortization == AmortizationType.INTEREST_ONLY
            else params.interest_only_installments,
        )
        return LoanScenario(
            **self._schedule(run, params),
            repaid=Dezimal(run.repaid),
            fees=Dezimal(run.fees),
            savings=Dezimal(loan.interests - run.interests - run.fees),
            installments_saved=loan.installments - run.installments,
            installment_after=Dezimal(installment_after),
            installment_drop=Dezimal(installment_drop),
            break_even_return=break_even,
            advantages=[
                Dezimal(_cents(difference.value(annual_return.val)))
                for annual_return in params.returns
            ],
        )
