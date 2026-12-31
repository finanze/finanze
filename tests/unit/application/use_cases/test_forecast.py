from datetime import date, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.relativedelta import relativedelta

from application.ports.auto_contributions_port import AutoContributionsPort
from application.ports.entity_port import EntityPort
from application.ports.exchange_rate_storage import ExchangeRateStorage
from application.ports.pending_flow_port import PendingFlowPort
from application.ports.periodic_flow_port import PeriodicFlowPort
from application.ports.position_port import PositionPort
from application.ports.real_estate_port import RealEstatePort
from application.use_cases.forecast import ForecastImpl
from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency, FlowType, PeriodicFlow
from domain.entity import Entity, EntityOrigin, EntityType
from domain.fetch_record import DataSource
from domain.forecast import ForecastRequest
from domain.global_position import (
    AlternativeCategory,
    AlternativeDetail,
    AlternativeInfo,
    AlternativeInterestPayment,
    AlternativeInvestments,
    AlternativeStructure,
    Deposit,
    Deposits,
    FactoringDetail,
    FactoringInvestments,
    GlobalPosition,
    InstallmentFrequency,
    InterestType,
    Loan,
    Loans,
    LoanType,
    ProductType,
    RealEstateCFDetail,
    RealEstateCFInvestments,
)
from domain.real_estate import (
    Amortization,
    BasicInfo,
    CostPayload,
    LoanPayload,
    Location,
    PurchaseInfo,
    RealEstate,
    RealEstateFlow,
    RealEstateFlowSubtype,
    RentalData,
    RentPayload,
    ValuationInfo,
)
from infrastructure.calculations.loan_calculator import LoanCalculator
from infrastructure.calculations.rental_calculator import RentalCalculator


def _entity():
    return Entity(
        id=uuid4(),
        name="TestEntity",
        natural_id="test",
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )


def _gp_with_recf(entries: list[RealEstateCFDetail]) -> GlobalPosition:
    return GlobalPosition(
        id=uuid4(),
        entity=_entity(),
        products={ProductType.REAL_ESTATE_CF: RealEstateCFInvestments(entries=entries)},
    )


def _recf(
    maturity: date,
    amount: Dezimal = Dezimal(1000),
    interest_rate: Dezimal = Dezimal("0.10"),
    extended_maturity: date | None = None,
    extended_interest_rate: Dezimal | None = None,
) -> RealEstateCFDetail:
    return RealEstateCFDetail(
        id=uuid4(),
        name="Project",
        amount=amount,
        pending_amount=amount,
        currency="EUR",
        interest_rate=interest_rate,
        start=datetime(2024, 1, 1),
        maturity=maturity,
        type="EQUITY",
        state="ACTIVE",
        extended_maturity=extended_maturity,
        extended_interest_rate=extended_interest_rate,
        source=DataSource.REAL,
    )


def _forecast_impl(**ports) -> ForecastImpl:
    loan_calculator = LoanCalculator()
    return ForecastImpl(
        **{
            "position_port": None,
            "auto_contributions_port": None,
            "periodic_flow_port": None,
            "pending_flow_port": None,
            "real_estate_port": None,
            "entity_port": None,
            "rental_calculator": RentalCalculator(loan_calculator),
            "loan_calculator": loan_calculator,
            "exchange_rate_storage": None,
            **ports,
        }
    )


class TestLiquidateRecf:
    def test_no_extended_maturity_liquidated_when_past(self):
        entry = _recf(maturity=date(2026, 3, 1))
        gp = _gp_with_recf([entry])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 4, 10), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 0
        assert "EUR" in cash_delta

    def test_no_extended_maturity_kept_when_future(self):
        entry = _recf(maturity=date(2026, 6, 1))
        gp = _gp_with_recf([entry])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 4, 10), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 1
        assert cash_delta == {}

    def test_extended_maturity_future_keeps_entry(self):
        entry = _recf(
            maturity=date(2026, 5, 15),
            extended_maturity=date(2026, 8, 15),
        )
        gp = _gp_with_recf([entry])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 7, 1), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 1
        assert cash_delta == {}

    def test_extended_maturity_also_past_liquidates(self):
        entry = _recf(
            maturity=date(2026, 5, 15),
            extended_maturity=date(2026, 8, 15),
        )
        gp = _gp_with_recf([entry])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 9, 1), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 0
        assert "EUR" in cash_delta

    def test_extended_maturity_before_original_ignored(self):
        entry = _recf(
            maturity=date(2026, 8, 15),
            extended_maturity=date(2026, 5, 1),
        )
        gp = _gp_with_recf([entry])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 7, 1), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 1
        assert cash_delta == {}

    def test_mixed_entries_partial_liquidation(self):
        kept = _recf(
            maturity=date(2026, 5, 15),
            extended_maturity=date(2026, 8, 15),
        )
        liquidated = _recf(maturity=date(2026, 3, 1))
        gp = _gp_with_recf([kept, liquidated])
        cash_delta = {}

        _forecast_impl()._liquidate_recf(gp, date(2026, 6, 1), Dezimal(0), cash_delta)

        assert len(gp.products[ProductType.REAL_ESTATE_CF].entries) == 1
        assert gp.products[ProductType.REAL_ESTATE_CF].entries[0] is kept
        assert "EUR" in cash_delta


class TestLiquidateAlternatives:
    @staticmethod
    def _run(target, **changes):
        entry = AlternativeDetail(
            **{
                "id": uuid4(),
                "name": "A Film",
                "structure": AlternativeStructure.LENDING,
                "category": AlternativeCategory.AUDIOVISUAL,
                "amount": Dezimal(1000),
                "pending_amount": Dezimal(600),
                "currency": "EUR",
                "start": datetime(2025, 3, 1),
                "interest_rate": Dezimal("0.10"),
                "profitability": Dezimal("0.10"),
                "maturity": date(2026, 3, 1),
                **changes,
            }
        )
        gp = GlobalPosition(
            id=uuid4(),
            entity=_entity(),
            products={ProductType.ALTERNATIVE: AlternativeInvestments([entry])},
        )
        cash_delta = {}
        _forecast_impl()._liquidate_alternatives(
            gp, target, Dezimal("0.19"), cash_delta
        )
        return gp.products[ProductType.ALTERNATIVE].entries, cash_delta

    def test_a_loan_is_collected_when_it_ends(self):
        entries, cash = self._run(date(2026, 3, 1))

        assert entries == []
        assert cash == {"EUR": Dezimal("648.6")}

    def test_interest_paid_along_the_way_only_counts_from_today(self):
        maturity = date.today() + relativedelta(days=73)

        _, cash = self._run(
            maturity,
            start=datetime(2020, 1, 1),
            maturity=maturity,
            profitability=None,
            info=AlternativeInfo(interest_payment=AlternativeInterestPayment.QUARTERLY),
        )

        # 600 lent at 10% for a fifth of a year, minus 19% of taxes
        assert cash == {"EUR": Dezimal("609.72")}

    @pytest.mark.parametrize(
        "target, changes",
        [
            (date(2026, 2, 28), {}),
            (date(2030, 1, 1), {"maturity": None}),
            (date(2030, 1, 1), {"structure": AlternativeStructure.EQUITY}),
        ],
    )
    def test_everything_else_is_kept(self, target, changes):
        entries, cash = self._run(target, **changes)

        assert len(entries) == 1
        assert cash == {}


class TestInterestWithholding:
    async def _cash(self, **request):
        target = date.today() + relativedelta(months=6)
        due = dict(
            id=uuid4(),
            name="Due",
            amount=Dezimal(1000),
            currency="EUR",
            interest_rate=Dezimal("0.10"),
            maturity=target - relativedelta(days=1),
        )
        started = datetime.now() - relativedelta(years=1)
        deposit = Deposit(**due, creation=started, expected_interests=Dezimal(100))
        factoring = FactoringDetail(**due, start=started, type="LOAN", state="ACTIVE")
        crowdfunding = _recf(maturity=due["maturity"])
        factoring.profitability = crowdfunding.profitability = Dezimal("0.10")
        products = {
            ProductType.DEPOSIT: Deposits([deposit]),
            ProductType.FACTORING: FactoringInvestments([factoring]),
            ProductType.REAL_ESTATE_CF: RealEstateCFInvestments([crowdfunding]),
        }
        entity = _entity()
        ports = {
            "position_port": AsyncMock(spec=PositionPort),
            "auto_contributions_port": AsyncMock(spec=AutoContributionsPort),
            "periodic_flow_port": AsyncMock(spec=PeriodicFlowPort),
            "pending_flow_port": AsyncMock(spec=PendingFlowPort),
            "real_estate_port": AsyncMock(spec=RealEstatePort),
            "entity_port": AsyncMock(spec=EntityPort),
        }
        ports["position_port"].get_last_grouped_by_entity.return_value = {
            entity: GlobalPosition(id=uuid4(), entity=entity, products=products)
        }
        ports["auto_contributions_port"].get_all_grouped_by_entity.return_value = {}
        ports["periodic_flow_port"].get_all.return_value = []
        ports["pending_flow_port"].get_all.return_value = []
        ports["real_estate_port"].get_all.return_value = []
        ports["entity_port"].get_disabled_entities.return_value = []

        result = await _forecast_impl(**ports).execute(
            ForecastRequest(target_date=target, **request)
        )
        (cash,) = result.cash_delta
        return cash.amount

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "rate, expected",
        [("0.19", "3243"), ("0.314", "3205.8"), ("0", "3300"), ("1", "3000")],
    )
    async def test_is_taken_from_all_that_matures(self, rate, expected):
        cash = await self._cash(interest_withholding_rate=Dezimal(rate))

        assert cash == Dezimal(expected)

    @pytest.mark.asyncio
    async def test_is_the_one_of_spain_when_not_told(self):
        assert await self._cash() == Dezimal(3243)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("rate", ["-0.01", "19"])
    async def test_has_to_be_a_fraction(self, rate):
        with pytest.raises(ValueError, match="interest_withholding_rate"):
            await self._cash(interest_withholding_rate=Dezimal(rate))


def _loan(
    *,
    outstanding: Dezimal = Dezimal(1200),
    loan_amount: Dezimal = Dezimal(2000),
    installment: Dezimal = Dezimal(100),
    interest_rate: Dezimal = Dezimal(0),
    interest_type: InterestType = InterestType.FIXED,
    creation: date = date(2020, 1, 1),
    loan_hash: str = "",
    **overrides,
) -> Loan:
    return Loan(
        **{
            "id": uuid4(),
            "type": LoanType.STANDARD,
            "currency": "EUR",
            "current_installment": installment,
            "interest_rate": interest_rate,
            "loan_amount": loan_amount,
            "creation": creation,
            "maturity": date(2035, 1, 1),
            "principal_outstanding": outstanding,
            "interest_type": interest_type,
            "hash": loan_hash,
            "source": DataSource.REAL,
            **overrides,
        }
    )


def _gp_with_loans(loans: list[Loan]) -> GlobalPosition:
    return GlobalPosition(
        id=uuid4(),
        entity=_entity(),
        products={ProductType.LOAN: Loans(entries=loans)},
    )


class TestAmortizeStandaloneLoans:
    def test_zero_interest_loan_amortized(self):
        loan = _loan(loan_hash="abc")
        gp = _gp_with_loans([loan])
        positions = {"e1": gp}

        _forecast_impl()._amortize_standalone_loans(
            positions, set(), date(2024, 7, 1), date(2024, 1, 1)
        )

        # 6 months * 100, no interest -> 1200 - 600 = 600
        assert loan.principal_outstanding == Dezimal(600)
        assert loan.principal_paid == Dezimal(1400)

    def test_linked_loan_skipped(self):
        loan = _loan(loan_hash="linked-hash")
        gp = _gp_with_loans([loan])
        positions = {"e1": gp}

        _forecast_impl()._amortize_standalone_loans(
            positions, {"linked-hash"}, date(2024, 7, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(1200)

    def test_past_target_leaves_loan_unchanged(self):
        loan = _loan(loan_hash="abc")
        gp = _gp_with_loans([loan])
        positions = {"e1": gp}

        _forecast_impl()._amortize_standalone_loans(
            positions, set(), date(2024, 1, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(1200)

    def test_outstanding_capped_at_zero(self):
        loan = _loan(outstanding=Dezimal(150), loan_amount=Dezimal(2000))
        gp = _gp_with_loans([loan])
        positions = {"e1": gp}

        _forecast_impl()._amortize_standalone_loans(
            positions, set(), date(2025, 1, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(0)
        assert loan.principal_paid == Dezimal(2000)

    def test_unhashed_loan_amortized(self):
        loan = _loan(loan_hash="")
        gp = _gp_with_loans([loan])
        positions = {str(gp.entity.id): gp}

        _forecast_impl()._amortize_standalone_loans(
            positions, set(), date(2024, 7, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(600)

    def test_quarterly_installments(self):
        loan = _loan(installment_frequency=InstallmentFrequency.QUARTERLY)

        _forecast_impl()._amortize_standalone_loans(
            {"e1": _gp_with_loans([loan])}, set(), date(2024, 7, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(1000)

    def test_nothing_is_paid_after_maturity(self):
        loan = _loan(maturity=date(2024, 3, 1))

        _forecast_impl()._amortize_standalone_loans(
            {"e1": _gp_with_loans([loan])}, set(), date(2024, 7, 1), date(2024, 1, 1)
        )

        assert loan.principal_outstanding == Dezimal(1000)


class TestRealEstate:
    TODAY = date.today()
    LONG_AGO = date.today() - relativedelta(years=5)

    def _flow(self, subtype, amount, payload, linked_loan_hash=None, **overrides):
        flow = PeriodicFlow(
            **{
                "id": uuid4(),
                "name": subtype.value,
                "amount": Dezimal(amount),
                "currency": "EUR",
                "flow_type": FlowType.EARNING
                if subtype == RealEstateFlowSubtype.RENT
                else FlowType.EXPENSE,
                "frequency": FlowFrequency.MONTHLY,
                "category": None,
                "enabled": True,
                "since": self.LONG_AGO,
                "until": None,
                "icon": None,
                **overrides,
            }
        )
        return RealEstateFlow(
            flow.id, flow, subtype, subtype.value, payload, linked_loan_hash
        )

    def _rent(self, amount=1000, **overrides):
        return self._flow(
            RealEstateFlowSubtype.RENT, amount, RentPayload(), **overrides
        )

    def _cost(self, amount=60, **overrides):
        return self._flow(
            RealEstateFlowSubtype.COST, amount, CostPayload(True), **overrides
        )

    def _mortgage(self, amount=600, **overrides):
        payload = LoanPayload(
            type=LoanType.MORTGAGE,
            loan_amount=Dezimal(140000),
            interest_rate=Dezimal("0.024"),
            euribor_rate=None,
            interest_type=InterestType.FIXED,
            fixed_years=None,
            principal_outstanding=Dezimal(130000),
            monthly_interests=Dezimal(260),
        )
        return self._flow(RealEstateFlowSubtype.LOAN, amount, payload, **overrides)

    def _property(self, flows, currency="EUR", appreciation=None):
        return RealEstate(
            id=uuid4(),
            basic_info=BasicInfo(name="Flat", is_residence=False, is_rented=True),
            location=Location(),
            purchase_info=PurchaseInfo(self.LONG_AGO, Dezimal(180000), []),
            valuation_info=ValuationInfo(Dezimal(200000), [], appreciation),
            flows=flows,
            currency=currency,
            rental_data=RentalData(
                amortizations=[
                    Amortization("3%", Dezimal(66666), Dezimal(2000), Dezimal(3))
                ],
                marginal_tax_rate=Dezimal("0.3"),
                vacancy_rate=Dezimal("0.05"),
            ),
        )

    async def _forecast(
        self, properties, months=12, taxes=False, rates=None, loans=None, recurring=()
    ):
        self.real_estate_port = AsyncMock(spec=RealEstatePort)
        self.real_estate_port.get_all.return_value = properties
        position_port = AsyncMock(spec=PositionPort)
        position_port.get_last_grouped_by_entity.return_value = {}
        position_port.get_loans_by_hash.return_value = loans or {}
        periodic_flow_port = AsyncMock(spec=PeriodicFlowPort)
        periodic_flow_port.get_all.return_value = [
            *recurring,
            *(f.periodic_flow for p in properties for f in p.flows),
        ]
        pending_flow_port = AsyncMock(spec=PendingFlowPort)
        pending_flow_port.get_all.return_value = []
        contributions_port = AsyncMock(spec=AutoContributionsPort)
        contributions_port.get_all_grouped_by_entity.return_value = {}
        entity_port = AsyncMock(spec=EntityPort)
        entity_port.get_disabled_entities.return_value = []
        self.rate_storage = AsyncMock(spec=ExchangeRateStorage)
        self.rate_storage.get.return_value = rates or {}

        result = await _forecast_impl(
            position_port=position_port,
            auto_contributions_port=contributions_port,
            periodic_flow_port=periodic_flow_port,
            pending_flow_port=pending_flow_port,
            real_estate_port=self.real_estate_port,
            entity_port=entity_port,
            exchange_rate_storage=self.rate_storage,
        ).execute(
            ForecastRequest(
                target_date=self.TODAY + relativedelta(months=months),
                include_real_estate_taxes=taxes,
            )
        )
        return {c.currency: float(c.amount) for c in result.cash_delta}, (
            result.real_estate
        )

    @pytest.mark.asyncio
    async def test_cash_and_equity_of_a_year(self):
        cash, estates = await self._forecast(
            [self._property([self._rent(), self._cost(), self._mortgage()])]
        )

        assert cash == {"EUR": pytest.approx(12 * (950 - 60 - 600))}
        assert estates[0].equity_now == 70000
        assert estates[0].principal_outstanding_now == 130000
        assert float(estates[0].principal_outstanding_at_target) == pytest.approx(
            125874.82, abs=0.01
        )
        assert float(estates[0].equity_at_target) == pytest.approx(74125.18, abs=0.01)
        self.real_estate_port.get_all.assert_awaited_once()
        self.rate_storage.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_taxes_are_optional(self):
        flows = [self._rent(), self._cost(), self._mortgage()]

        cash, _ = await self._forecast([self._property(flows)], taxes=True)

        tax = (12 * 950 - 12 * 60 - 3074.82 - 2000) * 0.3
        assert cash["EUR"] == pytest.approx(3480 - tax, abs=0.01)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "flows, expected",
        [
            ({"rent": {"frequency": FlowFrequency.QUARTERLY}}, 3800 - 720 - 7200),
            ({"mortgage": {"frequency": FlowFrequency.QUARTERLY}}, 11400 - 720 - 2400),
            ({"rent": {"enabled": False}}, -720 - 7200),
            ({"cost": {"until": date.today() - relativedelta(days=1)}}, 11400 - 7200),
            (
                {"mortgage": {"until": date.today() + relativedelta(months=3)}},
                11400 - 720 - 1800,
            ),
            (
                {"rent": {"since": date.today() + relativedelta(months=7)}},
                6 * 950 - 720 - 7200,
            ),
        ],
    )
    async def test_only_counts_the_payments_that_happen(self, flows, expected):
        estate = self._property(
            [
                self._rent(**flows.get("rent", {})),
                self._cost(**flows.get("cost", {})),
                self._mortgage(**flows.get("mortgage", {})),
            ]
        )

        cash, _ = await self._forecast([estate])

        assert cash["EUR"] == pytest.approx(expected)

    @pytest.mark.asyncio
    async def test_uses_the_live_figures_of_a_linked_loan(self):
        estate = self._property([self._mortgage(linked_loan_hash="linked")])
        loan = _loan(
            outstanding=Dezimal(12000),
            loan_amount=Dezimal(20000),
            installment=Dezimal(300),
            maturity=self.TODAY + relativedelta(years=20),
            installment_frequency=InstallmentFrequency.QUARTERLY,
            loan_hash="linked",
        )

        cash, estates = await self._forecast([estate], loans={"linked": loan})

        assert cash == {"EUR": -1200}
        assert estates[0].principal_outstanding_now == 12000
        assert estates[0].principal_outstanding_at_target == 10800

    @pytest.mark.asyncio
    async def test_converts_a_loan_in_another_currency(self):
        estate = self._property([self._rent(), self._mortgage(currency="USD")])

        cash, estates = await self._forecast(
            [estate], rates={"EUR": {"USD": Dezimal("1.25")}}
        )

        assert cash == {"EUR": pytest.approx(11400 - 7200 / 1.25)}
        assert estates[0].principal_outstanding_now == 104000

    @pytest.mark.asyncio
    async def test_leaves_out_a_property_without_exchange_rate(self):
        known = self._property([self._rent()])
        unknown = self._property([self._rent(), self._mortgage(currency="XXX")])

        cash, estates = await self._forecast([unknown, known])

        assert [e.id for e in estates] == [known.id]
        assert cash == {"EUR": pytest.approx(11400)}

    @pytest.mark.asyncio
    async def test_keeps_each_property_in_its_currency(self):
        cash, estates = await self._forecast(
            [
                self._property([self._rent()]),
                self._property([self._rent(currency="USD")], currency="USD"),
            ]
        )

        assert cash == {"EUR": pytest.approx(11400), "USD": pytest.approx(11400)}
        assert [e.currency for e in estates] == ["EUR", "USD"]
        self.rate_storage.get.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_value_grows_with_its_appreciation(self):
        estate = self._property([], appreciation=Dezimal("0.12"))

        cash, estates = await self._forecast([estate], months=2)

        assert cash == {}
        assert estates[0].equity_now == 200000
        assert float(estates[0].equity_at_target) == pytest.approx(204020)

    @pytest.mark.asyncio
    async def test_recurring_flows_of_a_property_are_not_counted_twice(self):
        salary = self._rent(2000).periodic_flow

        cash, _ = await self._forecast(
            [self._property([self._rent()])], recurring=[salary]
        )

        assert cash == {"EUR": pytest.approx(24000 + 11400)}
