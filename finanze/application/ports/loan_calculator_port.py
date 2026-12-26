import abc
from datetime import date

from domain.dezimal import Dezimal
from domain.global_position import InstallmentFrequency
from domain.loan_calculator import (
    LoanCalculationParams,
    LoanCalculationResult,
    LoanPayment,
    LoanPaymentsParams,
)


class LoanCalculatorPort(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    async def calculate(self, params: LoanCalculationParams) -> LoanCalculationResult:
        raise NotImplementedError

    @abc.abstractmethod
    def next_installment_date(
        self, start: date, end: date, frequency: InstallmentFrequency, today: date
    ) -> date:
        raise NotImplementedError

    @abc.abstractmethod
    def installment(
        self, principal: Dezimal, period_rate: Dezimal, payments: int
    ) -> Dezimal:
        raise NotImplementedError

    @abc.abstractmethod
    def payments(
        self, loan: LoanPaymentsParams, after: date, until: date
    ) -> list[LoanPayment]:
        raise NotImplementedError
