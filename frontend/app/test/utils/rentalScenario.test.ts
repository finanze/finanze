import { describe, expect, it } from "vitest"

import en from "@/i18n/locales/en.json"
import type { Translations } from "@/i18n"
import {
  FlowFrequency,
  FlowType,
  RealEstateFlowSubtype,
  type LoanPayload,
  type RealEstate,
  type RealEstateFlow,
} from "@/types"
import { InterestType, LoanType } from "@/types/position"
import type { RentalAnalysis } from "@/types/rental"
import {
  buildScenarioRequest,
  DEFAULT_INPUTS,
  getInvalidFields,
  propertyFromScenario,
  scenarioFromProperty,
  toggleUnit,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

const t = en as Translations
const inputs = (
  changes: Partial<RentalScenarioInputs> = {},
): RentalScenarioInputs => ({
  ...DEFAULT_INPUTS,
  price: "150000",
  rent: "900",
  yearlyCosts: "1200",
  ...changes,
})

describe("buildScenarioRequest", () => {
  it("turns percentages into fractions and leaves out what is empty", () => {
    const request = buildScenarioRequest(inputs(), "EUR", "6")!

    expect(request).toMatchObject({
      currency: "EUR",
      purchase_price: 150000,
      purchase_expenses: [0, 0],
      purchase_expense_rate: 0.1,
      market_value: 150000,
      vacancy_rate: null,
      marginal_tax_rate: null,
      target_coc: 0.06,
      projection: { years: 10, rent_growth: null, sale_expense_rate: null },
    })
    expect(request.rents[0]).toMatchObject({
      amount: 900,
      frequency: FlowFrequency.MONTHLY,
    })
    expect(request.costs[0]).toMatchObject({
      amount: 1200,
      frequency: FlowFrequency.YEARLY,
      tax_deductible: true,
    })
    expect(request.loans).toHaveLength(1)
    expect(request.loans[0]).toMatchObject({
      amount: null,
      loan_amount: null,
      financed_rate: 0.8,
      interest_rate: 0.03,
      years: 30,
    })
  })

  it("sends the amounts as they are when they are not percentages", () => {
    const request = buildScenarioRequest(
      inputs({
        expenses: "9000",
        expensesUnit: "amount",
        renovation: "5000",
        financed: "100000",
        financedUnit: "amount",
        marketValue: "170000",
      }),
      "EUR",
      "",
    )!

    expect(request.purchase_expenses).toEqual([5000, 9000])
    expect(request.purchase_expense_rate).toBeNull()
    expect(request.market_value).toBe(170000)
    expect(request.loans[0]).toMatchObject({
      loan_amount: 100000,
      financed_rate: null,
    })
    expect(request.target_coc).toBeNull()
  })

  it("has no loan when nothing is financed, whatever its other fields say", () => {
    const request = buildScenarioRequest(
      inputs({ financed: "0", interestRate: "", loanYears: "99" }),
      "EUR",
      "6",
    )
    expect(request?.loans).toEqual([])
  })

  it("has no projection without a year of sale", () => {
    const request = buildScenarioRequest(inputs({ saleYears: "" }), "EUR", "6")
    expect(request?.projection).toBeNull()
  })

  it.each([
    ["no price", { price: "" }],
    ["a price of zero", { price: "0" }],
    ["a loan without interest", { interestRate: "" }],
    ["a term out of range", { loanYears: "51" }],
    ["half a year", { saleYears: "2.5" }],
    ["a vacancy over 100%", { vacancyRate: "101" }],
    ["a growth below the minimum", { valueGrowth: "-51" }],
  ])("asks nothing with %s", (_, changes) => {
    expect(buildScenarioRequest(inputs(changes), "EUR", "6")).toBeNull()
  })
})

describe("getInvalidFields", () => {
  it("accepts what is optional and empty", () => {
    expect(getInvalidFields(inputs({ saleYears: "" })).size).toBe(0)
  })

  it("points at each field to correct", () => {
    expect([
      ...getInvalidFields(inputs({ loanYears: "0", saleExpenses: "120" })),
    ]).toEqual(["loanYears", "saleExpenses"])
  })
})

describe("toggleUnit", () => {
  it("keeps the same worth in both directions", () => {
    const amount = toggleUnit(inputs(), "financed")
    expect(amount).toMatchObject({ financed: "120000", financedUnit: "amount" })
    expect(toggleUnit(amount, "financed")).toMatchObject({
      financed: "80",
      financedUnit: "rate",
    })
  })

  it("clears the value without a price to convert it", () => {
    expect(toggleUnit(inputs({ price: "" }), "expenses")).toMatchObject({
      expenses: "",
      expensesUnit: "amount",
    })
  })
})

const analysis = {
  financed: 120000,
  debt: 120000,
  costs: 100,
  loan_payments: 505.9248,
  interests: 300,
  full_occupancy: { income: 900 },
} as RentalAnalysis

const loanFlow = (
  loan: Partial<LoanPayload>,
  since: string,
  until?: string,
): RealEstateFlow => ({
  flow_subtype: RealEstateFlowSubtype.LOAN,
  description: "Mortgage",
  payload: loan as LoanPayload,
  periodic_flow: {
    name: "Mortgage",
    amount: 500,
    flow_type: FlowType.EXPENSE,
    frequency: FlowFrequency.MONTHLY,
    enabled: true,
    currency: "EUR",
    since,
    until,
  },
})

const property = (changes: Partial<RealEstate> = {}): RealEstate => ({
  basic_info: { name: "Flat", is_residence: false, is_rented: true },
  currency: "EUR",
  location: {},
  purchase_info: {
    date: "2020-01-01",
    price: 150000,
    expenses: [
      { concept: "Tax", amount: 12000 },
      { concept: "Notary", amount: 1500 },
    ],
  },
  valuation_info: {
    estimated_market_value: 210000,
    valuations: [],
    annual_appreciation: 0.025,
  },
  flows: [
    loanFlow(
      { loan_amount: 20000, interest_rate: 0.07 },
      "2020-01-01",
      "2025-01-01",
    ),
    loanFlow(
      {
        loan_amount: 100000,
        interest_rate: 0.0175,
        interest_type: InterestType.FIXED,
      },
      "2020-01-01",
      "2045-01-01",
    ),
  ],
  rental_data: {
    marginal_tax_rate: 0.3,
    vacancy_rate: 0.05,
    amortizations: [
      { concept: "Building", base_amount: 90000, percentage: 3, amount: 2700 },
    ],
  },
  analysis,
  ...changes,
})

describe("scenarioFromProperty", () => {
  it("takes the figures of the property and the terms of its main loan", () => {
    expect(scenarioFromProperty(property(), amount => amount)).toEqual({
      ...DEFAULT_INPUTS,
      price: "150000",
      expenses: "13500",
      expensesUnit: "amount",
      financed: "120000",
      financedUnit: "amount",
      interestRate: "1.75",
      loanYears: "25",
      rent: "900",
      vacancyRate: "5",
      yearlyCosts: "1200",
      marginalTaxRate: "30",
      yearlyAmortization: "2700",
      valueGrowth: "2.5",
    })
  })

  it("converts the amounts but not the percentages", () => {
    const scenario = scenarioFromProperty(property(), amount => amount * 2)
    expect(scenario).toMatchObject({
      price: "300000",
      financed: "240000",
      rent: "1800",
      yearlyAmortization: "5400",
      interestRate: "1.75",
      marginalTaxRate: "30",
    })
  })

  it.each([
    [InterestType.VARIABLE, "3.1"],
    [InterestType.MIXED, "1.9"],
  ])("starts a %s loan with the rate it pays now", (interest_type, rate) => {
    const flows = [
      loanFlow(
        {
          loan_amount: 100000,
          interest_type,
          interest_rate: 0.006,
          euribor_rate: 0.025,
          fixed_interest_rate: 0.019,
        },
        "2020-01-01",
        "2050-01-01",
      ),
    ]
    expect(
      scenarioFromProperty(property({ flows }), amount => amount).interestRate,
    ).toBe(rate)
  })

  it("does without the figures it cannot know", () => {
    const scenario = scenarioFromProperty(
      property({ flows: [], analysis: null, rental_data: null }),
      amount => amount,
    )
    expect(scenario).toMatchObject({
      price: "150000",
      financed: "",
      rent: "",
      yearlyCosts: "",
      marginalTaxRate: "",
    })
    expect(buildScenarioRequest(scenario, "EUR", "6")?.loans).toEqual([])
  })
})

describe("propertyFromScenario", () => {
  const scenario = (changes: Partial<RentalScenarioInputs> = {}) => ({
    id: "a",
    slot: 0,
    name: " Flat ",
    inputs: inputs(changes),
  })

  it("carries over everything that was typed", () => {
    const draft = propertyFromScenario(
      scenario({
        renovation: "5000",
        vacancyRate: "5",
        marginalTaxRate: "30",
        yearlyAmortization: "2700",
        valueGrowth: "2",
      }),
      analysis,
      "EUR",
      t,
    )

    expect(draft.basic_info).toMatchObject({ name: "Flat", is_rented: true })
    expect(draft.purchase_info?.price).toBe(150000)
    expect(draft.purchase_info?.expenses.map(e => e.amount)).toEqual([
      15000, 5000,
    ])
    expect(draft.valuation_info).toMatchObject({
      estimated_market_value: 150000,
      annual_appreciation: 0.02,
      valuations: [{ amount: 150000, market_value: true }],
    })
    expect(draft.rental_data).toMatchObject({
      marginal_tax_rate: 0.3,
      vacancy_rate: 0.05,
      amortizations: [{ amount: 2700 }],
    })

    const [loan, cost, rent] = draft.flows!
    expect(loan.payload).toEqual({
      type: LoanType.MORTGAGE,
      loan_amount: 120000,
      principal_outstanding: 120000,
      interest_rate: 0.03,
      interest_type: InterestType.FIXED,
      monthly_interests: 300,
    })
    expect(loan.periodic_flow?.amount).toBe(505.92)
    const [since, until] = [
      loan.periodic_flow!.since,
      loan.periodic_flow!.until!,
    ].map(date => Number(date.slice(0, 4)))
    expect(until - since).toBe(30)
    expect(cost.periodic_flow).toMatchObject({
      amount: 1200,
      frequency: FlowFrequency.YEARLY,
      flow_type: FlowType.EXPENSE,
    })
    expect(rent.periodic_flow).toMatchObject({
      amount: 900,
      flow_type: FlowType.EARNING,
    })
  })

  it("leaves out what is zero, which the form would not accept", () => {
    const draft = propertyFromScenario(
      scenario({ financed: "", expenses: "", yearlyCosts: "" }),
      { ...analysis, financed: 0, debt: 0, loan_payments: 0, interests: 0 },
      "EUR",
      t,
    )
    expect(draft.flows?.map(flow => flow.flow_subtype)).toEqual([
      RealEstateFlowSubtype.RENT,
    ])
    expect(draft.purchase_info?.expenses).toEqual([])
    expect(draft.rental_data?.amortizations).toEqual([])
  })
})
