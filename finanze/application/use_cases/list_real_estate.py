import logging
from datetime import date

from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.position_port import PositionPort
from application.ports.real_estate_port import RealEstatePort
from application.ports.rental_calculator_port import RentalCalculatorPort
from application.use_cases.get_periodic_flows import (
    frequency_delta_map,
    get_next_date,
)
from dateutil.relativedelta import relativedelta
from domain.earnings_expenses import FlowFrequency
from domain.exception.exceptions import CalculationInputError
from domain.global_position import INSTALLMENT_TO_FLOW_FREQ
from domain.real_estate import (
    LoanPayload,
    RealEstate,
    RealEstateFlow,
    RealEstateFlowSubtype,
)
from domain.use_cases.list_real_estate import ListRealEstate

PAYMENT_PERIODS = {
    FlowFrequency.DAILY: relativedelta(days=1),
    FlowFrequency.WEEKLY: relativedelta(weeks=1),
    FlowFrequency.BIWEEKLY: relativedelta(weeks=2),
    FlowFrequency.SEMIMONTHLY: relativedelta(days=15),
    **frequency_delta_map,
}


class ListRealEstateImpl(ListRealEstate):
    def __init__(
        self,
        real_estate_port: RealEstatePort,
        position_port: PositionPort,
        rental_calculator: RentalCalculatorPort,
        exchange_rate_storage: ExchangeRateStorage,
    ):
        self._real_estate_port = real_estate_port
        self._position_port = position_port
        self._rental_calculator = rental_calculator
        self._exchange_rate_storage = exchange_rate_storage

        self._log = logging.getLogger(__name__)

    async def execute(self) -> list[RealEstate]:
        entries = await self._real_estate_port.get_all()

        for entry in entries:
            for flow in entry.flows:
                if flow.periodic_flow:
                    flow.periodic_flow.next_date = get_next_date(flow.periodic_flow)

        await self._inject_linked_loans(entries)
        self._flag_outdated_loans(entries)
        await self._analyze(entries)

        return entries

    async def _analyze(self, entries: list[RealEstate]):
        params = [entry.rental_params() for entry in entries]
        rates = (
            await self._exchange_rate_storage.get()
            if any(p.has_foreign_currency for p in params)
            else {}
        )
        for entry, entry_params in zip(entries, params):
            try:
                entry.analysis = self._rental_calculator.analyze(entry_params, rates)
            except CalculationInputError as e:
                self._log.warning(f"Real estate {entry.id} left without analysis: {e}")

    def _flag_outdated_loans(self, entries: list[RealEstate]):
        today = date.today()
        for entry in entries:
            saved_at = entry.updated_at or entry.created_at
            if saved_at is None:
                continue
            for flow in entry.flows:
                if self._is_outdated(flow, saved_at.date(), today):
                    flow.outdated_since = saved_at.date()

    @staticmethod
    def _is_outdated(flow: RealEstateFlow, saved_on: date, today: date) -> bool:
        """The debt of a loan with no linked position stays as it was typed, so
        it is old once a whole payment period goes by after the last save."""
        payment = flow.periodic_flow
        if (
            flow.flow_subtype != RealEstateFlowSubtype.LOAN
            or flow.linked_loan_hash
            or not payment
            or not payment.enabled
            or flow.payload.principal_outstanding <= 0
        ):
            return False
        first_unseen = max(saved_on, payment.since) + PAYMENT_PERIODS[payment.frequency]
        return first_unseen <= min(today, payment.until or today)

    async def _inject_linked_loans(self, entries: list[RealEstate]):
        hashes = []
        for entry in entries:
            for flow in entry.flows:
                if (
                    flow.flow_subtype == RealEstateFlowSubtype.LOAN
                    and flow.linked_loan_hash
                ):
                    hashes.append(flow.linked_loan_hash)

        if not hashes:
            return

        loans_by_hash = await self._position_port.get_loans_by_hash(list(set(hashes)))

        for entry in entries:
            for flow in entry.flows:
                if (
                    flow.flow_subtype == RealEstateFlowSubtype.LOAN
                    and flow.linked_loan_hash
                ):
                    loan = loans_by_hash.get(flow.linked_loan_hash)
                    if loan:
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
