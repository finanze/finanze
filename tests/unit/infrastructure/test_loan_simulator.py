from dataclasses import replace
from datetime import date

import pytest

from domain.dezimal import Dezimal, sum_of
from domain.earnings_expenses import FlowFrequency
from domain.exception.exceptions import CalculationInputError
from domain.global_position import InstallmentFrequency
from domain.loan_simulation import (
    AmortizationType,
    LoanRateChange,
    LoanRepayment,
    LoanSimulationParams,
    RepaymentEffect,
)
from infrastructure.calculations.loan_calculator import LoanCalculator
from infrastructure.calculations.loan_simulator import LoanSimulator

PARAMS = LoanSimulationParams(
    principal=Dezimal(150000),
    interest_rate=Dezimal("0.03"),
    first_installment=date(2027, 1, 1),
    installments=300,
    repayment_fee_rate=Dezimal("0.01"),
    returns=[Dezimal("0.02")],
)


def _simulate(*scenarios, **overrides):
    params = replace(PARAMS, scenarios=list(scenarios), **overrides)
    return LoanSimulator(LoanCalculator()).simulate(params)


def _repayment(amount=15000, day=date(2030, 1, 1), **overrides) -> LoanRepayment:
    return LoanRepayment(amount=Dezimal(amount), date=day, **overrides)


def _lower_installment(*args, **overrides) -> LoanRepayment:
    return _repayment(*args, effect=RepaymentEffect.INSTALLMENT, **overrides)


class TestLoan:
    def test_pays_every_installment(self):
        loan = _simulate().loan

        assert loan.installments == len(loan.periods) == 300
        assert loan.first_installment == loan.last_installment == Dezimal("711.32")
        assert loan.interests == Dezimal("63394.69")
        assert loan.total == Dezimal("213394.69")
        assert loan.end == date(2051, 12, 1)
        first, last = loan.periods[0], loan.periods[-1]
        assert first.date == date(2027, 1, 1)
        assert (first.interests, first.principal) == (Dezimal(375), Dezimal("336.32"))
        assert first.outstanding == Dezimal("149663.68")
        assert last.outstanding == Dezimal(0)
        assert sum_of(p.principal for p in loan.periods) == PARAMS.principal

    def test_starts_one_period_before_the_first_installment(self):
        assert _simulate().start == date(2026, 12, 1)

    def test_works_out_the_length_from_the_installment(self):
        loan = _simulate(installments=None, installment=Dezimal(1000)).loan

        assert loan.first_installment == Dezimal(1000)
        assert loan.installments == 189
        assert Dezimal(0) < loan.periods[-1].principal < Dezimal(1000)

    def test_without_interests(self):
        loan = _simulate(
            principal=Dezimal(1000), interest_rate=Dezimal(0), installments=3
        ).loan

        assert [p.principal for p in loan.periods] == [
            Dezimal("333.33"),
            Dezimal("333.33"),
            Dezimal("333.34"),
        ]
        assert loan.interests == Dezimal(0)

    @pytest.mark.parametrize(
        ("frequency", "days"),
        [
            (InstallmentFrequency.WEEKLY, [(2027, 2, 7), (2027, 2, 14), (2027, 2, 21)]),
            (
                InstallmentFrequency.BIWEEKLY,
                [(2027, 2, 14), (2027, 2, 28), (2027, 3, 14)],
            ),
            (
                InstallmentFrequency.SEMIMONTHLY,
                [(2027, 2, 15), (2027, 2, 28), (2027, 3, 15)],
            ),
            (
                InstallmentFrequency.MONTHLY,
                [(2027, 2, 28), (2027, 3, 31), (2027, 4, 30)],
            ),
            (
                InstallmentFrequency.QUARTERLY,
                [(2027, 4, 30), (2027, 7, 31), (2027, 10, 31)],
            ),
            (
                InstallmentFrequency.YEARLY,
                [(2028, 1, 31), (2029, 1, 31), (2030, 1, 31)],
            ),
        ],
    )
    def test_dates_by_frequency(self, frequency, days):
        loan = _simulate(
            frequency=frequency, first_installment=date(2027, 1, 31), installments=4
        ).loan

        assert [p.date for p in loan.periods[1:]] == [date(*day) for day in days]

    def test_charges_the_interests_of_each_period(self):
        yearly = _simulate(frequency=InstallmentFrequency.YEARLY, installments=10).loan
        weekly = _simulate(frequency=InstallmentFrequency.WEEKLY, installments=520).loan

        assert yearly.periods[0].interests == Dezimal(4500)
        assert weekly.periods[0].interests == Dezimal("86.54")

    def test_a_new_rate_changes_the_installment_and_not_the_term(self):
        loan = _simulate(
            rate_changes=[
                LoanRateChange(date(2036, 12, 15), Dezimal("0.02")),
                LoanRateChange(date(2031, 12, 1), Dezimal("0.04")),
            ]
        ).loan

        payments = [p.interests + p.principal for p in loan.periods]
        assert payments[58:61] == [
            Dezimal("711.32"),
            Dezimal("711.32"),
            Dezimal("777.22"),
        ]
        # The one of December 15 waits for the next installment
        assert payments[120] == payments[60]
        assert payments[121] < payments[120]
        assert loan.first_installment == Dezimal("711.32")
        assert loan.installments == 300

    def test_can_leave_out_the_periods(self):
        result = _simulate([_repayment()], with_periods=False)

        assert result.loan.periods is None
        assert result.scenarios[0].periods is None
        assert result.scenarios[0].installments == 262


class TestAmortization:
    def test_with_constant_principal_the_installment_goes_down(self):
        # rekenmachinepro.nl: 1,833.33 at first, 836.11 at last, 180,500 of interests
        loan = _simulate(
            principal=Dezimal(300000),
            interest_rate=Dezimal("0.04"),
            installments=360,
            amortization=AmortizationType.CONSTANT_PRINCIPAL,
        ).loan

        assert loan.first_installment == Dezimal("1833.33")
        assert loan.last_installment == Dezimal("836.11")
        assert abs(loan.interests - Dezimal(180500)) < Dezimal(1)
        assert {p.principal for p in loan.periods[:-1]} == {Dezimal("833.33")}
        assert loan.periods[-1].outstanding == Dezimal(0)

    def test_with_interests_only_the_principal_goes_with_the_last_one(self):
        loan = _simulate(amortization=AmortizationType.INTEREST_ONLY).loan

        assert loan.first_installment == loan.last_installment == Dezimal(375)
        assert loan.interests == Dezimal(375) * 300
        assert {p.principal for p in loan.periods[:-1]} == {Dezimal(0)}
        assert loan.periods[-1].principal == PARAMS.principal

    @pytest.mark.parametrize(
        ("amortization", "after"),
        [
            (AmortizationType.CONSTANT_INSTALLMENT, "776.84"),
            (AmortizationType.CONSTANT_PRINCIPAL, "943.18"),
        ],
    )
    def test_can_start_with_interests_only(self, amortization, after):
        loan = _simulate(amortization=amortization, interest_only_installments=36).loan

        payments = [p.interests + p.principal for p in loan.periods]
        assert loan.installments == 300
        assert loan.first_installment == Dezimal(375)
        assert set(payments[:36]) == {Dezimal(375)}
        assert payments[36] == Dezimal(after)
        assert loan.periods[35].outstanding == PARAMS.principal
        assert loan.periods[-1].outstanding == Dezimal(0)

    def test_the_known_installment_is_paid_after_the_interest_only_ones(self):
        known = dict(installments=None, installment=Dezimal(1000))
        whole = _simulate(**known).loan
        delayed = _simulate(**known, interest_only_installments=24).loan

        assert delayed.installments == whole.installments + 24
        assert delayed.interests == whole.interests + Dezimal(375) * 24

    def test_a_new_rate_only_changes_the_interests(self):
        change = [LoanRateChange(date(2031, 12, 1), Dezimal("0.04"))]
        linear = _simulate(
            amortization=AmortizationType.CONSTANT_PRINCIPAL, rate_changes=change
        ).loan
        interest_only = _simulate(
            amortization=AmortizationType.INTEREST_ONLY, rate_changes=change
        ).loan

        assert {p.principal for p in linear.periods} == {Dezimal(500)}
        assert linear.periods[60].interests == Dezimal(400)
        assert interest_only.first_installment == Dezimal(375)
        assert interest_only.last_installment == Dezimal(500)

    def test_repaying_with_constant_principal(self):
        shorter, cheaper = _simulate(
            [_repayment()],
            [_lower_installment()],
            amortization=AmortizationType.CONSTANT_PRINCIPAL,
        ).scenarios

        assert shorter.installments_saved == 30
        assert shorter.savings == Dezimal("9168.75")
        assert shorter.installment_after == Dezimal("791.25")
        assert shorter.installment_drop == Dezimal("37.50")
        assert cheaper.installments_saved == 0
        assert cheaper.installment_after == Dezimal("734.22")
        assert cheaper.installment_drop == Dezimal("94.53")

    def test_between_installments_constant_principal_keeps_paying_the_same(self):
        [scenario] = _simulate(
            [_repayment(day=date(2030, 1, 16))],
            amortization=AmortizationType.CONSTANT_PRINCIPAL,
        ).scenarios

        assert scenario.installments == 270
        assert {p.principal for p in scenario.periods} == {Dezimal(500)}

    @pytest.mark.parametrize("effect", list(RepaymentEffect))
    def test_repaying_with_interests_only_just_lowers_them(self, effect):
        [scenario] = _simulate(
            [_repayment(effect=effect)], amortization=AmortizationType.INTEREST_ONLY
        ).scenarios

        assert scenario.installments == 300
        assert scenario.installment_after == Dezimal("337.50")
        assert scenario.installment_drop == Dezimal("37.50")
        assert scenario.periods[-1].principal == Dezimal(135000)

    def test_repaying_during_the_interest_only_ones(self):
        shorter, cheaper = _simulate(
            [_repayment(day=date(2028, 1, 1))],
            [_lower_installment(day=date(2028, 1, 1))],
            interest_only_installments=36,
        ).scenarios

        for scenario in (shorter, cheaper):
            assert scenario.periods[13].interests == Dezimal("337.50")
            assert scenario.periods[35].outstanding == Dezimal(135000)
        # What changes is what is paid once the principal starts to be paid
        assert shorter.installments_saved == 35
        assert shorter.installment_after == Dezimal("776.84")
        assert shorter.installment_drop == Dezimal(0)
        assert cheaper.installments_saved == 0
        assert cheaper.installment_drop == Dezimal("77.68")

    @pytest.mark.parametrize(
        "overrides",
        [
            dict(amortization=AmortizationType.CONSTANT_PRINCIPAL, amount=10000),
            dict(interest_rate=Dezimal(0), amount=10000),
        ],
    )
    def test_the_cents_of_rounding_do_not_need_another_installment(self, overrides):
        amount = overrides.pop("amount")
        [scenario] = _simulate(
            [_repayment(amount)], principal=Dezimal(100000), **overrides
        ).scenarios

        # Ten thousand are thirty of its installments
        assert scenario.installments == 270
        assert scenario.periods[-1].principal > Dezimal(333)


class TestRepayments:
    def test_ending_sooner(self):
        [scenario] = _simulate([_repayment()]).scenarios

        assert scenario.installments == 262
        assert scenario.installments_saved == 38
        assert scenario.end == date(2048, 10, 1)
        assert scenario.last_installment == Dezimal("711.32")
        assert scenario.installment_after == Dezimal("711.32")
        assert scenario.installment_drop == Dezimal(0)
        assert scenario.interests == Dezimal("50812.34")
        assert (scenario.repaid, scenario.fees) == (Dezimal(15000), Dezimal(150))
        assert scenario.savings == Dezimal("12432.35")
        assert scenario.total == Dezimal("200962.34")
        assert scenario.break_even_return == Dezimal("0.029912")
        assert scenario.advantages == [Dezimal("5077.69")]

    def test_lowering_the_installment(self):
        [scenario] = _simulate([_lower_installment()]).scenarios

        assert scenario.installments == 300
        assert scenario.installments_saved == 0
        assert scenario.first_installment == Dezimal("711.32")
        assert scenario.last_installment == Dezimal("633.42")
        assert scenario.installment_after == Dezimal("633.42")
        assert scenario.installment_drop == Dezimal("77.90")
        assert scenario.interests == Dezimal("57909.58")
        assert scenario.break_even_return == Dezimal("0.029374")
        assert scenario.advantages == [Dezimal("2246.38")]

    def test_the_period_shows_what_was_repaid(self):
        [scenario] = _simulate([_repayment()]).scenarios

        before, period, after = scenario.periods[35:38]
        assert period.date == date(2030, 1, 1)
        assert (period.repaid, period.fee) == (Dezimal(15000), Dezimal(150))
        assert before.outstanding - period.principal - period.repaid == (
            period.outstanding
        )
        assert after.repaid == Dezimal(0)

    def test_repeats_it(self):
        repeated = _repayment(100, date(2027, 1, 1), frequency=FlowFrequency.MONTHLY)
        until = replace(repeated, until=date(2027, 6, 30))
        forever, some_months = _simulate([repeated], [until]).scenarios

        assert forever.installments == 249
        assert forever.interests == Dezimal("51552.09")
        assert forever.break_even_return == Dezimal("0.029658")
        assert forever.installment_after == Dezimal("711.32")
        assert some_months.repaid == Dezimal(600)

    def test_between_installments_it_saves_interests_from_that_day(self):
        january, middle, february = (
            _simulate([_repayment(day=day)]).scenarios[0]
            for day in (date(2030, 1, 1), date(2030, 1, 16), date(2030, 2, 1))
        )

        assert january.interests < middle.interests < february.interests
        [interests] = [
            p.interests for p in middle.periods if p.date == date(2030, 2, 1)
        ]
        debt = middle.periods[36].outstanding
        expected = debt * Dezimal("0.0025") - Dezimal("37.5") * 16 / 31
        assert abs(interests - expected) < Dezimal("0.01")
        assert middle.periods[37].repaid == Dezimal(15000)
        assert middle.installments == 262

    def test_lowering_the_installment_keeps_the_term_already_shortened(self):
        shorter = _repayment(20000, date(2028, 1, 1))
        both, only_shorter = _simulate(
            [_lower_installment(5000, date(2029, 1, 1)), shorter], [shorter]
        ).scenarios

        assert both.installments == only_shorter.installments < 300
        assert both.last_installment < Dezimal("711.32")

    def test_two_on_the_same_day(self):
        split, whole = _simulate(
            [_repayment(10000), _repayment(5000)], [_repayment()]
        ).scenarios

        assert split.interests == whole.interests
        assert split.installments == whole.installments

    def test_a_new_rate_later_makes_it_more_valuable(self):
        [shorter, cheaper] = _simulate(
            [_repayment()],
            [_lower_installment()],
            rate_changes=[LoanRateChange(date(2031, 12, 1), Dezimal("0.04"))],
        ).scenarios

        assert shorter.interests == Dezimal("62276.45")
        assert shorter.break_even_return == Dezimal("0.039164")
        assert cheaper.interests == Dezimal("71993.80")
        assert cheaper.last_installment == Dezimal("692.11")
        assert cheaper.installment_after == Dezimal("633.42")

    def test_pays_off_the_loan_with_an_installment(self):
        [scenario] = _simulate([_repayment(1000000)]).scenarios

        assert scenario.installments == 37
        assert scenario.end == date(2030, 1, 1)
        assert scenario.periods[-1].outstanding == Dezimal(0)
        assert scenario.repaid == scenario.periods[-1].repaid < Dezimal(150000)
        assert scenario.installment_after == Dezimal(0)
        assert scenario.installment_drop == Dezimal("711.32")

    def test_pays_off_the_loan_between_installments(self):
        [scenario] = _simulate([_repayment(1000000, date(2030, 1, 16))]).scenarios

        last = scenario.periods[-1]
        assert scenario.installments == 37
        assert scenario.end == last.date == date(2030, 1, 16)
        assert last.principal == Dezimal(0)
        assert Dezimal(0) < last.interests < scenario.periods[-2].interests

    def test_pays_off_the_loan_the_day_it_starts(self):
        [scenario] = _simulate([_repayment(150000, date(2026, 12, 1))]).scenarios

        assert scenario.installments == 0
        assert scenario.interests == Dezimal(0)
        assert scenario.savings == Dezimal("61894.69")

    def test_once_the_loan_is_over_nothing_is_repaid(self):
        [scenario] = _simulate([_repayment(day=date(2060, 1, 1))]).scenarios

        assert scenario.repaid == Dezimal(0)
        assert scenario.savings == Dezimal(0)
        assert scenario.break_even_return is None
        assert scenario.advantages == [Dezimal(0)]


class TestWorthIt:
    def test_the_advantage_is_zero_at_the_break_even_return(self):
        scenario = [_repayment(), _lower_installment(3000, date(2033, 5, 20))]
        [found] = _simulate(scenario).scenarios
        [checked] = _simulate(scenario, returns=[found.break_even_return]).scenarios

        assert abs(checked.advantages[0]) < Dezimal(1)

    def test_without_fee_the_break_even_is_the_rate_of_the_loan(self):
        [scenario] = _simulate(
            [_repayment()], repayment_fee_rate=Dezimal(0), returns=[Dezimal(0)]
        ).scenarios

        # The effective yearly rate of 3% paid by months
        assert abs(scenario.break_even_return - Dezimal("0.030416")) < Dezimal(
            "0.000002"
        )
        assert scenario.advantages == [scenario.savings]

    def test_never_with_a_fee_higher_than_the_interests(self):
        [scenario] = _simulate(
            [_repayment()], repayment_fee_rate=Dezimal("0.95")
        ).scenarios

        assert scenario.savings < Dezimal(0)
        assert scenario.break_even_return == Dezimal(0)
        assert scenario.advantages[0] < Dezimal(0)

    def test_each_return_has_its_advantage(self):
        [scenario] = _simulate(
            [_repayment()],
            returns=[Dezimal(0), Dezimal("0.02"), Dezimal("0.06")],
        ).scenarios

        assert scenario.advantages[0] == scenario.savings
        assert scenario.advantages[1] == Dezimal("5077.69")
        assert scenario.advantages[2] < Dezimal(0)


class TestValidation:
    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"principal": Dezimal(0)}, "principal"),
            ({"interest_rate": Dezimal("-0.01")}, "rates"),
            ({"repayment_fee_rate": Dezimal("-0.01")}, "rates"),
            (
                {
                    "rate_changes": [
                        LoanRateChange(date(2030, 1, 1), Dezimal("-0.01")),
                    ]
                },
                "rates",
            ),
            ({"installments": None}, "either"),
            ({"installment": Dezimal(1000)}, "either"),
            ({"installments": 0}, "50 years"),
            ({"installments": 601}, "50 years"),
            (
                {"installments": None, "installment": Dezimal(375)},
                "does not cover the interests",
            ),
            (
                {"installments": None, "installment": Dezimal("375.5")},
                "more than 50 years",
            ),
            (
                {
                    "installments": None,
                    "installment": Dezimal(1000),
                    "amortization": AmortizationType.CONSTANT_PRINCIPAL,
                },
                "constant installment",
            ),
            ({"interest_only_installments": -1}, "negative"),
            ({"interest_only_installments": 300}, "fewer than the total"),
            (
                {
                    "installments": None,
                    "installment": Dezimal(500),
                    "interest_only_installments": 200,
                },
                "more than 50 years",
            ),
            ({"returns": [Dezimal(-1)]}, "return"),
            ({"returns": [Dezimal(0)] * 101}, "returns"),
        ],
    )
    def test_rejects_the_loan(self, overrides, message):
        with pytest.raises(CalculationInputError, match=message):
            _simulate(**overrides)

    @pytest.mark.parametrize(
        ("scenarios", "message"),
        [
            ([[_repayment(0)]], "positive"),
            ([[_repayment(day=date(2026, 11, 30))]], "before the loan starts"),
            ([[]] * 101, "scenarios"),
        ],
    )
    def test_rejects_the_repayments(self, scenarios, message):
        with pytest.raises(CalculationInputError, match=message):
            _simulate(*scenarios)
