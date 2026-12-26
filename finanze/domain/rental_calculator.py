from dataclasses import field
from datetime import date
from typing import Optional

from pydantic.dataclasses import dataclass

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.global_position import InterestType


@dataclass
class RentalFlow:
    amount: Dezimal
    frequency: FlowFrequency = FlowFrequency.MONTHLY
    currency: Optional[str] = None
    enabled: bool = True
    since: Optional[date] = None
    until: Optional[date] = None

    def is_active(self, today: date) -> bool:
        return self.enabled and (self.until is None or self.until >= today)


@dataclass
class RentalCost(RentalFlow):
    tax_deductible: bool = False


@dataclass
class RentalLoan(RentalFlow):
    """The amount is the installment. A loan that is no longer paid keeps
    counting as debt and as financed money.

    A loan still to be signed has no installment: it is worked out from the
    interest rate, the years and what is borrowed, either an amount or a
    fraction of the purchase price."""

    amount: Optional[Dezimal] = None
    loan_amount: Optional[Dezimal] = None
    financed_rate: Optional[Dezimal] = None
    years: Optional[int] = None
    principal_outstanding: Optional[Dezimal] = None
    installment_interests: Optional[Dezimal] = None
    interest_rate: Optional[Dezimal] = None
    interest_type: InterestType = InterestType.FIXED
    euribor_rate: Optional[Dezimal] = None
    fixed_years: Optional[int] = None
    fixed_interest_rate: Optional[Dezimal] = None


@dataclass
class RentalProjectionParams:
    """Growth rates are yearly. The sale expenses are a fraction of the value."""

    years: int
    rent_growth: Optional[Dezimal] = None
    cost_growth: Optional[Dezimal] = None
    value_growth: Optional[Dezimal] = None
    sale_expense_rate: Optional[Dezimal] = None


@dataclass
class RentalParams:
    """Everything needed to work out a rental, with no saved property behind.
    Flows without currency are in the one of the params, and the expense rate
    is a fraction of the purchase price added to the other expenses."""

    currency: str
    purchase_price: Dezimal
    market_value: Dezimal
    purchase_expenses: list[Dezimal] = field(default_factory=list)
    purchase_expense_rate: Optional[Dezimal] = None
    rents: list[RentalFlow] = field(default_factory=list)
    costs: list[RentalCost] = field(default_factory=list)
    loans: list[RentalLoan] = field(default_factory=list)
    vacancy_rate: Optional[Dezimal] = None
    annual_amortizations: list[Dezimal] = field(default_factory=list)
    marginal_tax_rate: Optional[Dezimal] = None
    projection: Optional[RentalProjectionParams] = None
    target_coc: Optional[Dezimal] = None

    @property
    def has_foreign_currency(self) -> bool:
        return any(
            flow.currency and flow.currency.upper() != self.currency.upper()
            for flow in (*self.rents, *self.costs, *self.loans)
        )


@dataclass
class RentalReturns:
    """Amounts are monthly and rates are fractions. What depends on the
    marginal tax rate is empty without it, and so is a rate over an amount
    that is not positive."""

    income: Dezimal
    cashflow: Dezimal
    tax_deductible: Dezimal
    taxable_base: Dezimal
    tax: Optional[Dezimal]
    net_cashflow: Optional[Dezimal]
    roi: Optional[Dezimal]
    coc: Optional[Dezimal]
    coc_with_amortization: Optional[Dezimal]
    net_coc: Optional[Dezimal]
    roe: Optional[Dezimal]
    debt_coverage: Optional[Dezimal]
    payback_months: Optional[Dezimal]


@dataclass
class RentalPeriod:
    """What is really collected and paid along a year, or part of it. The value,
    the debt and the profit of selling then are the ones at the end."""

    end: date
    income: Dezimal
    costs: Dezimal
    loan_payments: Dezimal
    interests: Dezimal
    tax: Optional[Dezimal]
    net_cashflow: Dezimal
    market_value: Dezimal
    debt: Dezimal
    profit: Dezimal


@dataclass
class RentalProjection:
    """The profit and the yearly return (IRR) of selling after the last period,
    before the taxes of the sale."""

    periods: list[RentalPeriod]
    profit: Dezimal
    irr: Optional[Dezimal]


@dataclass
class RentalTargets:
    """What reaches the target cash on cash when only that figure changes.
    Empty when nothing does."""

    max_purchase_price: Optional[Dezimal]
    min_rent: Optional[Dezimal]


@dataclass
class RentalAnalysis:
    """Costs, loan payments, interests and vacancy loss are monthly."""

    total_cost: Dezimal
    financed: Dezimal
    own_capital: Dezimal
    market_value: Dezimal
    debt: Dezimal
    equity: Dezimal
    costs: Dezimal
    loan_payments: Dezimal
    interests: Dezimal
    total_expenses: Dezimal
    full_occupancy: RentalReturns
    gross_yield: Optional[Dezimal] = None
    vacancy_rate: Optional[Dezimal] = None
    vacancy_loss: Optional[Dezimal] = None
    with_vacancy: Optional[RentalReturns] = None
    projection: Optional[RentalProjection] = None
    targets: Optional[RentalTargets] = None
