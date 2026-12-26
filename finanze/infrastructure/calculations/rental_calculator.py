from datetime import date
from typing import Optional

from application.ports.rental_calculator_port import RentalCalculatorPort
from domain.dezimal import Dezimal, sum_of
from domain.earnings_expenses import MONTHLY_MULTIPLIERS
from domain.exception.exceptions import CalculationInputError
from domain.exchange_rate import CurrencyConverter, ExchangeRates
from domain.rental_calculator import (
    RentalAnalysis,
    RentalFlow,
    RentalParams,
    RentalReturns,
)

ZERO = Dezimal(0)
MONTHS_PER_YEAR = 12


def _annual_ratio(monthly: Dezimal, total: Dezimal) -> Optional[Dezimal]:
    return monthly * MONTHS_PER_YEAR / total if total > ZERO else None


class RentalCalculator(RentalCalculatorPort):
    def analyze(self, params: RentalParams, rates: ExchangeRates) -> RentalAnalysis:
        today = date.today()
        converter = CurrencyConverter(rates)

        def converted(flow: RentalFlow, amount: Optional[Dezimal]) -> Dezimal:
            if amount is None or amount == 0:
                return ZERO
            result = converter.convert(amount, flow.currency, params.currency)
            if result is None:
                raise CalculationInputError(
                    f"no exchange rate from {flow.currency} to {params.currency}"
                )
            return result

        def monthly(flow: RentalFlow, amount: Optional[Dezimal]) -> Dezimal:
            if not flow.is_active(today):
                return ZERO
            return converted(flow, amount) * MONTHLY_MULTIPLIERS[flow.frequency]

        total_cost = params.purchase_price + sum_of(params.purchase_expenses)
        financed = sum_of(converted(loan, loan.loan_amount) for loan in params.loans)
        debt = sum_of(
            converted(loan, loan.principal_outstanding) for loan in params.loans
        )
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
            tax_deductible = min(deductible, max(income, ZERO))
            taxable_base = max(income, ZERO) - tax_deductible
            tax = taxable_base * tax_rate if tax_rate is not None else None
            net_cashflow = cashflow - tax if tax is not None else None
            recovered = net_cashflow if net_cashflow is not None else cashflow
            return RentalReturns(
                income=income,
                cashflow=cashflow,
                tax_deductible=tax_deductible,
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
            total_expenses=costs + loan_payments,
            full_occupancy=returns(rent),
        )
        if params.vacancy_rate and params.vacancy_rate > ZERO:
            analysis.vacancy_rate = params.vacancy_rate
            analysis.vacancy_loss = rent * min(params.vacancy_rate, Dezimal(1))
            analysis.with_vacancy = returns(rent - analysis.vacancy_loss)
        return analysis
