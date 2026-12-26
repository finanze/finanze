from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from typing import Optional

from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.rental_calculator_port import RentalCalculatorPort
from dateutil.relativedelta import relativedelta
from domain.dezimal import Dezimal, sum_of
from domain.earnings_expenses import MONTHLY_MULTIPLIERS, PAYMENTS_PER_YEAR
from domain.exception.exceptions import CalculationInputError
from domain.exchange_rate import CurrencyConverter, ExchangeRates
from domain.global_position import InterestType
from domain.loan_calculator import LoanPayment, LoanPaymentsParams
from domain.payment_dates import payment_dates
from domain.rental_calculator import (
    RentalAnalysis,
    RentalFlow,
    RentalLoan,
    RentalParams,
    RentalPeriod,
    RentalProjection,
    RentalProjectionParams,
    RentalReturns,
    RentalTargets,
)

ZERO = Dezimal(0)
ONE = Dezimal(1)
MONTHS_PER_YEAR = 12
MAX_YEARS = 50


def _annual_ratio(monthly: Dezimal, total: Dezimal) -> Optional[Dezimal]:
    return monthly * MONTHS_PER_YEAR / total if total > ZERO else None


def _taxable_base(income: Dezimal, deductible: Dezimal) -> Dezimal:
    return max(income - deductible, ZERO)


def _growth_factor(rate: Optional[Dezimal], years: Dezimal | int) -> Dezimal:
    return (ONE + (rate or ZERO)) ** years


def _irr(flows: list[Dezimal]) -> Optional[Dezimal]:
    """Yearly rate that leaves yearly flows worth nothing today."""

    def present_value(rate: Dezimal) -> Dezimal:
        discount = ONE / (ONE + rate)
        value = ZERO
        for flow in reversed(flows):
            value = value * discount + flow
        return value

    low, high = Dezimal("-0.99"), Dezimal(10)
    if present_value(low) <= ZERO or present_value(high) >= ZERO:
        return None
    for _ in range(50):
        middle = (low + high) / 2
        if present_value(middle) > ZERO:
            low = middle
        else:
            high = middle
    return round((low + high) / 2, 10)


def _check_projection(projection: RentalProjectionParams):
    if not 1 <= projection.years <= MAX_YEARS:
        raise CalculationInputError(f"the years must be between 1 and {MAX_YEARS}")
    growths = (projection.rent_growth, projection.cost_growth, projection.value_growth)
    if any(growth is not None and growth <= -ONE for growth in growths):
        raise CalculationInputError("a yearly growth cannot be -100% or lower")


def _in_one_currency(params: RentalParams, rates: ExchangeRates) -> RentalParams:
    if not params.has_foreign_currency:
        return params
    converter = CurrencyConverter(rates)

    def convert(flow: RentalFlow, *fields: str) -> RentalFlow:
        amounts = {}
        for name in fields:
            amount = getattr(flow, name)
            if amount is None or amount == 0:
                continue
            amounts[name] = converter.convert(amount, flow.currency, params.currency)
            if amounts[name] is None:
                raise CalculationInputError(
                    f"no exchange rate from {flow.currency} to {params.currency}"
                )
        return replace(flow, currency=params.currency, **amounts)

    today = date.today()
    return replace(
        params,
        rents=[convert(f, "amount") for f in params.rents if f.is_active(today)],
        costs=[convert(f, "amount") for f in params.costs if f.is_active(today)],
        loans=[
            convert(
                loan,
                "amount",
                "loan_amount",
                "principal_outstanding",
                "installment_interests",
            )
            for loan in params.loans
        ],
    )


class RentalCalculator(RentalCalculatorPort):
    def __init__(self, loan_calculator: LoanCalculatorPort):
        self._loan_calculator = loan_calculator

    def analyze(self, params: RentalParams, rates: ExchangeRates) -> RentalAnalysis:
        today = date.today()
        settled = self._settle(params, rates, today)
        analysis = self._analyze(settled, today)
        if settled.projection:
            _check_projection(settled.projection)
            until = today + relativedelta(years=settled.projection.years)
            analysis.projection = self._projection(
                self._project(settled, today, until), analysis.own_capital
            )
        if params.target_coc is not None:
            analysis.targets = self._targets(params, rates, today)
        return analysis

    def project(
        self, params: RentalParams, rates: ExchangeRates, until: date
    ) -> list[RentalPeriod]:
        today = date.today()
        return self._project(self._settle(params, rates, today), today, until)

    def _settle(
        self, params: RentalParams, rates: ExchangeRates, today: date
    ) -> RentalParams:
        """The same params with every amount known and in one currency."""
        params = _in_one_currency(params, rates)
        expenses = params.purchase_expenses
        if params.purchase_expense_rate:
            expenses = [*expenses, params.purchase_price * params.purchase_expense_rate]
        return replace(
            params,
            purchase_expenses=expenses,
            purchase_expense_rate=None,
            loans=[
                self._sign(loan, params.purchase_price, today)
                if loan.amount is None
                else loan
                for loan in params.loans
            ],
        )

    def _sign(
        self, loan: RentalLoan, purchase_price: Dezimal, today: date
    ) -> RentalLoan:
        borrowed = loan.loan_amount
        if borrowed is None and loan.financed_rate is not None:
            borrowed = purchase_price * loan.financed_rate
        if borrowed is None or loan.interest_rate is None or loan.years is None:
            raise CalculationInputError(
                "a loan without installment needs its interest rate, its years and "
                "what is borrowed"
            )
        if (
            loan.interest_type != InterestType.FIXED
            or loan.interest_rate < ZERO
            or not 1 <= loan.years <= MAX_YEARS
        ):
            raise CalculationInputError(
                "the installment can only be worked out for a fixed rate of 0 or "
                f"more, from 1 to {MAX_YEARS} years"
            )
        per_year = PAYMENTS_PER_YEAR[loan.frequency]
        period_rate = loan.interest_rate / per_year
        return replace(
            loan,
            amount=self._loan_calculator.installment(
                borrowed, period_rate, loan.years * per_year
            ),
            loan_amount=borrowed,
            principal_outstanding=borrowed,
            installment_interests=borrowed * period_rate,
            since=today,
            until=today + relativedelta(years=loan.years),
        )

    def _analyze(self, params: RentalParams, today: date) -> RentalAnalysis:
        def monthly(flow: RentalFlow, amount: Optional[Dezimal]) -> Dezimal:
            if amount is None or not flow.is_active(today):
                return ZERO
            return amount * MONTHLY_MULTIPLIERS[flow.frequency]

        total_cost = params.purchase_price + sum_of(params.purchase_expenses)
        financed = sum_of(loan.loan_amount or ZERO for loan in params.loans)
        debt = sum_of(loan.principal_outstanding or ZERO for loan in params.loans)
        own_capital = total_cost - financed
        equity = params.market_value - debt

        rent = sum_of(monthly(flow, flow.amount) for flow in params.rents)
        costs = sum_of(monthly(cost, cost.amount) for cost in params.costs)
        loan_payments = sum_of(monthly(loan, loan.amount) for loan in params.loans)
        interests = sum_of(
            monthly(loan, loan.installment_interests) for loan in params.loans
        )
        deductible = (
            sum_of(
                monthly(cost, cost.amount)
                for cost in params.costs
                if cost.tax_deductible
            )
            + interests
            + sum_of(params.annual_amortizations) / MONTHS_PER_YEAR
        )
        tax_rate = params.marginal_tax_rate

        def returns(income: Dezimal) -> RentalReturns:
            cashflow = income - costs - loan_payments
            taxable_base = _taxable_base(income, deductible)
            tax = taxable_base * tax_rate if tax_rate is not None else None
            net_cashflow = cashflow - tax if tax is not None else None
            recovered = net_cashflow if net_cashflow is not None else cashflow
            return RentalReturns(
                income=income,
                cashflow=cashflow,
                tax_deductible=min(deductible, max(income, ZERO)),
                taxable_base=taxable_base,
                tax=tax,
                net_cashflow=net_cashflow,
                roi=_annual_ratio(income - costs, total_cost),
                coc=_annual_ratio(cashflow, own_capital),
                coc_with_amortization=_annual_ratio(
                    income - costs - interests, own_capital
                ),
                net_coc=_annual_ratio(net_cashflow, own_capital)
                if net_cashflow is not None
                else None,
                roe=_annual_ratio(cashflow, equity),
                debt_coverage=(income - costs) / loan_payments
                if loan_payments > ZERO
                else None,
                payback_months=own_capital / recovered
                if own_capital > ZERO and recovered > ZERO
                else None,
            )

        analysis = RentalAnalysis(
            total_cost=total_cost,
            financed=financed,
            own_capital=own_capital,
            market_value=params.market_value,
            debt=debt,
            equity=equity,
            costs=costs,
            loan_payments=loan_payments,
            interests=interests,
            total_expenses=costs + loan_payments,
            full_occupancy=returns(rent),
            gross_yield=_annual_ratio(rent, params.purchase_price),
        )
        if params.vacancy_rate and params.vacancy_rate > ZERO:
            analysis.vacancy_rate = params.vacancy_rate
            analysis.vacancy_loss = rent * min(params.vacancy_rate, ONE)
            analysis.with_vacancy = returns(rent - analysis.vacancy_loss)
        return analysis

    def _project(
        self, params: RentalParams, today: date, until: date
    ) -> list[RentalPeriod]:
        growth = params.projection or RentalProjectionParams(years=1)
        ends = self._period_ends(today, until)
        occupancy = ONE - min(params.vacancy_rate or ZERO, ONE)

        periods = [
            RentalPeriod(
                end=end,
                income=ZERO,
                costs=ZERO,
                loan_payments=ZERO,
                interests=ZERO,
                tax=None,
                net_cashflow=ZERO,
                market_value=ZERO,
                debt=ZERO,
                profit=ZERO,
            )
            for end in ends
        ]
        deductible_costs = [ZERO] * len(ends)

        for rent in params.rents:
            for day in self._payment_dates(rent, today, until):
                period = periods[bisect_left(ends, day)]
                period.income = period.income + rent.amount * occupancy
        for cost in params.costs:
            for day in self._payment_dates(cost, today, until):
                index = bisect_left(ends, day)
                periods[index].costs = periods[index].costs + cost.amount
                if cost.tax_deductible:
                    deductible_costs[index] = deductible_costs[index] + cost.amount
        for loan in params.loans:
            self._add_loan(loan, periods, today, until)

        annual_amortization = sum_of(params.annual_amortizations)
        sale_rate = ONE - (growth.sale_expense_rate or ZERO)
        balance = (
            sum_of(loan.loan_amount or ZERO for loan in params.loans)
            - params.purchase_price
            - sum_of(params.purchase_expenses)
        )
        start = today
        for index, period in enumerate(periods):
            share = self._year_share(start, period.end)
            costs_factor = _growth_factor(growth.cost_growth, index)
            period.income = period.income * _growth_factor(growth.rent_growth, index)
            period.costs = period.costs * costs_factor
            period.net_cashflow = period.income - period.costs - period.loan_payments
            if params.marginal_tax_rate is not None:
                deductible = (
                    deductible_costs[index] * costs_factor
                    + period.interests
                    + annual_amortization * share
                )
                period.tax = (
                    _taxable_base(period.income, deductible) * params.marginal_tax_rate
                )
                period.net_cashflow = period.net_cashflow - period.tax
            period.market_value = params.market_value * _growth_factor(
                growth.value_growth, share + index
            )
            balance = balance + period.net_cashflow
            period.profit = balance + period.market_value * sale_rate - period.debt
            start = period.end
        return periods

    @staticmethod
    def _projection(
        periods: list[RentalPeriod], own_capital: Dezimal
    ) -> RentalProjection:
        profit = periods[-1].profit
        cashflows = [period.net_cashflow for period in periods]
        sale = profit + own_capital - sum_of(cashflows)
        return RentalProjection(
            periods=periods,
            profit=profit,
            irr=_irr([-own_capital, *cashflows[:-1], cashflows[-1] + sale]),
        )

    def _targets(
        self, params: RentalParams, rates: ExchangeRates, today: date
    ) -> RentalTargets:
        """Cashflow and own capital grow evenly with the price and with the rent,
        so two points are enough to know where the target is."""
        step = Dezimal(1000)

        def analyze(**changes) -> RentalAnalysis:
            return self._analyze(
                self._settle(replace(params, **changes), rates, today), today
            )

        def excess(**changes) -> Dezimal:
            analysis = analyze(**changes)
            returns = analysis.with_vacancy or analysis.full_occupancy
            return (
                returns.cashflow * MONTHS_PER_YEAR
                - params.target_coc * analysis.own_capital
            )

        max_price = min_rent = None

        for_free = excess(purchase_price=ZERO)
        per_price = (excess(purchase_price=step) - for_free) / step
        if for_free > ZERO > per_price:
            price = -for_free / per_price
            if analyze(purchase_price=price).own_capital > ZERO:
                max_price = price

        empty = excess(rents=[])
        per_rent = (excess(rents=[RentalFlow(step)]) - empty) / step
        if per_rent > ZERO and analyze().own_capital > ZERO:
            min_rent = max(-empty / per_rent, ZERO)

        return RentalTargets(max_purchase_price=max_price, min_rent=min_rent)

    def _add_loan(
        self, loan: RentalLoan, periods: list[RentalPeriod], today: date, until: date
    ):
        payments = self._loan_payments(loan, today, until)
        outstanding = max(loan.principal_outstanding or ZERO, ZERO)
        paid = 0
        for period in periods:
            while paid < len(payments) and payments[paid].date <= period.end:
                payment = payments[paid]
                period.loan_payments = period.loan_payments + payment.amount
                period.interests = period.interests + payment.interests
                outstanding = payment.outstanding
                paid += 1
            period.debt = period.debt + outstanding

    def _loan_payments(
        self, loan: RentalLoan, today: date, until: date
    ) -> list[LoanPayment]:
        if not loan.enabled:
            return []
        return self._loan_calculator.payments(
            LoanPaymentsParams(
                installment=loan.amount,
                frequency=loan.frequency,
                start=loan.since or today,
                end=loan.until,
                principal_outstanding=loan.principal_outstanding,
                installment_interests=loan.installment_interests,
                interest_rate=loan.interest_rate,
                interest_type=loan.interest_type,
                euribor_rate=loan.euribor_rate,
                fixed_years=loan.fixed_years,
                fixed_interest_rate=loan.fixed_interest_rate,
            ),
            today,
            until,
        )

    @staticmethod
    def _payment_dates(flow: RentalFlow, today: date, until: date) -> Iterator[date]:
        if not flow.enabled:
            return iter(())
        return payment_dates(
            flow.since or today, flow.frequency, flow.until, today, until
        )

    @staticmethod
    def _period_ends(today: date, until: date) -> list[date]:
        ends: list[date] = []
        while not ends or ends[-1] < until:
            ends.append(min(today + relativedelta(years=len(ends) + 1), until))
        return ends

    @staticmethod
    def _year_share(start: date, end: date) -> Dezimal:
        elapsed = relativedelta(end, start)
        months = elapsed.years * MONTHS_PER_YEAR + elapsed.months
        return min((Dezimal(elapsed.days) / 30 + months) / MONTHS_PER_YEAR, ONE)
