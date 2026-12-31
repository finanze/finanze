import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { FlowFrequency } from "@/types"
import {
  InstallmentFrequency,
  InterestType,
  LoanType,
  ProductType,
  type EntitiesPosition,
  type Loan,
} from "@/types/position"
import {
  SavedCalculationType,
  type SavedCalculation,
} from "@/types/savedCalculation"
import {
  addPeriods,
  buildLoanRequest,
  buildOptionsRequest,
  buildScenarioRequest,
  copyRepayments,
  currentLoans,
  getInvalidLoanFields,
  loanFingerprint,
  loanInputsFrom,
  loanStart,
  newLoanCalculation,
  newLoanInputs,
  newLoanScenario,
  newRateChange,
  newRepayment,
  niceAmount,
  principalOf,
  repaymentError,
  repaymentOptions,
  restoreLoanCalculation,
  returnIndex,
  returnScale,
  savedLoan,
  suggestedRepayment,
  toggleDownPaymentUnit,
  toggleTermUnit,
  toggleUnit,
  withAmortization,
  withDownPayment,
  withFrequency,
  withInterestOnly,
  withoutDownPayment,
  type LoanCalculation,
  type LoanInputs,
} from "@/utils/loanCalculation"
import { MAX_SCENARIOS } from "@/utils/rentalScenario"

const inputs = (changes: Partial<LoanInputs> = {}): LoanInputs => ({
  ...newLoanInputs(),
  amount: "150000",
  firstInstallment: "2027-01-01",
  ...changes,
})
const calculation = (
  changes: Partial<LoanCalculation> = {},
): LoanCalculation => ({ ...newLoanCalculation(inputs()), ...changes })
const once = (changes = {}) =>
  newRepayment({ amount: "15000", date: "2030-01-01", ...changes })
const scenario = (...repayments: ReturnType<typeof newRepayment>[]) => ({
  id: "scenario",
  slot: 0,
  repayments,
})

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date("2026-12-30T12:00:00"))
})
afterEach(() => vi.useRealTimers())

describe("addPeriods", () => {
  it.each([
    [InstallmentFrequency.WEEKLY, 2, "2027-02-14"],
    [InstallmentFrequency.BIWEEKLY, -1, "2027-01-17"],
    [InstallmentFrequency.SEMIMONTHLY, 1, "2027-02-15"],
    [InstallmentFrequency.SEMIMONTHLY, 2, "2027-02-28"],
    [InstallmentFrequency.MONTHLY, 1, "2027-02-28"],
    [InstallmentFrequency.MONTHLY, 2, "2027-03-31"],
    [InstallmentFrequency.QUARTERLY, -1, "2026-10-31"],
    [InstallmentFrequency.YEARLY, 1, "2028-01-31"],
  ])("adds %s periods from the first date", (frequency, count, expected) => {
    expect(addPeriods("2027-01-31", frequency, count)).toBe(expected)
  })
})

describe("buildLoanRequest", () => {
  it("asks for the loan alone, with rates as fractions", () => {
    expect(buildLoanRequest(inputs())).toEqual({
      principal: 150000,
      interest_rate: 0.03,
      first_installment: "2027-01-01",
      installments: 300,
      installment: null,
      frequency: InstallmentFrequency.MONTHLY,
      amortization: "CONSTANT_INSTALLMENT",
      interest_only_installments: 0,
      rate_changes: [],
      repayment_fee_rate: 0,
      scenarios: [],
      returns: [],
      with_periods: true,
    })
  })

  it("counts the installments of every frequency", () => {
    const installments = (frequency: InstallmentFrequency) =>
      buildLoanRequest(inputs({ frequency }))?.installments

    expect(installments(InstallmentFrequency.WEEKLY)).toBe(1300)
    expect(installments(InstallmentFrequency.QUARTERLY)).toBe(100)
    expect(installments(InstallmentFrequency.YEARLY)).toBe(25)
  })

  it("sends the installment instead of the term when it is the known one", () => {
    expect(buildLoanRequest(inputs({ installment: "711.32" }))).toMatchObject({
      installments: null,
      installment: 711.32,
    })
  })

  it("leaves out the rate changes that are not complete or cannot be", () => {
    const rateChanges = [
      { ...newRateChange("2032-01-01"), interestRate: "4,5" },
      newRateChange("2035-01-01"),
      { ...newRateChange(""), interestRate: "2" },
      { ...newRateChange("2036-01-01"), interestRate: "300" },
    ]
    expect(buildLoanRequest(inputs({ rateChanges }))?.rate_changes).toEqual([
      { date: "2032-01-01", interest_rate: 0.045 },
    ])
  })

  it.each([
    ["the amount", { amount: "" }],
    ["the interest rate", { interestRate: "" }],
    ["the term", { term: "" }],
    ["a term of up to fifty years", { term: "51" }],
    ["the first installment", { firstInstallment: "" }],
    ["the installment", { installment: "" }],
    ["a fee that can be", { fee: "120" }],
  ])("asks for nothing without %s", (_, changes) => {
    expect(buildLoanRequest(inputs(changes))).toBeNull()
  })

  it("accepts a loan without interests", () => {
    expect(buildLoanRequest(inputs({ interestRate: "0" }))).toMatchObject({
      interest_rate: 0,
    })
  })
})

describe("down payment", () => {
  it("keeps the loan when it is added and when it is removed", () => {
    const added = withDownPayment(inputs())

    expect(added.downPayment).toEqual({
      price: "187500",
      value: "20",
      unit: "rate",
    })
    expect(principalOf(added)).toBe(150000)
    expect(withoutDownPayment(added)).toMatchObject({
      amount: "150000",
      downPayment: null,
    })
  })

  it("is the same one written as an amount", () => {
    const rate = { price: "200000", value: "20", unit: "rate" as const }
    const amount = toggleDownPaymentUnit(rate)

    expect(amount).toEqual({ ...rate, value: "40000", unit: "amount" })
    expect(principalOf(inputs({ downPayment: amount }))).toBe(160000)
    expect(toggleDownPaymentUnit(amount)).toEqual(rate)
  })

  it("cannot be more than the price", () => {
    const downPayment = {
      price: "100000",
      value: "100001",
      unit: "amount" as const,
    }
    expect(getInvalidLoanFields(inputs({ downPayment }))).toEqual(
      new Set(["downPayment"]),
    )
    expect(principalOf(inputs({ downPayment }))).toBe(0)
  })
})

describe("term", () => {
  it("is the same one in years and in installments", () => {
    const installments = toggleTermUnit(inputs())

    expect(installments).toMatchObject({
      term: "300",
      termUnit: "installments",
    })
    expect(toggleTermUnit(installments)).toMatchObject({
      term: "25",
      termUnit: "years",
    })
  })

  it("lasts the same with another frequency", () => {
    const installments = toggleTermUnit(inputs())

    expect(
      withFrequency(installments, InstallmentFrequency.QUARTERLY).term,
    ).toBe("100")
    expect(withFrequency(inputs(), InstallmentFrequency.QUARTERLY).term).toBe(
      "25",
    )
  })
})

describe("how it is paid back", () => {
  it("counts the interest-only installments in any unit", () => {
    const started = withInterestOnly(inputs())
    const count = (changes: Partial<LoanInputs>) =>
      buildLoanRequest({ ...started, ...changes })?.interest_only_installments

    expect(started.interestOnly).toEqual({ value: "1", unit: "years" })
    expect(count({})).toBe(12)
    expect(count({ interestOnly: { value: "18", unit: "installments" } })).toBe(
      18,
    )
    expect(count({ frequency: InstallmentFrequency.QUARTERLY })).toBe(4)
    expect(toggleUnit(started.interestOnly!, started.frequency)).toEqual({
      value: "12",
      unit: "installments",
    })
  })

  it("keeps how long they last with another frequency", () => {
    const interestOnly = { value: "24", unit: "installments" } as const

    expect(
      withFrequency(inputs({ interestOnly }), InstallmentFrequency.QUARTERLY)
        .interestOnly,
    ).toEqual({ value: "8", unit: "installments" })
  })

  it("leaves something to type when a year is the whole loan", () => {
    expect(withInterestOnly(inputs({ term: "1" })).interestOnly?.value).toBe("")
  })

  it.each([
    [{ value: "24.9", unit: "years" }, true],
    [{ value: "25", unit: "years" }, false],
    [{ value: "299", unit: "installments" }, true],
    [{ value: "300", unit: "installments" }, false],
    [{ value: "", unit: "years" }, true],
  ] as const)(
    "needs something left after them: %o",
    (interestOnly, isRight) => {
      const typed = inputs({ interestOnly })

      expect(getInvalidLoanFields(typed).has("interestOnly")).toBe(!isRight)
      expect(buildLoanRequest(typed) !== null).toBe(isRight)
    },
  )

  it("forgets what makes no sense for each type", () => {
    const typed = inputs({
      installment: "700",
      interestOnly: { value: "2", unit: "years" },
    })

    expect(withAmortization(typed, "CONSTANT_PRINCIPAL")).toMatchObject({
      installment: null,
      interestOnly: { value: "2" },
    })
    expect(withAmortization(typed, "INTEREST_ONLY")).toMatchObject({
      installment: null,
      interestOnly: null,
    })
  })

  it("can only lower the installment when just interests are paid", () => {
    const typed = inputs({ amortization: "INTEREST_ONLY" })
    const { scenarios } = buildScenarioRequest(
      buildLoanRequest(typed)!,
      scenario(once({ effect: "TERM" })),
      typed,
    )

    expect(scenarios[0][0].effect).toBe("INSTALLMENT")
  })
})

describe("scenarios", () => {
  const request = buildLoanRequest(inputs())!

  it("sends only the repayments that are complete", () => {
    const { scenarios, returns } = buildScenarioRequest(
      request,
      scenario(
        once({ until: "2031-01-01" }),
        once({ amount: "" }),
        once({ date: "" }),
        once({ date: "2020-01-01" }),
        once({
          amount: "100",
          frequency: FlowFrequency.MONTHLY,
          until: "2035-01-01",
          effect: "INSTALLMENT",
        }),
      ),
      inputs(),
    )

    expect(scenarios).toEqual([
      [
        {
          amount: 15000,
          date: "2030-01-01",
          frequency: null,
          until: null,
          effect: "TERM",
        },
        {
          amount: 100,
          date: "2030-01-01",
          frequency: FlowFrequency.MONTHLY,
          until: "2035-01-01",
          effect: "INSTALLMENT",
        },
      ],
    ])
    expect(returns[0]).toBe(0)
    expect(returns.at(-1)).toBe(0.06)
  })

  it("tells what is wrong with the dates of a repayment", () => {
    expect(loanStart(inputs())).toBe("2026-12-01")
    expect(repaymentError(once({ date: "2026-11-30" }), inputs())).toBe(
      "beforeLoan",
    )
    const monthly = {
      frequency: FlowFrequency.MONTHLY,
      until: "2029-01-01",
    } as const
    expect(repaymentError(once(monthly), inputs())).toBe("untilBeforeDate")
    // a single one does not use the last date
    expect(repaymentError(once({ until: "2029-01-01" }), inputs())).toBeNull()
  })

  it("takes the first free colour while there is one", () => {
    const all = Array.from({ length: MAX_SCENARIOS }, (_, slot) => ({
      ...scenario(once()),
      slot,
    }))

    expect(newLoanScenario([], [])?.slot).toBe(0)
    expect(newLoanScenario([all[0], all[2]], [])?.slot).toBe(1)
    expect(newLoanScenario(all, [])).toBeNull()
  })

  it("suggests a tenth of the loan in a few years", () => {
    expect(
      suggestedRepayment(inputs(), {
        end: "2051-12-01",
      } as Parameters<typeof suggestedRepayment>[1]),
    ).toMatchObject({ amount: "15000", date: "2030-01-01", effect: "TERM" })
  })
})

describe("returnScale", () => {
  it("reaches twice the highest rate, with few enough steps", () => {
    expect(returnScale(inputs())).toMatchObject({ max: 6, step: 0.1 })
    const rateChanges = [{ ...newRateChange("2032-01-01"), interestRate: "10" }]
    const scale = returnScale(inputs({ rateChanges }))
    expect(scale).toMatchObject({ max: 20, step: 0.5 })
    expect(scale.values).toHaveLength(41)
  })

  it("finds the closest return, also when it is out of it", () => {
    const scale = returnScale(inputs())
    expect(scale.values[returnIndex(scale, 2)]).toBe(2)
    expect(scale.values[returnIndex(scale, 40)]).toBe(6)
  })
})

describe("repaymentOptions", () => {
  it.each([
    [9, 10],
    [5250, 5000],
    [14700, 15000],
    [96000, 100000],
  ])("rounds %d to an easy amount", (value, expected) => {
    expect(niceAmount(value)).toBe(expected)
  })

  it("has dates of the whole loan, long or short", () => {
    const months = (end: string) =>
      repaymentOptions(150000, "2027-01-01", end).moments.map(m => m.months)

    expect(months("2051-12-01")).toEqual([12, 36, 60, 120, 180, 240])
    expect(months("2030-12-01")).toEqual([12, 24, 36])
    expect(months("2027-06-01")).toEqual([1, 3])
    expect(months("2027-01-01")).toEqual([])
  })

  it("asks for every amount in every date without the installments", () => {
    const options = repaymentOptions(150000, "2027-01-01", "2051-12-01")
    const request = buildOptionsRequest(
      buildLoanRequest(inputs())!,
      options,
      "INSTALLMENT",
    )

    expect(options.amounts).toEqual([5000, 10000, 15000, 30000, 40000])
    expect(request.scenarios).toHaveLength(30)
    expect(request.scenarios[1]).toEqual([
      {
        amount: 5000,
        date: "2030-01-01",
        frequency: null,
        until: null,
        effect: "INSTALLMENT",
      },
    ])
    expect(request).toMatchObject({ with_periods: false, returns: [] })
  })
})

describe("saved calculations", () => {
  const typed = calculation({
    inputs: inputs({
      rateChanges: [{ ...newRateChange("2032-01-01"), interestRate: "4" }],
    }),
    scenarios: [
      { id: "a", slot: 0, repayments: [once()] },
      { id: "b", slot: 2, repayments: [once({ effect: "INSTALLMENT" })] },
    ],
    selectedId: "b",
    expectedReturn: 3,
  })

  it("comes back as it was, with other ids", () => {
    const restored = restoreLoanCalculation(typed)

    expect(loanFingerprint(restored)).toBe(loanFingerprint(typed))
    expect(restored.scenarios.map(({ id }) => id)).not.toContain("a")
    expect(restored.selectedId).toBe(restored.scenarios[1].id)
  })

  it("comes back even if something was not saved then", () => {
    const { amount } = inputs()
    const old = { inputs: { amount } } as unknown as LoanCalculation

    expect(restoreLoanCalculation(old)).toMatchObject({
      inputs: { amount, frequency: InstallmentFrequency.MONTHLY },
      scenarios: [],
      selectedId: null,
      expectedReturn: 2,
    })
  })

  it("tells what changed apart from what is only selected", () => {
    const fingerprint = loanFingerprint(typed)

    expect(loanFingerprint({ ...typed, selectedId: "a" })).toBe(fingerprint)
    expect(loanFingerprint({ ...typed, expectedReturn: 4 })).not.toBe(
      fingerprint,
    )
    const [first, second] = typed.scenarios
    const repayments = copyRepayments(second.repayments, () => ({
      amount: "1",
    }))
    expect(
      loanFingerprint({
        ...typed,
        scenarios: [first, { ...second, repayments }],
      }),
    ).not.toBe(fingerprint)
  })

  it("describes a saved one", () => {
    const saved = {
      type: SavedCalculationType.LOAN,
      data: { ...typed, currency: "USD" },
    } as unknown as SavedCalculation

    expect(savedLoan(saved)).toMatchObject({
      currency: "USD",
      count: 2,
      principal: 150000,
      request: { principal: 150000, with_periods: false },
    })
  })
})

describe("the loans of the user", () => {
  const loan = (changes: Partial<Loan> = {}): Loan =>
    ({
      id: "mortgage",
      name: "Home",
      type: LoanType.MORTGAGE,
      currency: "EUR",
      current_installment: 700,
      interest_rate: 0.025,
      interest_type: InterestType.FIXED,
      loan_amount: 180000,
      principal_outstanding: 142000,
      creation: "2021-05-05",
      maturity: "2051-05-05",
      next_payment_date: "2027-01-05",
      installment_frequency: InstallmentFrequency.MONTHLY,
      ...changes,
    }) as Loan
  const brought = (changes: Partial<Loan> = {}) =>
    loanInputsFrom(loan(changes), amount => amount)

  it("lists the ones with something left to pay", () => {
    const positions = {
      positions: {
        bank: [
          {
            entity: { name: "Bank" },
            products: {
              [ProductType.LOAN]: {
                entries: [
                  loan(),
                  loan({ id: "paid", principal_outstanding: 0 }),
                  loan({ id: "ended", maturity: "2026-12-01" }),
                ],
              },
            },
          },
          { entity: { name: "Broker" }, products: {} },
        ],
      },
    } as unknown as EntitiesPosition

    expect(
      currentLoans(positions).map(({ loan, entityName }) => [
        loan.id,
        entityName,
      ]),
    ).toEqual([["mortgage", "Bank"]])
    expect(currentLoans(null)).toEqual([])
  })

  it("brings what is left from the next installment", () => {
    expect(brought()).toMatchObject({
      amount: "142000",
      interestRate: "2.5",
      term: "293",
      termUnit: "installments",
      firstInstallment: "2027-01-05",
      rateChanges: [],
    })
  })

  it("tells the ones that only pay interests", () => {
    const amortization = (installment_interests: number | null) =>
      brought({ current_installment: 295.83, installment_interests })
        .amortization

    expect(amortization(295.83)).toBe("INTEREST_ONLY")
    expect(amortization(200)).toBe("CONSTANT_INSTALLMENT")
    expect(amortization(null)).toBe("CONSTANT_INSTALLMENT")
  })

  it("adds the reference to a variable rate", () => {
    expect(
      brought({
        interest_type: InterestType.VARIABLE,
        interest_rate: 0.006,
        euribor_rate: 0.026,
      }).interestRate,
    ).toBe("3.2")
  })

  it("changes the rate of a mixed one when the fixed years end", () => {
    const mixed = {
      interest_type: InterestType.MIXED,
      interest_rate: 0.006,
      euribor_rate: 0.026,
      fixed_interest_rate: 0.019,
    }
    const fixed = brought({ ...mixed, fixed_years: 10 })
    expect(fixed.interestRate).toBe("1.9")
    expect(fixed.rateChanges).toMatchObject([
      { date: "2031-05-05", interestRate: "3.2" },
    ])

    const variable = brought({ ...mixed, fixed_years: 3 })
    expect(variable.interestRate).toBe("3.2")
    expect(variable.rateChanges).toEqual([])
  })

  it("assumes monthly installments from next month when it is not known", () => {
    expect(
      brought({
        next_payment_date: null,
        installment_frequency: undefined,
        maturity: "2027-12-05",
      }),
    ).toMatchObject({
      frequency: InstallmentFrequency.MONTHLY,
      firstInstallment: "2027-01-01",
      term: "12",
    })
  })

  it("brings the amount in the currency of the calculator", () => {
    expect(loanInputsFrom(loan(), amount => amount / 2).amount).toBe("71000")
  })
})
