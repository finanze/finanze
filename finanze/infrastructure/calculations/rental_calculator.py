from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from itertools import accumulate
from typing import Optional

from application.ports.loan_calculator_port import LoanCalculatorPort
from application.ports.rental_calculator_port import RentalCalculatorPort
from dateutil.relativedelta import relativedelta
from domain.dezimal import Dezimal, sum_of
from domain.earnings_expenses import MONTHLY_MULTIPLIERS, PAYMENTS_PER_YEAR
from domain.exception.exceptions import CalculationInputError
from domain.exchange_rate import CurrencyConverter, ExchangeRates
from domain.global_position import InterestType
from domain.loan_calculator import (
    LoanCalculationParams,
    LoanCalculationResult,
    LoanPayment,
    LoanPaymentsParams,
)
from domain.payment_dates import payment_dates
from domain.rental_calculator import (
    RentalAffordability,
    RentalAnalysis,
    RentalBuyer,
    RentalFlow,
    RentalLoan,
    RentalLoanTerms,
    RentalParams,
    RentalPeriod,
    RentalProjection,
    RentalProjectionParams,
    RentalReturns,
    RentalTargets,
    RentalTaxDetail,
    RentalTaxLosses,
    RentalTaxReductionBase,
    RentalYearReturns,
)

ZERO = Dezimal(0)
ONE = Dezimal(1)
MONTHS_PER_YEAR = 12
MAX_YEARS = 50
PAYBACK_YEARS = 50
MAX_FINANCINGS = 100


def _annual_ratio(monthly: Dezimal, total: Dezimal) -> Optional[Dezimal]:
    return monthly * MONTHS_PER_YEAR / total if total > ZERO else None


def _monthly(flow: RentalFlow, amount: Optional[Dezimal], today: date) -> Dezimal:
    if amount is None or not flow.is_active(today):
        return ZERO
    return amount * MONTHLY_MULTIPLIERS[flow.frequency]


def _occupancy(params: RentalParams) -> Dezimal:
    return ONE - min(max(params.vacancy_rate or ZERO, ZERO), ONE)


def _deductible_costs(params: RentalParams, today: date) -> Dezimal:
    return sum_of(
        _monthly(cost, cost.amount, today)
        for cost in params.costs
        if cost.tax_deductible
    )


def _yearly_amortization(params: RentalParams) -> Dezimal:
    cost = params.purchase_price + sum_of(params.purchase_expenses)
    rate = params.tax.building_amortization_rate or ZERO
    building = cost * (params.tax.building_share or ZERO)
    return sum_of(params.annual_amortizations) + building * rate


def _tax_detail(
    params: RentalParams,
    income: Dezimal,
    costs: Dezimal,
    interests: Dezimal,
    amortizations: Dezimal,
    occupancy: Dezimal,
) -> RentalTaxDetail:
    rules = params.tax
    share = ONE if rules.deduct_while_vacant else occupancy
    costs = costs * share if rules.deduct_costs else ZERO
    interests = interests * share if rules.deduct_interests else ZERO
    amortizations = amortizations * share if rules.deduct_amortizations else ZERO
    if rules.losses == RentalTaxLosses.COMPENSATED_EXCEPT_INTERESTS:
        interests = min(interests, max(income, ZERO))

    profit = income - costs - interests - amortizations
    reducible = (
        income if rules.reduction_base == RentalTaxReductionBase.INCOME else profit
    )
    reduction = max(reducible, ZERO) * rules.reduction_rate
    base = profit - reduction
    if rules.losses == RentalTaxLosses.NOT_COMPENSATED:
        base = max(base, ZERO)
    return RentalTaxDetail(
        costs=costs,
        interests=interests,
        amortizations=amortizations,
        reduction=reduction,
        base=base,
    )


def _tax(params: RentalParams, base: Dezimal) -> Optional[Dezimal]:
    """The surcharges are not on the income that a loss is taken from."""
    if params.marginal_tax_rate is None:
        return None
    surcharge = params.tax.surcharge_rate if base > ZERO else ZERO
    return base * (params.marginal_tax_rate + surcharge)


def _growth_factor(rate: Optional[Dezimal], years: Dezimal | int) -> Dezimal:
    return (ONE + (rate or ZERO)) ** years


def _irr(flows: list[Dezimal]) -> Optional[Dezimal]:
    """Yearly rate that leaves yearly flows worth nothing today. Without money
    put in at the start there is none."""
    if flows[0] >= ZERO:
        return None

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

    def convert_loans(loans: list[RentalLoan]) -> list[RentalLoan]:
        return [
            convert(
                loan,
                "amount",
                "loan_amount",
                "principal_outstanding",
                "installment_interests",
                "pledged",
            )
            for loan in loans
        ]

    today = date.today()
    return replace(
        params,
        rents=[convert(f, "amount") for f in params.rents if f.is_active(today)],
        costs=[convert(f, "amount") for f in params.costs if f.is_active(today)],
        loans=convert_loans(params.loans),
        financings=[convert_loans(loans) for loans in params.financings],
    )


def _affordability(
    buyer: RentalBuyer, rent: Dezimal, loan_payments: Dezimal, own_capital: Dezimal
) -> Optional[RentalAffordability]:
    income = buyer.income or ZERO
    if income <= ZERO and buyer.available_cash is None:
        return None
    installments = buyer.installments + loan_payments
    debt_ratio = without_rent = spare_installment = cash_left = None
    if income > ZERO:
        counted = income + rent * buyer.rent_share
        debt_ratio = installments / counted
        without_rent = installments / income
        spare_installment = counted * buyer.max_debt_ratio - installments
    if buyer.available_cash is not None:
        cash_left = buyer.available_cash - own_capital
    return RentalAffordability(
        debt_ratio=debt_ratio,
        debt_ratio_without_rent=without_rent,
        spare_installment=spare_installment,
        cash_left=cash_left,
        within_limits=(debt_ratio is None or debt_ratio <= buyer.max_debt_ratio)
        and (cash_left is None or cash_left >= ZERO),
    )


class _RememberedLoans(LoanCalculatorPort):
    """The financings to compare repeat the same loans over and over."""

    def __init__(self, calculator: LoanCalculatorPort):
        self._calculator = calculator
        self._payments: dict[tuple, list[LoanPayment]] = {}

    async def calculate(self, params: LoanCalculationParams) -> LoanCalculationResult:
        return await self._calculator.calculate(params)

    def installment(
        self, principal: Dezimal, period_rate: Dezimal, payments: int
    ) -> Dezimal:
        return self._calculator.installment(principal, period_rate, payments)

    def next_installment_date(self, *args) -> date:
        return self._calculator.next_installment_date(*args)

    def payments(
        self, loan: LoanPaymentsParams, after: date, until: date
    ) -> list[LoanPayment]:
        key = (*vars(loan).values(), after, until)
        if key not in self._payments:
            self._payments[key] = self._calculator.payments(loan, after, until)
        return self._payments[key]


class RentalCalculator(RentalCalculatorPort):
    def __init__(self, loan_calculator: LoanCalculatorPort):
        self._loan_calculator = loan_calculator

    def analyze(self, params: RentalParams, rates: ExchangeRates) -> RentalAnalysis:
        today = date.today()
        settled = self._settle(params, rates, today)
        analysis = self._analyze(settled, today)
        self._add_payback(analysis, settled, today)
        if settled.projection:
            _check_projection(settled.projection)
            until = today + relativedelta(years=settled.projection.years)
            analysis.projection = self._projection(
                self._project(settled, today, until),
                analysis.own_capital,
                settled.projection.yearly_returns,
            )
        if params.target_coc is not None:
            analysis.targets = self._targets(params, rates, today)
        if len(params.financings) > MAX_FINANCINGS:
            raise CalculationInputError(f"no more than {MAX_FINANCINGS} financings")
        if params.financings:
            calculator = RentalCalculator(_RememberedLoans(self._loan_calculator))
            analysis.financings = [
                calculator._compare(params, loans, rates) for loans in params.financings
            ]
        return analysis

    def _compare(
        self, params: RentalParams, loans: list[RentalLoan], rates: ExchangeRates
    ) -> RentalAnalysis:
        projection = params.projection and replace(
            params.projection, yearly_returns=False
        )
        analysis = self.analyze(
            replace(
                params,
                loans=loans,
                projection=projection,
                financings=[],
                target_coc=None,
            ),
            rates,
        )
        if analysis.projection:
            analysis.projection.periods = []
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
            return _monthly(flow, amount, today)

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
        deductible_costs = _deductible_costs(params, today)
        amortizations = _yearly_amortization(params) / MONTHS_PER_YEAR

        def returns(occupancy: Dezimal) -> RentalReturns:
            income = rent * occupancy
            cashflow = income - costs - loan_payments
            detail = _tax_detail(
                params, income, deductible_costs, interests, amortizations, occupancy
            )
            deductible = detail.costs + detail.interests + detail.amortizations
            if detail.base >= ZERO:
                deductible = min(deductible, max(income, ZERO))
            tax = _tax(params, detail.base)
            net_cashflow = cashflow - tax if tax is not None else None
            return RentalReturns(
                income=income,
                cashflow=cashflow,
                tax_deductible=deductible,
                taxable_base=detail.base,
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
                tax_detail=detail,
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
            full_occupancy=returns(ONE),
            gross_yield=_annual_ratio(rent, params.purchase_price),
            pledged=sum_of(loan.pledged or ZERO for loan in params.loans),
            loans=[
                RentalLoanTerms(
                    loan_amount=loan.loan_amount or ZERO,
                    installment=loan.amount or ZERO,
                    interests=loan.installment_interests or ZERO,
                )
                for loan in params.loans
            ],
            affordability=_affordability(params.buyer, rent, loan_payments, own_capital)
            if params.buyer
            else None,
        )
        occupancy = _occupancy(params)
        if occupancy < ONE:
            analysis.vacancy_rate = params.vacancy_rate
            analysis.vacancy_loss = rent * (ONE - occupancy)
            analysis.with_vacancy = returns(occupancy)
        return analysis

    def _add_payback(self, analysis: RentalAnalysis, params: RentalParams, today: date):
        """Months since the purchase until the cashflow gives the own money back,
        without selling."""
        if analysis.own_capital <= ZERO:
            return
        growth = params.projection or RentalProjectionParams(years=1)
        rates = (growth.rent_growth or ZERO, growth.cost_growth or ZERO)
        deductible_costs = _deductible_costs(params, today) * MONTHS_PER_YEAR
        amortizations = _yearly_amortization(params)
        loan_years = self._loan_years(params.loans, today)

        def months(
            monthly_income: Dezimal,
            occupancy: Dezimal,
            rent_growth: Dezimal,
            cost_growth: Dezimal,
        ) -> Optional[Dezimal]:
            pending = analysis.own_capital
            for year, (paid, interests) in enumerate(loan_years):
                costs_factor = _growth_factor(cost_growth, year)
                income = (
                    monthly_income * MONTHS_PER_YEAR * _growth_factor(rent_growth, year)
                )
                costs = analysis.costs * MONTHS_PER_YEAR * costs_factor
                cashflow = income - costs - paid
                detail = _tax_detail(
                    params,
                    income,
                    deductible_costs * costs_factor,
                    interests,
                    amortizations,
                    occupancy,
                )
                cashflow = cashflow - (_tax(params, detail.base) or ZERO)
                if cashflow >= pending:
                    return (pending / cashflow + year) * MONTHS_PER_YEAR
                pending = pending - cashflow
            return None

        for returns, occupancy in (
            (analysis.full_occupancy, ONE),
            (analysis.with_vacancy, _occupancy(params)),
        ):
            if not returns:
                continue
            returns.payback_months = months(returns.income, occupancy, *rates)
            if rates != (ZERO, ZERO):
                returns.payback_months_without_growth = months(
                    returns.income, occupancy, ZERO, ZERO
                )

    def _loan_years(
        self, loans: list[RentalLoan], today: date
    ) -> list[tuple[Dezimal, Dezimal]]:
        """Paid and interests of every year since the purchase, as if it were
        today: each loan starts with all its money and lasts until it is paid."""
        years = [(ZERO, ZERO)] * PAYBACK_YEARS
        ends = [today + relativedelta(years=n + 1) for n in range(PAYBACK_YEARS)]
        for loan in loans:
            borrowed = loan.loan_amount or ZERO
            outstanding = loan.principal_outstanding or ZERO
            interests = loan.installment_interests
            loan = replace(loan, since=None)
            if borrowed > ZERO:
                if interests is not None and outstanding > ZERO:
                    interests = interests * borrowed / outstanding
                loan = replace(
                    loan,
                    principal_outstanding=borrowed,
                    installment_interests=interests,
                    until=None,
                )
            for payment in self._loan_payments(loan, today, ends[-1]):
                index = bisect_left(ends, payment.date)
                paid, interests = years[index]
                years[index] = (paid + payment.amount, interests + payment.interests)
        return years

    def _project(
        self, params: RentalParams, today: date, until: date
    ) -> list[RentalPeriod]:
        growth = params.projection or RentalProjectionParams(years=1)
        ends = self._period_ends(today, until)
        occupancy = _occupancy(params)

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

        amortizations = _yearly_amortization(params)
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
            detail = _tax_detail(
                params,
                period.income,
                deductible_costs[index] * costs_factor,
                period.interests,
                amortizations * share,
                occupancy,
            )
            period.tax = _tax(params, detail.base)
            period.net_cashflow = period.net_cashflow - (period.tax or ZERO)
            period.market_value = params.market_value * _growth_factor(
                growth.value_growth, share + index
            )
            balance = balance + period.net_cashflow
            period.profit = balance + period.market_value * sale_rate - period.debt
            start = period.end
        return periods

    @staticmethod
    def _projection(
        periods: list[RentalPeriod], own_capital: Dezimal, yearly_returns: bool
    ) -> RentalProjection:
        cashflows = [period.net_cashflow for period in periods]

        def irr(years: int) -> Optional[Dezimal]:
            collected = cashflows[:years]
            sale = periods[years - 1].profit + own_capital - sum_of(collected)
            return _irr([-own_capital, *collected[:-1], collected[-1] + sale])

        lowest = min(accumulate(cashflows))
        return RentalProjection(
            periods=periods,
            profit=periods[-1].profit,
            cash_to_add=max(-lowest, ZERO),
            irr=irr(len(periods)),
            yearly_returns=[
                RentalYearReturns(
                    coc=cashflow / own_capital if own_capital > ZERO else None,
                    irr=irr(year),
                )
                for year, cashflow in enumerate(cashflows, start=1)
            ]
            if yearly_returns
            else None,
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
