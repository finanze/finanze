from dataclasses import field
from datetime import date
from enum import Enum
from itertools import chain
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
    fraction of the purchase price. The pledged amount is what is left as
    security, which is still owned and changes nothing else."""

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
    pledged: Optional[Dezimal] = None


@dataclass
class RentalBuyer:
    """What a bank looks at in who asks for the loans. Amounts are monthly, the
    income is after taxes, and the rent share is the fraction of the rent that
    counts as income. The available cash leaves out what would be pledged."""

    income: Optional[Dezimal] = None
    installments: Dezimal = Dezimal(0)
    max_debt_ratio: Dezimal = Dezimal("0.35")
    rent_share: Dezimal = Dezimal("0.5")
    available_cash: Optional[Dezimal] = None


class RentalTaxReductionBase(str, Enum):
    INCOME = "INCOME"
    PROFIT = "PROFIT"


class RentalTaxLosses(str, Enum):
    NOT_COMPENSATED = "NOT_COMPENSATED"
    COMPENSATED = "COMPENSATED"
    # interests are only deducted from the rent of the property
    COMPENSATED_EXCEPT_INTERESTS = "COMPENSATED_EXCEPT_INTERESTS"


@dataclass
class RentalTax:
    """What the taxes on rents of most countries have in common. Rates are
    fractions. The reduction is the part that is not taxed, of the rent or of
    what is left of it, and the surcharge is added to the tax rate. The building
    is depreciated by its rate over its share of what the property cost, on top
    of the other amortizations. Without deductions while vacant, they only count
    for the time it is rented. Losses lower the tax of other income."""

    country: Optional[str] = None
    regime: Optional[str] = None
    deduct_costs: bool = True
    deduct_interests: bool = True
    deduct_amortizations: bool = True
    deduct_while_vacant: bool = True
    building_amortization_rate: Optional[Dezimal] = None
    building_share: Optional[Dezimal] = None
    reduction_rate: Dezimal = Dezimal(0)
    reduction_base: RentalTaxReductionBase = RentalTaxReductionBase.PROFIT
    surcharge_rate: Dezimal = Dezimal(0)
    losses: RentalTaxLosses = RentalTaxLosses.NOT_COMPENSATED


@dataclass
class RentalProjectionParams:
    """Growth rates are yearly. The sale expenses are a fraction of the value.
    The returns of each year are only worked out when asked for."""

    years: int
    rent_growth: Optional[Dezimal] = None
    cost_growth: Optional[Dezimal] = None
    value_growth: Optional[Dezimal] = None
    sale_expense_rate: Optional[Dezimal] = None
    yearly_returns: bool = False


@dataclass
class RentalParams:
    """Everything needed to work out a rental, with no saved property behind.
    Flows without currency are in the one of the params, and the expense rate
    is a fraction of the purchase price added to the other expenses. Each
    financing is another set of loans to compare, instead of the ones above."""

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
    tax: RentalTax = field(default_factory=RentalTax)
    projection: Optional[RentalProjectionParams] = None
    target_coc: Optional[Dezimal] = None
    buyer: Optional[RentalBuyer] = None
    financings: list[list[RentalLoan]] = field(default_factory=list)

    @property
    def has_foreign_currency(self) -> bool:
        return any(
            flow.currency and flow.currency.upper() != self.currency.upper()
            for flow in (
                *self.rents,
                *self.costs,
                *self.loans,
                *chain.from_iterable(self.financings),
            )
        )


@dataclass
class RentalTaxDetail:
    """How the taxable base is reached from the rent. It is below zero when
    there is a loss that lowers the tax of other income."""

    costs: Dezimal
    interests: Dezimal
    amortizations: Dezimal
    reduction: Dezimal
    base: Dezimal


@dataclass
class RentalReturns:
    """Amounts are monthly and rates are fractions. What depends on the
    marginal tax rate is empty without it, and so is a rate over an amount
    that is not positive. The tax is below zero when it is saved from other
    income. The payback counts from the purchase, with the rent
    alone and the growth of the projection; without growth it only comes when
    there is some."""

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
    tax_detail: RentalTaxDetail
    payback_months: Optional[Dezimal] = None
    payback_months_without_growth: Optional[Dezimal] = None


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
class RentalYearReturns:
    """The cash on cash of one year, and the yearly return (IRR) of selling at
    its end."""

    coc: Optional[Dezimal]
    irr: Optional[Dezimal]


@dataclass
class RentalProjection:
    """The profit and the yearly return (IRR) of selling after the last period,
    before the taxes of the sale. The cash to add is what the property asks for
    along the way, on top of the own capital, when the rent does not pay for
    everything."""

    periods: list[RentalPeriod]
    profit: Dezimal
    cash_to_add: Dezimal
    irr: Optional[Dezimal]
    yearly_returns: Optional[list[RentalYearReturns]] = None


@dataclass
class RentalTargets:
    """What reaches the target cash on cash when only that figure changes.
    Empty when nothing does."""

    max_purchase_price: Optional[Dezimal]
    min_rent: Optional[Dezimal]


@dataclass
class RentalAffordability:
    """The spare installment is what could still be paid every month within the
    maximum ratio, and the cash left what remains after the purchase."""

    debt_ratio: Optional[Dezimal]
    debt_ratio_without_rent: Optional[Dezimal]
    spare_installment: Optional[Dezimal]
    cash_left: Optional[Dezimal]
    within_limits: bool


@dataclass
class RentalLoanTerms:
    """The installment and its interests are the ones of each payment."""

    loan_amount: Dezimal
    installment: Dezimal
    interests: Dezimal


@dataclass
class RentalAnalysis:
    """Costs, loan payments, interests and vacancy loss are monthly. The
    analyses of the financings come without the years of their projection."""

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
    pledged: Dezimal = Dezimal(0)
    loans: list[RentalLoanTerms] = field(default_factory=list)
    affordability: Optional[RentalAffordability] = None
    financings: list["RentalAnalysis"] = field(default_factory=list)
