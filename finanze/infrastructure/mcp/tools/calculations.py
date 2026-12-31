from datetime import date
from decimal import Decimal
from typing import Annotated, Optional

from domain.calculations import (
    SavingsCalculationRequest,
    SavingsPeriodicity,
    SavingsRetirementRequest,
    SavingsScenarioRequest,
)
from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.forecast import ForecastRequest
from domain.global_position import InstallmentFrequency, InterestType
from domain.loan_calculator import LoanCalculationParams
from domain.loan_simulation import (
    AmortizationType,
    LoanSimulationParams,
    RepaymentEffect,
)
from domain.rental_calculator import RentalParams, RentalTax
from pydantic import BaseModel, Field

from infrastructure.mcp.registry import ToolRegistry
from infrastructure.mcp.tools.rental_tax import RentalTaxInput
from infrastructure.mcp.use_cases import McpUseCases

Rate = Annotated[
    Optional[Decimal], Field(description="Annual rate as a fraction, e.g. 0.05 for 5%.")
]


class SavingsScenarioInput(BaseModel):
    id: str = Field(min_length=1, description="Scenario identifier.")
    annual_market_performance: Decimal = Field(
        description="Expected annual return as a fraction, e.g. 0.07 for 7%."
    )
    periodic_contribution: Optional[Decimal] = Field(
        default=None, ge=0, description="Contribution per period."
    )
    target_amount: Optional[Decimal] = Field(
        default=None, gt=0, description="Goal amount to reach."
    )


class SavingsRetirementInput(BaseModel):
    withdrawal_amount: Optional[Decimal] = Field(
        default=None, gt=0, description="Withdrawal per period."
    )
    withdrawal_years: Optional[int] = Field(default=None, gt=0)


class RentalFlowInput(BaseModel):
    amount: Decimal = Field(ge=0, description="Amount of each payment.")
    frequency: FlowFrequency = FlowFrequency.MONTHLY


class RentalCostInput(RentalFlowInput):
    tax_deductible: bool = False


class RentalLoanInput(RentalFlowInput):
    amount: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Installment. Omit it for a new fixed-rate loan: it is worked out from interest_rate, years and either loan_amount or financed_rate.",
    )
    loan_amount: Optional[Decimal] = Field(
        default=None, ge=0, description="Initial principal."
    )
    financed_rate: Optional[Decimal] = Field(
        default=None, ge=0, description="Fraction of the price, e.g. 0.8 for 80%."
    )
    interest_rate: Rate = None
    years: Optional[int] = Field(default=None, gt=0, description="Term of a new loan.")
    principal_outstanding: Optional[Decimal] = Field(
        default=None, ge=0, description="Current outstanding principal."
    )
    installment_interests: Optional[Decimal] = Field(
        default=None, ge=0, description="Interests within each installment."
    )
    pledged: Optional[Decimal] = Field(
        default=None, ge=0, description="Value of the assets left as security."
    )


class RentalBuyerInput(BaseModel):
    income: Optional[Decimal] = Field(
        default=None, ge=0, description="Monthly income after taxes."
    )
    installments: Decimal = Field(
        default=Decimal(0), ge=0, description="Paid every month for other loans."
    )
    max_debt_ratio: Decimal = Field(default=Decimal("0.35"), gt=0, le=1)
    rent_share: Decimal = Field(
        default=Decimal("0.5"),
        ge=0,
        le=1,
        description="Fraction of the rent that the bank counts as income.",
    )
    available_cash: Optional[Decimal] = Field(
        default=None, ge=0, description="Without what would be pledged."
    )


class RentalProjectionInput(BaseModel):
    years: int = Field(ge=1, le=50, description="Years until the property is sold.")
    rent_growth: Rate = None
    cost_growth: Rate = None
    value_growth: Rate = None
    sale_expense_rate: Optional[Decimal] = Field(
        default=None, ge=0, le=1, description="Fraction of the sale price."
    )


class LoanRateChangeInput(BaseModel):
    date: date
    interest_rate: Decimal = Field(ge=0, description="New annual rate as a fraction.")


class LoanRepaymentInput(BaseModel):
    amount: Decimal = Field(gt=0, description="Repaid each time.")
    date: date
    frequency: Optional[FlowFrequency] = Field(
        default=None, description="To repeat it from that date. Once if omitted."
    )
    until: Optional[date] = Field(default=None, description="Last day to repeat it.")
    effect: RepaymentEffect = Field(
        default=RepaymentEffect.TERM,
        description="TERM ends the loan sooner, INSTALLMENT lowers what is paid each time.",
    )


def _dezimal(value: Optional[Decimal]) -> Optional[Dezimal]:
    return Dezimal(value) if value is not None else None


def register(registry: ToolRegistry, ucs: McpUseCases):
    @registry.read("Calculate savings", category="calculators")
    async def calculate_savings(
        periodicity: SavingsPeriodicity,
        scenarios: Annotated[
            list[SavingsScenarioInput], Field(min_length=1, max_length=10)
        ],
        base_amount: Annotated[
            Optional[Decimal], Field(ge=0, description="Initial amount.")
        ] = None,
        years: Annotated[Optional[int], Field(gt=0, le=100)] = None,
        retirement: Annotated[
            Optional[SavingsRetirementInput],
            Field(description="Optional withdrawal phase after the saving years."),
        ] = None,
    ):
        """Compound savings calculator. Each scenario provides an expected return and either a periodic contribution or a target amount; the missing values (final amount, needed contribution or years) are computed with a yearly breakdown, plus an optional retirement withdrawal phase."""
        return await ucs.calculate_savings.execute(
            SavingsCalculationRequest(
                base_amount=_dezimal(base_amount),
                years=years,
                periodicity=periodicity,
                scenarios=[
                    SavingsScenarioRequest(
                        scenario_id=s.id,
                        annual_market_performance=Dezimal(s.annual_market_performance),
                        periodic_contribution=_dezimal(s.periodic_contribution),
                        target_amount=_dezimal(s.target_amount),
                    )
                    for s in scenarios
                ],
                retirement=SavingsRetirementRequest(
                    withdrawal_amount=_dezimal(retirement.withdrawal_amount),
                    withdrawal_years=retirement.withdrawal_years,
                )
                if retirement
                else None,
            )
        )

    @registry.read("Calculate loan", category="calculators")
    async def calculate_loan(
        interest_rate: Annotated[
            Decimal,
            Field(
                description="Annual interest rate as a fraction. For VARIABLE and MIXED loans, the spread over Euribor."
            ),
        ],
        interest_type: InterestType,
        start: Annotated[date, Field(description="Loan start date.")],
        end: Annotated[date, Field(description="Loan maturity date.")],
        loan_amount: Annotated[
            Optional[Decimal], Field(gt=0, description="Initial principal.")
        ] = None,
        principal_outstanding: Annotated[
            Optional[Decimal],
            Field(ge=0, description="Current outstanding principal."),
        ] = None,
        euribor_rate: Rate = None,
        fixed_years: Annotated[
            Optional[int], Field(ge=0, description="Fixed period of MIXED loans.")
        ] = None,
        fixed_interest_rate: Rate = None,
        installment_frequency: InstallmentFrequency = InstallmentFrequency.MONTHLY,
    ):
        """Loan calculator: installment amount, interests and principal outstanding for fixed, variable (Euribor + spread) or mixed loans. Provide loan_amount or principal_outstanding."""
        return await ucs.calculate_loan.execute(
            LoanCalculationParams(
                loan_amount=_dezimal(loan_amount),
                interest_rate=Dezimal(interest_rate),
                interest_type=interest_type,
                euribor_rate=_dezimal(euribor_rate),
                fixed_years=fixed_years,
                start=start,
                end=end,
                principal_outstanding=_dezimal(principal_outstanding),
                fixed_interest_rate=_dezimal(fixed_interest_rate),
                installment_frequency=installment_frequency,
            )
        )

    @registry.read("Simulate loan", category="calculators")
    async def simulate_loan(
        principal: Annotated[Decimal, Field(gt=0, description="Money borrowed.")],
        interest_rate: Annotated[
            Decimal, Field(ge=0, description="Annual rate as a fraction.")
        ],
        first_installment: Annotated[
            date,
            Field(
                description="Day of the first installment. The loan starts one period before."
            ),
        ],
        installments: Annotated[
            Optional[int],
            Field(
                gt=0, description="How many are paid. Omit it if installment is given."
            ),
        ] = None,
        installment: Annotated[
            Optional[Decimal],
            Field(
                gt=0,
                description="Paid each time, to work out how long it lasts. Only if it is constant.",
            ),
        ] = None,
        frequency: InstallmentFrequency = InstallmentFrequency.MONTHLY,
        amortization: Annotated[
            AmortizationType,
            Field(
                description="CONSTANT_INSTALLMENT is an annuity, CONSTANT_PRINCIPAL a linear loan whose installments go down, and INTEREST_ONLY pays the principal with the last installment."
            ),
        ] = AmortizationType.CONSTANT_INSTALLMENT,
        interest_only_installments: Annotated[
            int,
            Field(
                ge=0,
                description="How many of the first installments pay only interests (grace period).",
            ),
        ] = 0,
        rate_changes: Annotated[
            Optional[list[LoanRateChangeInput]],
            Field(description="New rates over time. They change the installment."),
        ] = None,
        repayment_fee_rate: Annotated[
            Decimal,
            Field(
                ge=0,
                le=1,
                description="Charged on what is repaid ahead of time, as a fraction.",
            ),
        ] = Decimal(0),
        scenarios: Annotated[
            Optional[list[list[LoanRepaymentInput]]],
            Field(
                max_length=20,
                description="Sets of repayments ahead of time to compare for the same loan.",
            ),
        ] = None,
        returns: Annotated[
            Optional[list[Decimal]],
            Field(
                max_length=20,
                description="Yearly returns after taxes, as fractions, that the money of the repayments could get instead.",
            ),
        ] = None,
        with_periods: Annotated[
            bool, Field(description="Adds every installment of each schedule.")
        ] = False,
    ):
        """Loan paid by installments and what changes by repaying part of it ahead of time: interests, end, savings and whether it is worth it. The break-even return is the yearly return after taxes under which repaying beats investing that money, and each advantage is the difference at the end of the original loan for one of the given returns."""
        return await ucs.simulate_loan.execute(
            LoanSimulationParams(
                principal=principal,
                interest_rate=interest_rate,
                first_installment=first_installment,
                installments=installments,
                installment=installment,
                frequency=frequency,
                amortization=amortization,
                interest_only_installments=interest_only_installments,
                rate_changes=[c.model_dump() for c in rate_changes or []],
                repayment_fee_rate=repayment_fee_rate,
                scenarios=[
                    [repayment.model_dump() for repayment in repayments]
                    for repayments in scenarios or []
                ],
                returns=returns or [],
                with_periods=with_periods,
            )
        )

    @registry.read("Calculate rental", category="calculators")
    async def calculate_rental(
        currency: Annotated[str, Field(description="Currency of every amount.")],
        purchase_price: Annotated[Decimal, Field(ge=0)],
        rents: list[RentalFlowInput],
        market_value: Annotated[
            Optional[Decimal],
            Field(ge=0, description="Current value. Purchase price if omitted."),
        ] = None,
        purchase_expenses: Annotated[
            Decimal, Field(ge=0, description="Taxes, notary, renovation and so on.")
        ] = Decimal(0),
        purchase_expense_rate: Annotated[
            Optional[Decimal],
            Field(ge=0, description="More expenses, as a fraction of the price."),
        ] = None,
        costs: Annotated[
            Optional[list[RentalCostInput]],
            Field(description="Recurring costs other than loans."),
        ] = None,
        loans: Annotated[
            Optional[list[RentalLoanInput]],
            Field(description="Loans of the property."),
        ] = None,
        vacancy_rate: Annotated[
            Optional[Decimal],
            Field(ge=0, le=1, description="Fraction of the time without tenant."),
        ] = None,
        annual_amortization: Annotated[
            Decimal, Field(ge=0, description="Tax deductible yearly depreciation.")
        ] = Decimal(0),
        marginal_tax_rate: Annotated[
            Optional[Decimal], Field(ge=0, le=1, description="As a fraction.")
        ] = None,
        tax: Annotated[
            Optional[RentalTaxInput],
            Field(
                description="How the rent is taxed. If omitted, the marginal rate applies to the rent minus costs, interests and depreciation."
            ),
        ] = None,
        projection: Annotated[
            Optional[RentalProjectionInput],
            Field(
                description="Adds a table by years, with the profit and the IRR of selling at the end."
            ),
        ] = None,
        target_coc: Annotated[
            Optional[Decimal],
            Field(
                description="Cash on cash wanted, as a fraction. Adds the maximum price and the minimum monthly rent that reach it."
            ),
        ] = None,
        buyer: Annotated[
            Optional[RentalBuyerInput],
            Field(description="Adds the debt ratio and the cash left."),
        ] = None,
        financings: Annotated[
            Optional[list[list[RentalLoanInput]]],
            Field(
                max_length=100,
                description="Other sets of loans to compare for the same rental. An empty one is buying without loans.",
            ),
        ] = None,
    ):
        """Rental profitability of a property that does not have to be saved: monthly cash flow, estimated tax, gross yield, ROI, cash on cash, ROE, debt coverage and payback, with full occupancy and, given a vacancy rate, also counting it. It can also compare several ways of financing it. For saved properties, list_real_estate already includes this analysis."""
        return await ucs.calculate_rental.execute(
            RentalParams(
                currency=currency,
                purchase_price=purchase_price,
                purchase_expenses=[purchase_expenses],
                purchase_expense_rate=purchase_expense_rate,
                market_value=market_value
                if market_value is not None
                else purchase_price,
                rents=[r.model_dump() for r in rents],
                costs=[c.model_dump() for c in costs or []],
                loans=[loan.model_dump() for loan in loans or []],
                vacancy_rate=vacancy_rate,
                annual_amortizations=[annual_amortization],
                marginal_tax_rate=marginal_tax_rate,
                tax=RentalTax(**tax.model_dump()) if tax else RentalTax(),
                projection=projection.model_dump() if projection else None,
                target_coc=target_coc,
                buyer=buyer.model_dump() if buyer else None,
                financings=[
                    [loan.model_dump() for loan in loans] for loans in financings or []
                ],
            )
        )

    @registry.read("Forecast net worth", category="calculators")
    async def forecast_net_worth(
        target_date: Annotated[date, Field(description="Future date to forecast.")],
        avg_annual_market_increase: Annotated[
            Optional[Decimal],
            Field(
                description="Expected yearly return of stocks and funds, as a fraction."
            ),
        ] = None,
        avg_annual_crypto_increase: Annotated[
            Optional[Decimal], Field(description="Expected yearly crypto return.")
        ] = None,
        avg_annual_commodity_increase: Annotated[
            Optional[Decimal], Field(description="Expected yearly commodity return.")
        ] = None,
        include_real_estate_taxes: bool = True,
        interest_withholding_rate: Annotated[
            Decimal,
            Field(
                ge=0,
                le=1,
                description="Withheld from the interests of the deposits, factoring and real estate crowdfunding that mature, as a fraction. The default is the one of Spain.",
            ),
        ] = Decimal("0.19"),
    ):
        """Forecast the net worth and cash at a future date, applying periodic and pending flows, contributions, loan amortizations, fixed income maturities, real estate appreciation and the given expected returns."""
        return await ucs.forecast.execute(
            ForecastRequest(
                target_date=target_date,
                avg_annual_market_increase=_dezimal(avg_annual_market_increase),
                avg_annual_crypto_increase=_dezimal(avg_annual_crypto_increase)
                or Dezimal(0),
                avg_annual_commodity_increase=_dezimal(avg_annual_commodity_increase)
                or Dezimal(0),
                include_real_estate_taxes=include_real_estate_taxes,
                interest_withholding_rate=_dezimal(interest_withholding_rate),
            )
        )
