from dataclasses import dataclass
from datetime import date
from typing import Optional

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.global_position import InstallmentFrequency, InterestType


@dataclass
class LoanCalculationParams:
    loan_amount: Optional[Dezimal]
    interest_rate: Dezimal
    interest_type: InterestType
    euribor_rate: Optional[Dezimal]
    fixed_years: Optional[int]
    start: date
    end: date
    principal_outstanding: Optional[Dezimal]
    fixed_interest_rate: Optional[Dezimal] = None
    installment_frequency: InstallmentFrequency = InstallmentFrequency.MONTHLY
    tracking_ref_outstanding: Optional[Dezimal] = None
    tracking_ref_date: Optional[date] = None


@dataclass
class LoanCalculationResult:
    current_installment_payment: Optional[Dezimal]
    current_installment_interests: Optional[Dezimal]
    principal_outstanding: Optional[Dezimal]
    installment_date: Optional[date] = None


@dataclass
class LoanPaymentsParams:
    """A loan as it stands today. Without an outstanding principal the
    installment is still paid, but nothing is known about the debt."""

    installment: Dezimal
    frequency: FlowFrequency
    start: date
    end: Optional[date] = None
    principal_outstanding: Optional[Dezimal] = None
    installment_interests: Optional[Dezimal] = None
    interest_rate: Optional[Dezimal] = None
    interest_type: InterestType = InterestType.FIXED
    euribor_rate: Optional[Dezimal] = None
    fixed_years: Optional[int] = None
    fixed_interest_rate: Optional[Dezimal] = None


@dataclass
class LoanPayment:
    date: date
    amount: Dezimal
    interests: Dezimal
    outstanding: Dezimal
