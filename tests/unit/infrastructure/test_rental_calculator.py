from datetime import date, timedelta

import pytest

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.exception.exceptions import CalculationInputError
from domain.rental_calculator import RentalCost, RentalFlow, RentalLoan, RentalParams
from infrastructure.calculations.rental_calculator import RentalCalculator

RATES = {"EUR": {"USD": Dezimal("1.25")}}
YESTERDAY = date.today() - timedelta(days=1)


def _params(**overrides) -> RentalParams:
    values = dict(
        currency="EUR",
        purchase_price=Dezimal(180000),
        purchase_expenses=[Dezimal(15000), Dezimal(3000)],
        market_value=Dezimal(200000),
        rents=[RentalFlow(Dezimal(1000))],
        costs=[
            RentalCost(Dezimal(60), tax_deductible=True),
            RentalCost(Dezimal(360), FlowFrequency.YEARLY, tax_deductible=True),
        ],
        loans=[_loan()],
        annual_amortizations=[Dezimal(2000)],
        marginal_tax_rate=Dezimal("0.3"),
    )
    return RentalParams(**{**values, **overrides})


def _loan(amount=600, interests=250, **overrides) -> RentalLoan:
    return RentalLoan(
        **{
            "amount": Dezimal(amount),
            "installment_interests": Dezimal(interests),
            "loan_amount": Dezimal(140000),
            "principal_outstanding": Dezimal(130000),
            **overrides,
        }
    )


def _analyze(params: RentalParams, rates=None):
    return RentalCalculator().analyze(params, rates or {})


def _approx(value, digits="0.0001"):
    return pytest.approx(float(value), abs=float(digits))


class TestInvestment:
    def test_totals(self):
        analysis = _analyze(_params())

        assert analysis.total_cost == 198000
        assert analysis.financed == 140000
        assert analysis.own_capital == 58000
        assert analysis.debt == 130000
        assert analysis.equity == 70000

    def test_several_loans_add_up_and_missing_figures_count_as_zero(self):
        analysis = _analyze(
            _params(
                loans=[_loan(), _loan(loan_amount=None, principal_outstanding=None)]
            )
        )

        assert analysis.financed == 140000
        assert analysis.debt == 130000


class TestReturns:
    def test_monthly_figures_and_rates(self):
        analysis = _analyze(_params())
        returns = analysis.full_occupancy

        assert analysis.total_expenses == 690
        assert returns.income == 1000
        assert returns.cashflow == 310
        # 60 + 30 costs, 250 interests and 2000 / 12 amortization
        assert float(returns.tax_deductible) == _approx(506.6667)
        assert float(returns.taxable_base) == _approx(493.3333)
        assert float(returns.tax) == _approx(148)
        assert float(returns.net_cashflow) == _approx(162)
        assert float(returns.roi) == _approx(910 * 12 / 198000)
        assert float(returns.coc) == _approx(310 * 12 / 58000)
        assert float(returns.coc_with_amortization) == _approx(660 * 12 / 58000)
        assert float(returns.net_coc) == _approx(162 * 12 / 58000)
        assert float(returns.roe) == _approx(310 * 12 / 70000)
        assert float(returns.payback_months) == _approx(58000 / 162)

    def test_without_tax_rate_the_taxed_figures_are_empty(self):
        returns = _analyze(_params(marginal_tax_rate=None)).full_occupancy

        assert returns.tax is None
        assert returns.net_cashflow is None
        assert returns.net_coc is None
        assert float(returns.payback_months) == _approx(58000 / 310)

    def test_a_zero_tax_rate_is_not_an_empty_one(self):
        returns = _analyze(_params(marginal_tax_rate=Dezimal(0))).full_occupancy

        assert returns.tax == 0
        assert returns.net_cashflow == returns.cashflow
        assert returns.net_coc == returns.coc

    def test_deductions_never_exceed_the_income(self):
        returns = _analyze(
            _params(annual_amortizations=[Dezimal(50000)])
        ).full_occupancy

        assert returns.tax_deductible == 1000
        assert returns.taxable_base == 0
        assert returns.tax == 0

    def test_rates_are_empty_when_nothing_was_invested(self):
        analysis = _analyze(_params(loans=[_loan(loan_amount=Dezimal(198000))]))

        assert analysis.own_capital == 0
        assert analysis.full_occupancy.coc is None
        assert analysis.full_occupancy.coc_with_amortization is None
        assert analysis.full_occupancy.net_coc is None
        assert analysis.full_occupancy.payback_months is None
        assert analysis.full_occupancy.roi is not None

    def test_roe_is_empty_with_no_equity(self):
        assert _analyze(_params(market_value=Dezimal(90000))).full_occupancy.roe is None

    def test_empty_params(self):
        analysis = _analyze(
            RentalParams(
                currency="EUR", purchase_price=Dezimal(0), market_value=Dezimal(0)
            )
        )

        assert analysis.full_occupancy.cashflow == 0
        assert analysis.full_occupancy.roi is None

    def test_a_losing_rental_never_pays_back(self):
        returns = _analyze(_params(rents=[RentalFlow(Dezimal(400))])).full_occupancy

        assert returns.cashflow == -290
        assert returns.payback_months is None


class TestVacancy:
    def test_gives_both_figures(self):
        analysis = _analyze(_params(vacancy_rate=Dezimal("0.05")))

        assert analysis.vacancy_rate == Dezimal("0.05")
        assert analysis.vacancy_loss == 50
        assert analysis.full_occupancy.cashflow == 310
        assert analysis.with_vacancy.income == 950
        assert analysis.with_vacancy.cashflow == 260
        assert float(analysis.with_vacancy.tax) == _approx(133)
        assert float(analysis.with_vacancy.coc) == _approx(260 * 12 / 58000)

    @pytest.mark.parametrize("rate", [None, Dezimal(0)])
    def test_nothing_to_count(self, rate):
        analysis = _analyze(_params(vacancy_rate=rate))

        assert analysis.vacancy_rate is None
        assert analysis.vacancy_loss is None
        assert analysis.with_vacancy is None

    def test_never_loses_more_than_the_rent(self):
        analysis = _analyze(_params(vacancy_rate=Dezimal("1.5")))

        assert analysis.vacancy_loss == 1000
        assert analysis.with_vacancy.income == 0


class TestFrequency:
    @pytest.mark.parametrize(
        "frequency, amount",
        [
            (FlowFrequency.DAILY, Dezimal(600) / 30),
            (FlowFrequency.WEEKLY, Dezimal(600) / Dezimal("4.33")),
            (FlowFrequency.BIWEEKLY, Dezimal(600) * 12 / 26),
            (FlowFrequency.SEMIMONTHLY, Dezimal(300)),
            (FlowFrequency.MONTHLY, Dezimal(600)),
            (FlowFrequency.EVERY_TWO_MONTHS, Dezimal(1200)),
            (FlowFrequency.QUARTERLY, Dezimal(1800)),
            (FlowFrequency.EVERY_FOUR_MONTHS, Dezimal(2400)),
            (FlowFrequency.SEMIANNUALLY, Dezimal(3600)),
            (FlowFrequency.YEARLY, Dezimal(7200)),
        ],
    )
    def test_the_same_money_gives_the_same_result(self, frequency, amount):
        analysis = _analyze(
            _params(
                rents=[RentalFlow(amount, frequency)],
                costs=[RentalCost(amount, frequency)],
                loans=[_loan(amount, amount, frequency=frequency)],
            )
        )

        assert float(analysis.full_occupancy.income) == _approx(600)
        assert float(analysis.costs) == _approx(600)
        assert float(analysis.loan_payments) == _approx(600)
        assert float(analysis.full_occupancy.coc_with_amortization) == _approx(
            -600 * 12 / 58000
        )

    def test_quarterly_loan_matches_its_monthly_equivalent(self):
        quarterly = _loan(1800, 750, frequency=FlowFrequency.QUARTERLY)

        analysis = _analyze(_params(loans=[quarterly]))

        assert float(analysis.full_occupancy.cashflow) == _approx(310)
        assert float(analysis.full_occupancy.tax) == _approx(148)


class TestInactiveFlows:
    @pytest.mark.parametrize("stopped", [{"enabled": False}, {"until": YESTERDAY}])
    def test_disabled_or_ended_flows_do_not_count(self, stopped):
        rent = RentalFlow(Dezimal(1000), **stopped)
        cost = RentalCost(Dezimal(60), tax_deductible=True, **stopped)

        without_rent = _analyze(_params(rents=[rent])).full_occupancy
        without_cost = _analyze(_params(costs=[cost])).full_occupancy

        assert without_rent.income == 0
        assert without_rent.cashflow == -690
        assert without_cost.cashflow == 400
        assert float(without_cost.tax_deductible) == _approx(416.6667)

    @pytest.mark.parametrize("stopped", [{"enabled": False}, {"until": YESTERDAY}])
    def test_a_loan_no_longer_paid_keeps_its_debt(self, stopped):
        analysis = _analyze(_params(loans=[_loan(**stopped)]))

        assert analysis.loan_payments == 0
        assert analysis.full_occupancy.cashflow == 910
        assert float(analysis.full_occupancy.tax_deductible) == _approx(256.6667)
        assert analysis.debt == 130000
        assert analysis.own_capital == 58000

    def test_a_flow_counts_on_its_last_day(self):
        rent = RentalFlow(Dezimal(1000), until=date.today())

        assert _analyze(_params(rents=[rent])).full_occupancy.income == 1000


class TestCurrency:
    def test_converts_the_whole_loan(self):
        loan = _loan(
            750,
            Dezimal("312.5"),
            currency="USD",
            loan_amount=Dezimal(175000),
            principal_outstanding=Dezimal(162500),
        )

        converted = _analyze(_params(loans=[loan]), RATES)

        assert converted == _analyze(_params())

    def test_fails_without_the_exchange_rate(self):
        with pytest.raises(CalculationInputError, match="USD"):
            _analyze(_params(loans=[_loan(currency="USD")]))

    def test_an_empty_amount_needs_no_exchange_rate(self):
        rents = [RentalFlow(Dezimal(1000)), RentalFlow(Dezimal(0), currency="USD")]

        assert _analyze(_params(rents=rents)).full_occupancy.income == 1000


class TestParams:
    def test_foreign_currency_detection(self):
        assert not _params().has_foreign_currency
        assert not _params(loans=[_loan(currency="eur")]).has_foreign_currency
        assert _params(loans=[_loan(currency="USD")]).has_foreign_currency
