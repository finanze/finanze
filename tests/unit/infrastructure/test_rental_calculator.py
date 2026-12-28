from datetime import date, timedelta

import pytest
from dateutil.relativedelta import relativedelta

from domain.dezimal import Dezimal
from domain.earnings_expenses import FlowFrequency
from domain.exception.exceptions import CalculationInputError
from domain.global_position import InterestType
from domain.rental_calculator import (
    RentalBuyer,
    RentalCost,
    RentalFlow,
    RentalLoan,
    RentalParams,
    RentalProjectionParams,
    RentalTax,
    RentalTaxLosses,
    RentalTaxReductionBase,
)
from infrastructure.calculations.loan_calculator import LoanCalculator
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
    return RentalCalculator(LoanCalculator()).analyze(params, rates or {})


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
        assert float(returns.debt_coverage) == _approx(910 / 600)
        assert float(analysis.gross_yield) == _approx(12000 / 180000)

    def test_without_tax_rate_the_taxed_figures_are_empty(self):
        returns = _analyze(_params(marginal_tax_rate=None)).full_occupancy

        assert returns.tax is None
        assert returns.net_cashflow is None
        assert returns.net_coc is None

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
        assert analysis.full_occupancy.debt_coverage is None
        assert analysis.gross_yield is None


class TestPayback:
    """Time until the cashflow gives the own money back, without selling."""

    def _months(self, **overrides):
        values = dict(
            purchase_price=Dezimal(100000),
            purchase_expenses=[],
            rents=[RentalFlow(Dezimal(1000))],
            costs=[],
            loans=[],
            annual_amortizations=[],
            marginal_tax_rate=None,
        )
        months = _analyze(
            _params(**{**values, **overrides})
        ).full_occupancy.payback_months
        return None if months is None else float(months)

    def _new_loan(self, amount, years, rate=0):
        return RentalLoan(
            loan_amount=Dezimal(amount), interest_rate=Dezimal(str(rate)), years=years
        )

    def test_without_loans(self):
        assert self._months() == _approx(100)

    def test_a_loan_stops_counting_once_paid(self):
        # 500 a month left for 10 years, and 1000 from then on
        loan = self._new_loan(60000, 10)

        assert self._months(loans=[loan]) == _approx(40000 / 500)
        assert self._months(purchase_price=Dezimal(150000), loans=[loan]) == _approx(
            120 + 30000 / 1000
        )

    def test_what_a_loss_took_has_to_be_recovered_too(self):
        # 1000 short every month for 5 years
        loan = self._new_loan(120000, 5)

        assert self._months(purchase_price=Dezimal(130000), loans=[loan]) == _approx(
            60 + (10000 + 60000) / 1000
        )

    def test_loans_of_different_length(self):
        # 250 a month for 5 years, 500 until the tenth and 1000 from then on
        loans = [self._new_loan(60000, 10), self._new_loan(15000, 5)]

        assert self._months(purchase_price=Dezimal(150000), loans=loans) == _approx(
            120 + (75000 - 15000 - 30000) / 1000
        )

    def test_a_property_bought_long_ago_counts_from_the_purchase(self):
        """Its loan is almost paid, but it was paid all the years before."""
        loan = _loan(
            500,
            0,
            loan_amount=Dezimal(60000),
            principal_outstanding=Dezimal(6000),
            since=date.today() - relativedelta(years=9),
            until=date.today() + relativedelta(years=1),
        )

        assert self._months(purchase_price=Dezimal(150000), loans=[loan]) == _approx(
            120 + 30000 / 1000
        )

    def test_the_day_a_loan_is_paid_changes_nothing(self):
        """The form does not know it, and has to say the same as the listing."""
        loans = [
            _loan(
                1000,
                50,
                loan_amount=None,
                principal_outstanding=Dezimal(20000),
                since=since,
                until=date.today() + relativedelta(months=3, days=20),
            )
            for since in (None, date.today() - relativedelta(years=2, days=17))
        ]
        form, listing = [
            self._months(loans=[loan], marginal_tax_rate=Dezimal("0.3"))
            for loan in loans
        ]

        assert form == _approx(listing)

    def test_interests_go_down_with_the_debt_when_the_rate_is_unknown(self):
        """10 of interests with 1000 owed are 1% a month, so 100 at the start."""
        loan = _loan(
            1100, 10, loan_amount=Dezimal(10000), principal_outstanding=Dezimal(1000)
        )
        months = self._months(loans=[loan], marginal_tax_rate=Dezimal("0.5"))

        balance, interests, paid = 10000.0, 0.0, 0.0
        while balance > 0.005:
            interest = balance * 0.01
            payment = min(1100, balance + interest)
            balance -= payment - interest
            interests += interest
            paid += payment
        first_year = 12000 - paid - 0.5 * (12000 - interests)
        assert paid > 10000
        assert months == _approx(12 + (90000 - first_year) / 500)

    def test_after_taxes_and_with_the_growth_of_the_projection(self):
        # 6000 after taxes the first year, and 50% more each one
        months = self._months(
            purchase_price=Dezimal(18000),
            marginal_tax_rate=Dezimal("0.5"),
            projection=RentalProjectionParams(years=1, rent_growth=Dezimal("0.5")),
        )

        assert months == _approx(24 + 12 * (18000 - 6000 - 9000) / 13500)

    def test_also_without_growth_only_when_there_is_some(self):
        def returns(**growth):
            return _analyze(
                _params(
                    purchase_expenses=[],
                    purchase_price=Dezimal(100000),
                    costs=[],
                    loans=[],
                    marginal_tax_rate=None,
                    projection=RentalProjectionParams(years=1, **growth),
                )
            ).full_occupancy

        still = returns(value_growth=Dezimal("0.1"))
        growing = returns(rent_growth=Dezimal("0.1"))

        assert still.payback_months_without_growth is None
        assert float(growing.payback_months_without_growth) == _approx(100)
        assert growing.payback_months < 100

    def test_vacancy_makes_it_longer(self):
        analysis = _analyze(
            _params(loans=[], marginal_tax_rate=None, vacancy_rate=Dezimal("0.5"))
        )

        assert float(analysis.full_occupancy.payback_months) == _approx(198000 / 910)
        assert float(analysis.with_vacancy.payback_months) == _approx(198000 / 410)

    @pytest.mark.parametrize("price", [60000, 50000])
    def test_nothing_to_recover_without_own_money(self, price):
        loan = self._new_loan(60000, 10)

        assert self._months(purchase_price=Dezimal(price), loans=[loan]) is None

    def test_never_recovered(self):
        assert self._months(rents=[]) is None
        assert self._months(purchase_price=Dezimal(600001)) is None
        assert self._months(purchase_price=Dezimal(600000)) == _approx(600)


class TestTax:
    """A home of 200000 with its expenses, 70 % of it building, that is rented
    for 12000 a year with 1500 of costs and 3000 of interests."""

    SPAIN = {
        "building_amortization_rate": Dezimal("0.03"),
        "building_share": Dezimal("0.7"),
        "losses": RentalTaxLosses.COMPENSATED_EXCEPT_INTERESTS,
    }

    def _offer(self, interests=3000, rate="0.35", tax=None, **overrides):
        return _params(
            **{
                "purchase_price": Dezimal(180000),
                "purchase_expenses": [Dezimal(20000)],
                "rents": [RentalFlow(Dezimal(1000))],
                "costs": [
                    RentalCost(Dezimal(1500), FlowFrequency.YEARLY, tax_deductible=True)
                ],
                "loans": [_loan(interests=Dezimal(interests) / 12)],
                "annual_amortizations": [],
                "marginal_tax_rate": Dezimal(rate),
                "tax": RentalTax(**(tax or {})),
                **overrides,
            }
        )

    def _yearly_tax(self, **offer) -> float:
        return float(_analyze(self._offer(**offer)).full_occupancy.tax * 12)

    @pytest.mark.parametrize(
        "reduction, tax", [("0", 1155), ("0.5", 577.5), ("0.6", 462), ("1", 0)]
    )
    def test_reduction_of_the_profit(self, reduction, tax):
        rules = {**self.SPAIN, "reduction_rate": Dezimal(reduction)}

        assert self._yearly_tax(tax=rules) == _approx(tax)

    def test_reduction_of_the_rent_with_only_interests(self):
        rules = {
            "deduct_costs": False,
            "deduct_amortizations": False,
            "reduction_rate": Dezimal("0.3"),
            "reduction_base": RentalTaxReductionBase.INCOME,
        }

        assert self._yearly_tax(tax=rules, rate="0.21") == _approx(1134)

    def test_over_the_whole_rent(self):
        rules = {
            "deduct_costs": False,
            "deduct_interests": False,
            "deduct_amortizations": False,
        }

        assert self._yearly_tax(tax=rules, rate="0.21") == _approx(2520)

    def test_surcharge(self):
        rules = {
            "deduct_costs": False,
            "deduct_interests": False,
            "deduct_amortizations": False,
            "reduction_rate": Dezimal("0.3"),
            "reduction_base": RentalTaxReductionBase.INCOME,
            "surcharge_rate": Dezimal("0.172"),
        }

        assert self._yearly_tax(tax=rules) == _approx(4384.8)

    def test_other_amortizations_are_added_to_the_building(self):
        detail = _analyze(
            self._offer(tax=self.SPAIN, annual_amortizations=[Dezimal(600)])
        ).full_occupancy.tax_detail

        assert float(detail.amortizations * 12) == _approx(4800)

    def test_detail_leads_to_the_base(self):
        rules = {**self.SPAIN, "reduction_rate": Dezimal("0.5")}
        returns = _analyze(self._offer(tax=rules)).full_occupancy
        detail = returns.tax_detail

        assert float(detail.costs * 12) == _approx(1500)
        assert float(detail.interests * 12) == _approx(3000)
        assert float(detail.amortizations * 12) == _approx(4200)
        assert float(detail.reduction * 12) == _approx(1650)
        assert float(detail.base * 12) == _approx(1650)
        assert returns.taxable_base == detail.base
        assert float(returns.tax_deductible * 12) == _approx(8700)

    def test_a_loss_saves_tax_without_reduction_nor_surcharge(self):
        rules = {
            **self.SPAIN,
            "reduction_rate": Dezimal("0.5"),
            "surcharge_rate": Dezimal("0.1"),
        }
        returns = _analyze(self._offer(interests=8000, tax=rules)).full_occupancy

        assert float(returns.taxable_base * 12) == _approx(-1700)
        assert float(returns.tax * 12) == _approx(-595)
        assert float(returns.net_cashflow - returns.cashflow) == _approx(595 / 12)

    @pytest.mark.parametrize(
        "losses, tax",
        [
            (RentalTaxLosses.NOT_COMPENSATED, 0),
            (RentalTaxLosses.COMPENSATED, -8700 * 0.35),
            # as if the interests were the 12000 of the rent
            (RentalTaxLosses.COMPENSATED_EXCEPT_INTERESTS, -5700 * 0.35),
        ],
    )
    def test_interests_over_the_rent(self, losses, tax):
        rules = {**self.SPAIN, "losses": losses}

        assert self._yearly_tax(interests=15000, tax=rules) == _approx(tax)

    @pytest.mark.parametrize(
        "while_vacant, base",
        # 5700 of deductions a year, whole or for the 70 % it is rented
        [(True, 8400 - 5700), (False, 8400 - 3990)],
    )
    def test_deductions_while_vacant(self, while_vacant, base):
        analysis = _analyze(
            self._offer(
                tax={**self.SPAIN, "deduct_while_vacant": while_vacant},
                loans=[],
                vacancy_rate=Dezimal("0.3"),
                projection=RentalProjectionParams(years=1),
            )
        )
        tax = _approx(base * 0.35)

        assert float(analysis.full_occupancy.tax * 12) == _approx(6300 * 0.35)
        assert float(analysis.with_vacancy.tax * 12) == tax
        assert float(analysis.projection.periods[0].tax) == tax
        assert float(analysis.with_vacancy.payback_months / 12) == _approx(
            200000 / (8400 - 1500 - base * 0.35)
        )

    def test_interests_while_vacant(self):
        rules = {**self.SPAIN, "deduct_while_vacant": False}
        detail = _analyze(
            self._offer(tax=rules, vacancy_rate=Dezimal("0.25"))
        ).with_vacancy.tax_detail

        assert float(detail.costs * 12) == _approx(1125)
        assert float(detail.interests * 12) == _approx(2250)
        assert float(detail.amortizations * 12) == _approx(3150)

    def test_along_the_years_and_in_the_payback(self):
        rules = {**self.SPAIN, "reduction_rate": Dezimal("0.5")}
        projection = RentalProjectionParams(years=2)
        offer = {"loans": [], "projection": projection}
        analysis = _analyze(self._offer(tax=rules, **offer))
        untaxed = _analyze(self._offer(**offer, marginal_tax_rate=None))

        # (12000 - 1500 - 4200) / 2 at 35 %
        assert [float(p.tax) for p in analysis.projection.periods] == [
            _approx(1102.5)
        ] * 2
        assert float(analysis.full_occupancy.payback_months / 12) == _approx(
            200000 / (10500 - 1102.5)
        )
        assert float(untaxed.full_occupancy.payback_months / 12) == _approx(
            200000 / 10500
        )

    def test_a_saved_loss_counts_every_year(self):
        [period] = _analyze(
            self._offer(
                tax=self.SPAIN,
                loans=[],
                costs=[
                    RentalCost(Dezimal(9000), FlowFrequency.YEARLY, tax_deductible=True)
                ],
                projection=RentalProjectionParams(years=1),
            )
        ).projection.periods

        assert float(period.tax) == _approx(-1200 * 0.35)
        assert float(period.net_cashflow) == _approx(3000 + 420)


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


class TestProjection:
    TODAY = date.today()

    def _project(self, params, rates=None, **horizon):
        until = self.TODAY + relativedelta(**(horizon or {"years": 1}))
        return RentalCalculator(LoanCalculator()).project(params, rates or {}, until)

    def test_a_year_adds_up_its_payments(self):
        year = self._project(_params(loans=[_loan(interest_rate=Dezimal("0.024"))]))[0]

        assert year.end == self.TODAY + relativedelta(years=1)
        assert year.income == 12000
        assert year.costs == 1080
        assert year.loan_payments == 7200
        # 260 the first month and less each time
        assert float(year.interests) == _approx(3074.82, 0.01)
        assert float(year.debt) == _approx(130000 - 7200 + 3074.82, 0.01)
        # 12000 collected, less costs, interests and amortization
        assert float(year.tax) == _approx((12000 - 1080 - 3074.82 - 2000) * 0.3, 0.01)
        assert float(year.net_cashflow) == _approx(3720 - 1753.55, 0.01)

    def test_one_period_for_each_year_and_the_rest(self):
        periods = self._project(_params(), years=2, months=6)

        assert [p.end for p in periods] == [
            self.TODAY + relativedelta(years=1),
            self.TODAY + relativedelta(years=2),
            self.TODAY + relativedelta(years=2, months=6),
        ]
        assert [p.income for p in periods] == [12000, 12000, 6000]
        assert periods[0].interests > periods[1].interests > 0
        assert periods[0].debt > periods[1].debt > periods[2].debt

    def test_part_of_a_year_deducts_part_of_the_amortization(self):
        params = _params(costs=[], loans=[], annual_amortizations=[Dezimal(2400)])

        half = self._project(params, months=6)[0]

        assert float(half.tax) == _approx((6000 - 1200) * 0.3)

    def test_a_year_with_losses_pays_no_tax_and_does_not_get_it_back(self):
        periods = self._project(_params(rents=[RentalFlow(Dezimal(200))]), years=2)

        assert [p.tax for p in periods] == [0, 0]

    def test_without_tax_rate(self):
        year = self._project(_params(marginal_tax_rate=None))[0]

        assert year.tax is None
        assert year.net_cashflow == 3720

    def test_vacancy_is_subtracted_from_the_rent(self):
        year = self._project(_params(vacancy_rate=Dezimal("0.05")))[0]

        assert year.income == 11400

    def test_flows_that_start_end_or_stop(self):
        in_6_months = self.TODAY + relativedelta(months=6)
        rents = [
            RentalFlow(Dezimal(100), since=in_6_months + timedelta(days=1)),
            RentalFlow(Dezimal(1000), until=in_6_months),
            RentalFlow(Dezimal(5000), enabled=False),
        ]

        year = self._project(_params(rents=rents, loans=[_loan(enabled=False)]))[0]

        assert year.income == 6600
        assert year.loan_payments == 0
        assert year.debt == 130000

    def test_the_installments_end_with_the_debt(self):
        loan = _loan(principal_outstanding=Dezimal(1500), installment_interests=None)

        periods = self._project(_params(loans=[loan]), years=2)

        assert [p.loan_payments for p in periods] == [1500, 0]
        assert [p.debt for p in periods] == [0, 0]

    def test_converts_other_currencies(self):
        loan = _loan(
            750,
            Dezimal("312.5"),
            currency="USD",
            loan_amount=Dezimal(175000),
            principal_outstanding=Dezimal(162500),
        )

        converted = self._project(_params(loans=[loan]), RATES)[0]
        year = self._project(_params())[0]

        assert float(converted.net_cashflow) == _approx(year.net_cashflow)
        assert float(converted.debt) == _approx(year.debt)
        with pytest.raises(CalculationInputError, match="USD"):
            self._project(_params(loans=[loan]))


class TestNewLoan:
    @staticmethod
    def _new(**overrides) -> RentalLoan:
        return RentalLoan(
            **{
                "financed_rate": Dezimal("0.8"),
                "interest_rate": Dezimal("0.03"),
                "years": 30,
                **overrides,
            }
        )

    def test_works_out_the_installment(self):
        analysis = _analyze(_params(loans=[self._new()]))

        assert analysis.financed == 144000
        assert analysis.debt == 144000
        assert analysis.own_capital == 54000
        assert float(analysis.loan_payments) == _approx(607.11, 0.01)
        assert analysis.interests == 360
        assert float(analysis.full_occupancy.coc_with_amortization) == _approx(
            (910 - 360) * 12 / 54000
        )

    def test_gives_the_terms_of_each_loan(self):
        personal = self._new(loan_amount=Dezimal(9600), years=8)
        analysis = _analyze(_params(loans=[self._new(), personal]))
        first, second = analysis.loans

        assert (first.loan_amount, first.interests) == (144000, 360)
        assert (second.loan_amount, second.interests) == (9600, 24)
        assert float(first.installment) == _approx(607.11, 0.01)
        assert first.installment + second.installment == analysis.loan_payments

    def test_an_amount_wins_over_the_fraction_of_the_price(self):
        analysis = _analyze(
            _params(loans=[self._new(loan_amount=Dezimal(100000), years=10)])
        )

        assert analysis.financed == 100000
        assert float(analysis.loan_payments) == _approx(965.61, 0.01)

    def test_without_interests(self):
        analysis = _analyze(_params(loans=[self._new(interest_rate=Dezimal(0))]))

        assert analysis.loan_payments == 400

    def test_is_paid_off_at_the_end_of_its_term(self):
        projection = _analyze(
            _params(
                loans=[self._new(years=15)],
                projection=RentalProjectionParams(years=16),
            )
        ).projection

        debts = [period.debt for period in projection.periods]
        assert debts[0] > debts[1] > debts[13] > 5000
        assert float(debts[14]) == _approx(0)
        assert projection.periods[15].loan_payments == 0

    @pytest.mark.parametrize(
        "incomplete",
        [
            {"financed_rate": None},
            {"interest_rate": None},
            {"years": None},
            {"years": 0},
            {"years": 500},
            {"interest_rate": Dezimal("-0.01")},
            {"interest_type": InterestType.VARIABLE},
        ],
    )
    def test_needs_to_be_complete(self, incomplete):
        with pytest.raises(CalculationInputError):
            _analyze(_params(loans=[self._new(**incomplete)]))


class TestSale:
    CASH = dict(
        purchase_expenses=[],
        purchase_price=Dezimal(100000),
        market_value=Dezimal(100000),
        rents=[RentalFlow(Dezimal(1000))],
        costs=[RentalCost(Dezimal(2000), FlowFrequency.YEARLY)],
        loans=[],
        annual_amortizations=[],
        marginal_tax_rate=None,
    )

    def _projection(self, years, growth=None, **overrides):
        return _analyze(
            _params(
                **{
                    **self.CASH,
                    "projection": RentalProjectionParams(years=years, **(growth or {})),
                    **overrides,
                }
            )
        ).projection

    def test_there_is_no_projection_unless_asked(self):
        assert _analyze(_params()).projection is None

    def test_profit_and_yearly_return(self):
        projection = self._projection(5)

        # 10000 a year, and the price back at the end
        assert [p.net_cashflow for p in projection.periods] == [10000] * 5
        assert [p.profit for p in projection.periods] == [
            10000,
            20000,
            30000,
            40000,
            50000,
        ]
        assert projection.profit == 50000
        assert float(projection.irr) == _approx(0.1, 1e-8)

    def test_growth_starts_the_second_year_and_the_value_from_the_first(self):
        projection = self._projection(
            3,
            {
                "rent_growth": Dezimal("0.1"),
                "cost_growth": Dezimal("0.5"),
                "value_growth": Dezimal("0.02"),
            },
        )

        assert [p.income for p in projection.periods] == [12000, 13200, 14520]
        assert [p.costs for p in projection.periods] == [2000, 3000, 4500]
        assert [p.market_value for p in projection.periods] == [
            102000,
            104040,
            Dezimal("106120.8"),
        ]

    def test_sale_expenses_and_debt_come_out_of_the_profit(self):
        projection = self._projection(
            1,
            {"sale_expense_rate": Dezimal("0.05")},
            purchase_expense_rate=Dezimal("0.1"),
            loans=[
                _loan(
                    500,
                    100,
                    loan_amount=Dezimal(60000),
                    until=YESTERDAY,
                    principal_outstanding=Dezimal(60000),
                )
            ],
        )

        # 10000 collected, 95000 of the sale, less the debt and the 50000 put in
        assert projection.profit == -5000
        assert float(projection.irr) == _approx(-0.1, 1e-8)

    def test_no_yearly_return_without_own_money(self):
        projection = self._projection(
            2, loans=[_loan(loan_amount=Dezimal(120000), until=YESTERDAY)]
        )

        assert projection.irr is None

    def test_no_yearly_return_with_everything_borrowed(self):
        """Money would only go in along the way, so any rate could come out."""
        projection = self._projection(
            2,
            rents=[],
            loans=[_loan(loan_amount=Dezimal(100000), until=YESTERDAY)],
        )

        assert projection.irr is None

    def test_cash_to_add_along_the_way(self):
        # 2000 of costs every year, and the loan only the first two
        loan = RentalLoan(loan_amount=Dezimal(24000), interest_rate=Dezimal(0), years=2)

        assert self._projection(3).cash_to_add == 0
        assert self._projection(3, loans=[loan]).cash_to_add == 4000
        assert self._projection(1, loans=[loan]).cash_to_add == 2000
        assert self._projection(3, rents=[]).cash_to_add == 6000

    def test_returns_of_each_year_only_when_asked(self):
        growth = {"value_growth": Dezimal("0.03"), "sale_expense_rate": Dezimal("0.05")}
        loan = RentalLoan(
            financed_rate=Dezimal("0.6"), interest_rate=Dezimal("0.03"), years=2
        )
        common = dict(purchase_expense_rate=Dezimal("0.1"), loans=[loan])

        projection = self._projection(4, {**growth, "yearly_returns": True}, **common)

        assert self._projection(4, growth, **common).yearly_returns is None
        assert [year.irr for year in projection.yearly_returns] == [
            self._projection(years, growth, **common).irr for years in range(1, 5)
        ]
        # 10000 a year over the 50000 put in, once the loan is paid
        assert [year.coc for year in projection.yearly_returns[2:]] == [
            Dezimal("0.2"),
            Dezimal("0.2"),
        ]
        assert projection.yearly_returns[0].coc < 0

    def test_no_returns_of_each_year_without_own_money(self):
        projection = self._projection(
            2,
            {"yearly_returns": True},
            loans=[_loan(loan_amount=Dezimal(120000), until=YESTERDAY)],
        )

        assert [(y.coc, y.irr) for y in projection.yearly_returns] == [(None, None)] * 2

    def test_losing_everything_has_no_yearly_return(self):
        projection = self._projection(2, rents=[], market_value=Dezimal(0))

        assert projection.profit == -104000
        assert projection.irr is None

    @pytest.mark.parametrize(
        "years, growth",
        [
            (0, {}),
            (51, {}),
            (5, {"value_growth": Dezimal(-1)}),
            (5, {"rent_growth": Dezimal(-2)}),
        ],
    )
    def test_rejects_impossible_projections(self, years, growth):
        with pytest.raises(CalculationInputError):
            self._projection(years, growth)


class TestPledge:
    def test_adds_up_and_changes_nothing_else(self):
        loans = [_loan(pledged=Dezimal(20000)), _loan(pledged=Dezimal(5000)), _loan()]
        analysis = _analyze(_params(loans=loans))
        without = _analyze(_params(loans=[_loan()] * 3))

        assert analysis.pledged == 25000
        assert without.pledged == 0
        assert analysis.own_capital == without.own_capital
        assert analysis.full_occupancy == without.full_occupancy

    def test_is_converted_with_its_loan(self):
        loan = _loan(currency="USD", pledged=Dezimal(1250))

        assert _analyze(_params(loans=[loan]), RATES).pledged == 1000


class TestAffordability:
    def _affordability(self, buyer, **overrides):
        return _analyze(_params(buyer=RentalBuyer(**buyer), **overrides)).affordability

    def test_only_with_something_to_compare(self):
        assert _analyze(_params()).affordability is None
        assert self._affordability({}) is None
        assert self._affordability({"income": Dezimal(0)}) is None

    def test_debt_ratio(self):
        """600 of the loan and 300 more, over 2000 and half of the 1000 of rent."""
        buyer = {"income": Dezimal(2000), "installments": Dezimal(300)}
        result = self._affordability(buyer)

        assert float(result.debt_ratio) == _approx(900 / 2500)
        assert float(result.debt_ratio_without_rent) == _approx(900 / 2000)
        assert float(result.spare_installment) == _approx(0.35 * 2500 - 900)
        assert result.cash_left is None
        assert not result.within_limits
        assert self._affordability(
            {**buyer, "max_debt_ratio": Dezimal("0.36")}
        ).within_limits

    def test_the_share_of_the_rent_already_covers_the_vacancy(self):
        buyer = {"income": Dezimal(2000)}

        assert self._affordability(
            buyer, vacancy_rate=Dezimal("0.5")
        ) == self._affordability(buyer)

    def test_cash_left(self):
        enough = self._affordability({"available_cash": Dezimal(58000)})
        short = self._affordability({"available_cash": Dezimal(57999)})

        assert enough.cash_left == 0
        assert enough.debt_ratio is None
        assert enough.within_limits
        assert short.cash_left == -1
        assert not short.within_limits


class TestFinancings:
    MORTGAGE = RentalLoan(
        financed_rate=Dezimal("0.6"), interest_rate=Dezimal("0.03"), years=20
    )
    PERSONAL = RentalLoan(
        loan_amount=Dezimal(15000), interest_rate=Dezimal("0.06"), years=8
    )

    def test_each_one_is_like_analyzing_it_alone(self):
        projection = RentalProjectionParams(years=10, value_growth=Dezimal("0.02"))
        buyer = RentalBuyer(income=Dezimal(2000), available_cash=Dezimal(90000))
        options = [[], [self.MORTGAGE], [self.MORTGAGE, self.PERSONAL], []]
        common = dict(projection=projection, buyer=buyer, vacancy_rate=Dezimal("0.05"))

        results = _analyze(_params(**common, financings=options)).financings

        assert len(results) == 4
        for result, loans in zip(results, options):
            alone = _analyze(_params(**common, loans=loans))
            assert result.projection.periods == []
            alone.projection.periods = []
            assert result == alone

    def test_the_returns_of_each_year_stay_out(self):
        projection = RentalProjectionParams(years=2, yearly_returns=True)

        analysis = _analyze(_params(projection=projection, financings=[[]]))

        assert len(analysis.projection.yearly_returns) == 2
        assert analysis.financings[0].projection.yearly_returns is None

    def test_the_loans_of_the_rental_stay_out(self):
        analysis = _analyze(_params(financings=[[]]))

        assert analysis.financed == 140000
        assert analysis.financings[0].financed == 0

    def test_foreign_currency(self):
        loan = _loan(currency="USD", loan_amount=Dezimal(1250))
        params = _params(loans=[], financings=[[loan]])

        assert params.has_foreign_currency
        assert _analyze(params, RATES).financings[0].financed == 1000

    def test_too_many(self):
        with pytest.raises(CalculationInputError):
            _analyze(_params(financings=[[]] * 101))


class TestTargets:
    @staticmethod
    def _offer(**overrides) -> RentalParams:
        return _params(
            **{
                "purchase_expenses": [Dezimal(12000)],
                "purchase_expense_rate": Dezimal("0.1"),
                "loans": [
                    RentalLoan(
                        financed_rate=Dezimal("0.7"),
                        interest_rate=Dezimal("0.03"),
                        years=25,
                    )
                ],
                "vacancy_rate": Dezimal("0.05"),
                "target_coc": Dezimal("0.06"),
                **overrides,
            }
        )

    def test_each_one_reaches_the_target(self):
        targets = _analyze(self._offer()).targets

        with_price = _analyze(self._offer(purchase_price=targets.max_purchase_price))
        with_rent = _analyze(self._offer(rents=[RentalFlow(targets.min_rent)]))

        assert float(with_price.with_vacancy.coc) == _approx(0.06, 1e-9)
        assert float(with_rent.with_vacancy.coc) == _approx(0.06, 1e-9)
        assert targets.max_purchase_price < 180000
        assert targets.min_rent > 1000

    def test_unreachable(self):
        without_own_money = RentalLoan(
            financed_rate=Dezimal("1.2"), interest_rate=Dezimal("0.03"), years=25
        )

        assert _analyze(self._offer(rents=[])).targets.max_purchase_price is None
        targets = _analyze(self._offer(loans=[without_own_money])).targets
        assert targets.max_purchase_price is None
        assert targets.min_rent is None

    def test_any_rent_reaches_a_low_enough_target(self):
        targets = _analyze(
            self._offer(loans=[], costs=[], target_coc=Dezimal(0))
        ).targets

        assert targets.min_rent == 0

    def test_only_when_asked(self):
        assert _analyze(self._offer(target_coc=None)).targets is None


class TestParams:
    def test_foreign_currency_detection(self):
        assert not _params().has_foreign_currency
        assert not _params(loans=[_loan(currency="eur")]).has_foreign_currency
        assert _params(loans=[_loan(currency="USD")]).has_foreign_currency
