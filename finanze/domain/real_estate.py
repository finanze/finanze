from datetime import date, datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency, PeriodicFlow
from domain.file_upload import FileUpload
from domain.global_position import (
    INSTALLMENT_TO_FLOW_FREQ,
    InterestType,
    Loan,
    LoanType,
)
from domain.rental_calculator import (
    RentalAnalysis,
    RentalCost,
    RentalFlow,
    RentalLoan,
    RentalParams,
    RentalTax,
)
from pydantic.dataclasses import dataclass


class RealEstateFlowSubtype(str, Enum):
    LOAN = "LOAN"
    SUPPLY = "SUPPLY"
    COST = "COST"
    RENT = "RENT"


@dataclass
class LoanPayload:
    type: LoanType
    loan_amount: Optional[Dezimal]
    interest_rate: Dezimal
    euribor_rate: Optional[Dezimal]
    interest_type: InterestType
    fixed_years: Optional[int]
    principal_outstanding: Dezimal
    monthly_interests: Optional[Dezimal] = None
    fixed_interest_rate: Optional[Dezimal] = None


@dataclass
class RentPayload:
    pass


@dataclass
class SupplyPayload:
    tax_deductible: bool = False


@dataclass
class CostPayload:
    tax_deductible: bool = False


RealEstateFlowPayload = LoanPayload | RentPayload | SupplyPayload | CostPayload


@dataclass
class RealEstateFlow:
    periodic_flow_id: Optional[UUID]
    periodic_flow: Optional[PeriodicFlow]
    flow_subtype: RealEstateFlowSubtype
    description: str
    payload: RealEstateFlowPayload
    linked_loan_hash: Optional[str] = None
    outdated_since: Optional[date] = None


@dataclass
class PurchaseExpense:
    concept: str
    amount: Dezimal
    description: Optional[str]


@dataclass
class Valuation:
    date: date
    amount: Dezimal
    notes: Optional[str]
    market_value: bool = False


@dataclass
class Location:
    address: Optional[str] = None
    cadastral_reference: Optional[str] = None


@dataclass
class BasicInfo:
    name: str
    is_residence: bool
    is_rented: bool
    bathrooms: Optional[int] = None
    bedrooms: Optional[int] = None
    photo_url: Optional[str] = None


@dataclass
class PurchaseInfo:
    date: date
    price: Dezimal
    expenses: List[PurchaseExpense]


@dataclass
class ValuationInfo:
    estimated_market_value: Dezimal
    valuations: List[Valuation]
    annual_appreciation: Optional[Dezimal] = None


def latest_market_value_amount(valuation_info: ValuationInfo) -> Optional[Dezimal]:
    market_valuations = [v for v in valuation_info.valuations if v.market_value]
    if not market_valuations:
        return None
    return max(market_valuations, key=lambda v: v.date).amount


@dataclass
class Amortization:
    concept: str
    base_amount: Dezimal
    amount: Dezimal
    percentage: Dezimal


@dataclass
class RentalData:
    amortizations: List[Amortization]
    marginal_tax_rate: Optional[Dezimal] = None
    vacancy_rate: Optional[Dezimal] = None
    tax: Optional[RentalTax] = None


@dataclass
class RealEstate:
    id: Optional[UUID]
    basic_info: BasicInfo
    location: Location
    purchase_info: PurchaseInfo
    valuation_info: ValuationInfo
    flows: List[RealEstateFlow]
    currency: str
    rental_data: Optional[RentalData]
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    analysis: Optional[RentalAnalysis] = None

    @property
    def linked_loan_hashes(self) -> set[str]:
        return {
            flow.linked_loan_hash
            for flow in self.flows
            if flow.flow_subtype == RealEstateFlowSubtype.LOAN and flow.linked_loan_hash
        }

    def update_linked_loans(self, loans_by_hash: dict[str, Loan]) -> None:
        for flow in self.flows:
            loan = loans_by_hash.get(flow.linked_loan_hash)
            if flow.flow_subtype != RealEstateFlowSubtype.LOAN or not loan:
                continue
            if flow.periodic_flow:
                flow.periodic_flow.amount = loan.current_installment
                flow.periodic_flow.currency = loan.currency
                flow.periodic_flow.frequency = INSTALLMENT_TO_FLOW_FREQ.get(
                    loan.installment_frequency, FlowFrequency.MONTHLY
                )
                flow.periodic_flow.since = loan.creation
                flow.periodic_flow.until = loan.maturity
            flow.payload = LoanPayload(
                type=loan.type,
                loan_amount=loan.loan_amount,
                interest_rate=loan.interest_rate,
                euribor_rate=loan.euribor_rate,
                interest_type=loan.interest_type,
                fixed_years=loan.fixed_years,
                fixed_interest_rate=loan.fixed_interest_rate,
                principal_outstanding=loan.principal_outstanding,
                monthly_interests=loan.installment_interests,
            )

    def rental_params(self) -> RentalParams:
        rents: list[RentalFlow] = []
        costs: list[RentalCost] = []
        loans: list[RentalLoan] = []
        for flow in self.flows:
            payment = flow.periodic_flow
            common = (
                {
                    "amount": payment.amount,
                    "frequency": payment.frequency,
                    "currency": payment.currency,
                    "enabled": payment.enabled,
                    "since": payment.since,
                    "until": payment.until,
                }
                if payment
                else {"amount": Dezimal(0), "enabled": False}
            )
            if flow.flow_subtype == RealEstateFlowSubtype.RENT:
                rents.append(RentalFlow(**common))
            elif flow.flow_subtype == RealEstateFlowSubtype.LOAN:
                loans.append(
                    RentalLoan(
                        **common,
                        loan_amount=flow.payload.loan_amount,
                        principal_outstanding=flow.payload.principal_outstanding,
                        installment_interests=flow.payload.monthly_interests,
                        interest_rate=flow.payload.interest_rate,
                        interest_type=flow.payload.interest_type,
                        euribor_rate=flow.payload.euribor_rate,
                        fixed_years=flow.payload.fixed_years,
                        fixed_interest_rate=flow.payload.fixed_interest_rate,
                    )
                )
            else:
                costs.append(
                    RentalCost(**common, tax_deductible=flow.payload.tax_deductible)
                )
        rental_data = self.rental_data
        return RentalParams(
            currency=self.currency,
            purchase_price=self.purchase_info.price,
            purchase_expenses=[e.amount for e in self.purchase_info.expenses],
            market_value=self.valuation_info.estimated_market_value,
            rents=rents,
            costs=costs,
            loans=loans,
            vacancy_rate=rental_data.vacancy_rate if rental_data else None,
            annual_amortizations=[a.amount for a in rental_data.amortizations]
            if rental_data
            else [],
            marginal_tax_rate=rental_data.marginal_tax_rate if rental_data else None,
            tax=(rental_data and rental_data.tax) or RentalTax(),
        )


@dataclass
class CreateRealEstateRequest:
    real_estate: RealEstate
    photo: Optional[FileUpload]


@dataclass
class UpdateRealEstateRequest:
    real_estate: RealEstate
    remove_unassigned_flows: bool
    photo: Optional[FileUpload]


@dataclass
class DeleteRealEstateRequest:
    id: Optional[UUID]
    remove_related_flows: bool
