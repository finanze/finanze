from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.relativedelta import relativedelta
from dateutil.tz import tzlocal

from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.position_port import PositionPort
from application.ports.real_estate_port import RealEstatePort
from application.use_cases.list_real_estate import ListRealEstateImpl
from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency, FlowType, PeriodicFlow
from domain.global_position import (
    InstallmentFrequency,
    InterestType,
    Loan,
    LoanType,
)
from domain.real_estate import (
    Amortization,
    BasicInfo,
    CostPayload,
    LoanPayload,
    Location,
    PurchaseExpense,
    PurchaseInfo,
    RealEstate,
    RealEstateFlow,
    RealEstateFlowSubtype,
    RentalData,
    RentPayload,
    SupplyPayload,
    ValuationInfo,
)
from infrastructure.calculations.loan_calculator import LoanCalculator
from infrastructure.calculations.rental_calculator import RentalCalculator

NOW = datetime.now(tzlocal())
TODAY = date.today()


def _flow(subtype, amount, payload, linked_loan_hash=None, **overrides):
    return RealEstateFlow(
        periodic_flow_id=uuid4(),
        periodic_flow=PeriodicFlow(
            **{
                "id": uuid4(),
                "name": subtype.value,
                "amount": Dezimal(amount),
                "currency": "EUR",
                "flow_type": FlowType.EXPENSE,
                "frequency": FlowFrequency.MONTHLY,
                "category": None,
                "enabled": True,
                "since": date(2020, 1, 5),
                "until": None,
                "icon": None,
                **overrides,
            }
        ),
        flow_subtype=subtype,
        description=subtype.value,
        payload=payload,
        linked_loan_hash=linked_loan_hash,
    )


def _loan_payload(outstanding=130000):
    return LoanPayload(
        type=LoanType.MORTGAGE,
        loan_amount=Dezimal(140000),
        interest_rate=Dezimal("0.023"),
        euribor_rate=None,
        interest_type=InterestType.FIXED,
        fixed_years=None,
        principal_outstanding=Dezimal(outstanding),
        monthly_interests=Dezimal(250),
    )


def _loan_flow(outstanding=130000, **overrides):
    return _flow(
        RealEstateFlowSubtype.LOAN, 600, _loan_payload(outstanding), **overrides
    )


def _property(flows, saved_at=NOW, updated=True, rental_data=None):
    return RealEstate(
        id=uuid4(),
        basic_info=BasicInfo(name="Flat", is_residence=False, is_rented=True),
        location=Location(),
        purchase_info=PurchaseInfo(
            date=date(2020, 1, 5),
            price=Dezimal(180000),
            expenses=[PurchaseExpense("Tax", Dezimal(18000), None)],
        ),
        valuation_info=ValuationInfo(Dezimal(200000), []),
        flows=flows,
        currency="EUR",
        rental_data=rental_data,
        created_at=NOW - timedelta(days=2000) if updated else saved_at,
        updated_at=saved_at if updated else None,
    )


def _build(entries, loans=None, rates=None):
    real_estate_port = AsyncMock(spec=RealEstatePort)
    real_estate_port.get_all.return_value = entries
    position_port = AsyncMock(spec=PositionPort)
    position_port.get_loans_by_hash.return_value = loans or {}
    rate_storage = AsyncMock(spec=ExchangeRateStorage)
    rate_storage.get.return_value = rates or {}
    uc = ListRealEstateImpl(
        real_estate_port,
        position_port,
        RentalCalculator(LoanCalculator()),
        rate_storage,
    )
    return uc, rate_storage


class TestAnalysis:
    @pytest.mark.asyncio
    async def test_every_property_carries_its_figures(self):
        rental_data = RentalData(
            amortizations=[
                Amortization("3%", Dezimal(66666), Dezimal(2000), Dezimal(3))
            ],
            marginal_tax_rate=Dezimal("0.3"),
            vacancy_rate=Dezimal("0.05"),
        )
        rented = _property(
            [
                _flow(RealEstateFlowSubtype.RENT, 1000, RentPayload()),
                _flow(RealEstateFlowSubtype.COST, 60, CostPayload(tax_deductible=True)),
                _flow(RealEstateFlowSubtype.SUPPLY, 30, SupplyPayload()),
                _loan_flow(),
            ],
            rental_data=rental_data,
        )
        uc, rate_storage = _build([rented, _property([])])

        [first, second] = await uc.execute()

        assert first.analysis.own_capital == 58000
        assert first.analysis.equity == 70000
        assert first.analysis.full_occupancy.cashflow == 310
        assert first.analysis.with_vacancy.cashflow == 260
        # 60 + 250 + 2000 / 12: the supply is not deductible
        assert float(first.analysis.full_occupancy.tax_deductible) == pytest.approx(
            476.6667, abs=0.001
        )
        assert second.analysis.own_capital == 198000
        assert second.analysis.full_occupancy.cashflow == 0
        rate_storage.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_linked_loan_uses_its_own_frequency_and_currency(self):
        loan = Loan(
            id=uuid4(),
            type=LoanType.MORTGAGE,
            currency="USD",
            current_installment=Dezimal(2250),
            interest_rate=Dezimal("0.023"),
            loan_amount=Dezimal(175000),
            creation=date(2020, 1, 5),
            maturity=TODAY + timedelta(days=5000),
            principal_outstanding=Dezimal(162500),
            installment_frequency=InstallmentFrequency.QUARTERLY,
            installment_interests=Dezimal("937.5"),
            hash="h",
        )
        entry = _property(
            [
                _flow(RealEstateFlowSubtype.RENT, 1000, RentPayload()),
                _loan_flow(0, linked_loan_hash="h"),
            ]
        )
        uc, rate_storage = _build(
            [entry], {"h": loan}, {"EUR": {"USD": Dezimal("1.25")}}
        )

        [result] = await uc.execute()

        assert result.analysis.debt == 130000
        assert result.analysis.financed == 140000
        assert float(result.analysis.full_occupancy.cashflow) == pytest.approx(400)
        rate_storage.get.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_a_missing_exchange_rate_only_leaves_that_property_without_figures(
        self,
    ):
        foreign = _property([_loan_flow(currency="USD")])
        uc, _ = _build([foreign, _property([])])

        [first, second] = await uc.execute()

        assert first.analysis is None
        assert second.analysis is not None


class TestOutdatedLoans:
    async def _outdated_since(self, flow, saved_at, updated=True, loans=None):
        uc, _ = _build([_property([flow], saved_at, updated)], loans)
        [result] = await uc.execute()
        return result.flows[0].outdated_since

    @pytest.mark.asyncio
    @pytest.mark.parametrize("updated", [True, False])
    async def test_old_once_a_whole_period_goes_by(self, updated):
        saved_at = NOW - relativedelta(months=1)

        assert (
            await self._outdated_since(_loan_flow(), saved_at, updated)
            == saved_at.date()
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "loan, saved_at",
        [
            (_loan_flow(), NOW - timedelta(days=20)),
            (
                _loan_flow(frequency=FlowFrequency.QUARTERLY),
                NOW - timedelta(days=60),
            ),
            (_loan_flow(enabled=False), NOW - timedelta(days=400)),
            (_loan_flow(0), NOW - timedelta(days=400)),
            (
                _loan_flow(since=TODAY + timedelta(days=30)),
                NOW - timedelta(days=400),
            ),
            (
                _loan_flow(until=TODAY - timedelta(days=500)),
                NOW - timedelta(days=400),
            ),
            (_flow(RealEstateFlowSubtype.RENT, 1, RentPayload()), NOW - timedelta(400)),
        ],
    )
    async def test_not_old(self, loan, saved_at):
        assert await self._outdated_since(loan, saved_at) is None

    @pytest.mark.asyncio
    async def test_a_loan_that_ended_after_the_last_save_is_old(self):
        saved_at = NOW - timedelta(days=400)
        loan = _loan_flow(until=TODAY - timedelta(days=30))

        assert await self._outdated_since(loan, saved_at) == saved_at.date()

    @pytest.mark.asyncio
    async def test_linked_loans_are_always_fresh(self):
        loan = _loan_flow(linked_loan_hash="h")

        assert await self._outdated_since(loan, NOW - timedelta(days=400)) is None
