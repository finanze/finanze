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
  buildBuyerRequest,
  buildEvolutionRequest,
  buildFinancingsRequest,
  buildScenarioRequest,
  combineFinancings,
  currentFinancingKey,
  DEFAULT_BUYER,
  DEFAULT_INPUTS,
  financingOptionsFrom,
  getInvalidFields,
  getNotices,
  MAX_FINANCINGS,
  propertyFromScenario,
  scenarioFromProperty,
  toggleUnit,
  withUsualTax,
  type ExtraLoanInputs,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"
import { customTax } from "@/utils/rentalTax"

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
const extraLoan = (
  changes: Partial<ExtraLoanInputs> = {},
): ExtraLoanInputs => ({
  id: "extra",
  amount: "15000",
  interestRate: "6.5",
  years: "8",
  pledged: null,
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
      financed_rate: 0.7,
      interest_rate: 0.03,
      years: 25,
      pledged: 0,
    })
    expect(request.buyer).toBeNull()
  })

  it("adds the other loans and what is pledged for each one", () => {
    const request = buildScenarioRequest(
      inputs({
        pledged: "10000",
        extraLoans: [
          extraLoan({ pledged: "20000" }),
          extraLoan({ id: "b", amount: "", interestRate: "" }),
        ],
      }),
      "EUR",
    )!

    expect(request.loans).toHaveLength(2)
    expect(request.loans[0].pledged).toBe(10000)
    expect(request.loans[1]).toMatchObject({
      amount: null,
      loan_amount: 15000,
      interest_rate: 0.065,
      years: 8,
      pledged: 20000,
    })
  })

  it("can have other loans without a main one", () => {
    const request = buildScenarioRequest(
      inputs({ financed: "", extraLoans: [extraLoan()] }),
      "EUR",
    )
    expect(request?.loans.map(loan => loan.loan_amount)).toEqual([15000])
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
    [
      "another loan without interest",
      { extraLoans: [extraLoan({ interestRate: "" })] },
    ],
    ["another loan too long", { extraLoans: [extraLoan({ years: "51" })] }],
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
    expect(amount).toMatchObject({ financed: "105000", financedUnit: "amount" })
    expect(toggleUnit(amount, "financed")).toMatchObject({
      financed: "70",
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

describe("buildBuyerRequest", () => {
  it("asks for nothing until there is something to compare", () => {
    expect(buildBuyerRequest(DEFAULT_BUYER)).toBeNull()
    expect(
      buildBuyerRequest({ ...DEFAULT_BUYER, installments: "300" }),
    ).toBeNull()
    expect(
      buildBuyerRequest({
        ...DEFAULT_BUYER,
        income: "2000",
        rentShare: "101",
      }),
    ).toBeNull()
  })

  it("turns percentages into fractions", () => {
    expect(
      buildBuyerRequest({
        ...DEFAULT_BUYER,
        income: "2800",
        installments: "300",
      }),
    ).toEqual({
      income: 2800,
      installments: 300,
      max_debt_ratio: 0.35,
      rent_share: 0.5,
      available_cash: null,
    })
  })

  it("takes having no cash at all as an answer", () => {
    const request = buildBuyerRequest({
      ...DEFAULT_BUYER,
      availableCash: "0",
      maxDebtRatio: "",
      rentShare: "",
    })
    expect(request).toMatchObject({
      available_cash: 0,
      max_debt_ratio: 0.35,
      rent_share: 0,
    })
  })
})

describe("getNotices", () => {
  const costing = (own_capital: number) =>
    ({ own_capital, total_cost: 100000 }) as RentalAnalysis

  it.each([
    [-1, ["overfinanced"]],
    [0, ["overfinanced"]],
    [4999, ["fewOwnMoney"]],
    [5000, []],
  ])("with %s of own money", (own, expected) => {
    expect(getNotices(inputs(), costing(own))).toEqual(expected)
  })

  it("warns about a rent without costs", () => {
    const withoutCosts = inputs({ yearlyCosts: "" })
    expect(getNotices(withoutCosts, costing(50000))).toEqual(["noCosts"])
    expect(getNotices({ ...withoutCosts, rent: "" }, costing(50000))).toEqual(
      [],
    )
    expect(getNotices(withoutCosts, null)).toEqual([])
  })
})

describe("financings", () => {
  it("starts around what the scenario has", () => {
    expect(
      financingOptionsFrom(
        inputs({ financed: "65", loanYears: "20", interestRate: "2.8" }),
      ),
    ).toMatchObject({
      mortgages: [60, 65, 70, 80].map(financed => ({
        financed: String(financed),
        interestRate: "2.8",
      })),
      years: [15, 20, 25],
      extraLoans: [],
    })
    expect(
      financingOptionsFrom(
        inputs({ financed: "105000", financedUnit: "amount" }),
      ).mortgages.map(mortgage => mortgage.financed),
    ).toEqual(["60", "70", "80"])
  })

  it("combines every option, first without loans at all", () => {
    const combined = combineFinancings(
      inputs({ pledged: "9000", extraLoans: [extraLoan()] }),
      {
        mortgages: [
          { id: "a", financed: "60", interestRate: "3" },
          { id: "b", financed: "80", interestRate: "3.5" },
          { id: "c", financed: "", interestRate: "3" },
          { id: "d", financed: "90", interestRate: "" },
        ],
        years: [20, 30],
        extraLoans: [
          extraLoan({ id: "b", amount: "8000" }),
          extraLoan({ id: "c", amount: "" }),
          extraLoan({ id: "d", years: "0" }),
        ],
      },
    )
    expect(
      combined.map(({ inputs: option }) => [
        option.financed,
        option.interestRate,
        option.loanYears,
        option.pledged,
        option.extraLoans.map(loan => loan.amount).join(),
      ]),
    ).toEqual([
      ["", "3", "25", null, ""],
      ["60", "3", "20", "9000", ""],
      ["60", "3", "20", "9000", "8000"],
      ["60", "3", "30", "9000", ""],
      ["60", "3", "30", "9000", "8000"],
      ["80", "3.5", "20", "9000", ""],
      ["80", "3.5", "20", "9000", "8000"],
      ["80", "3.5", "30", "9000", ""],
      ["80", "3.5", "30", "9000", "8000"],
    ])

    const request = buildFinancingsRequest(combined, "EUR", DEFAULT_BUYER)!
    expect(request.loans).toEqual([])
    expect(request.target_coc).toBeNull()
    expect(request.financings?.map(loans => loans.length)).toEqual([
      0, 1, 2, 1, 2, 1, 2, 1, 2,
    ])
  })

  it.each([
    inputs(),
    inputs({ extraLoans: [extraLoan()] }),
    inputs({ financed: "100000", financedUnit: "amount", loanYears: "30" }),
  ])("knows which option is the one of the scenario", scenario => {
    const options = financingOptionsFrom(scenario)
    const key = currentFinancingKey(scenario)
    const find = (changes = {}) =>
      combineFinancings(scenario, { ...options, ...changes }).filter(
        option => option.key === key,
      )

    const [option, ...others] = find()
    expect(others).toEqual([])
    expect(option.inputs.loanYears).toBe(scenario.loanYears)
    expect(option.inputs.extraLoans).toEqual(scenario.extraLoans)
    expect(option.inputs.financed).toBe(
      scenario.financedUnit === "rate" ? scenario.financed : "66.67",
    )

    // and it is still the same one after negotiating its rate
    const mortgages = options.mortgages.map(m => ({ ...m, interestRate: "2" }))
    expect(find({ mortgages })[0].inputs.interestRate).toBe("2")
  })

  it("asks for the returns of each year only to see them", () => {
    expect(
      buildEvolutionRequest(inputs({ saleYears: "8" }), "EUR")?.projection,
    ).toMatchObject({ years: 8, yearly_returns: true })
    expect(buildEvolutionRequest(inputs({ saleYears: "" }), "EUR")).toBeNull()
  })

  it("asks for nothing with too many options", () => {
    const options = Array.from({ length: MAX_FINANCINGS + 1 }, () => ({
      key: "",
      mortgageId: "",
      inputs: inputs(),
    }))
    expect(buildFinancingsRequest(options, "EUR", DEFAULT_BUYER)).toBeNull()
    expect(
      buildFinancingsRequest(options.slice(1), "EUR", DEFAULT_BUYER)
        ?.financings,
    ).toHaveLength(MAX_FINANCINGS)
  })
})

const analysis = {
  financed: 120000,
  debt: 120000,
  costs: 100,
  loan_payments: 505.9248,
  interests: 300,
  loans: [
    { loan_amount: 20000, installment: 396.02, interests: 116.67 },
    { loan_amount: 100000, installment: 411.77, interests: 145.83 },
  ],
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
  it("takes the figures of the property and each loan with its own terms", () => {
    expect(scenarioFromProperty(property(), amount => amount, "ES")).toEqual({
      ...DEFAULT_INPUTS,
      price: "150000",
      expenses: "13500",
      expensesUnit: "amount",
      financed: "100000",
      financedUnit: "amount",
      interestRate: "1.75",
      loanYears: "25",
      extraLoans: [
        extraLoan({
          id: expect.any(String),
          amount: "20000",
          interestRate: "7",
          years: "5",
        }),
      ],
      rent: "900",
      vacancyRate: "5",
      yearlyCosts: "1200",
      tax: customTax("ES"),
      marginalTaxRate: "30",
      yearlyAmortization: "2700",
      isBuildingAmortized: true,
      marketValue: "210000",
      valueGrowth: "2.5",
    })
  })

  it("converts the amounts but not the percentages", () => {
    const scenario = scenarioFromProperty(
      property(),
      amount => amount * 2,
      "ES",
    )
    expect(scenario).toMatchObject({
      price: "300000",
      financed: "200000",
      extraLoans: [{ amount: "40000", interestRate: "7" }],
      rent: "1800",
      yearlyAmortization: "5400",
      marketValue: "420000",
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
      scenarioFromProperty(property({ flows }), amount => amount, "ES")
        .interestRate,
    ).toBe(rate)
  })

  it("does without the figures it cannot know", () => {
    const scenario = scenarioFromProperty(
      property({ flows: [], analysis: null, rental_data: null }),
      amount => amount,
      "ES",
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

describe("the taxes of an option", () => {
  it("start with the ones of the country, and are sent and saved", () => {
    const withTax = withUsualTax(
      inputs({ marginalTaxRate: "37", financed: "" }),
      "ES",
    )
    expect(withTax.tax).toMatchObject({ country: "ES", regime: "home" })
    expect(buildScenarioRequest(withTax, "EUR", "6")).toMatchObject({
      marginal_tax_rate: 0.37,
      tax: { regime: "home", reduction_rate: 0.5 },
    })
    expect(
      propertyFromScenario(
        { id: "a", slot: 0, mixId: "a", name: "", inputs: withTax },
        { ...analysis, financed: 0, debt: 0, loans: [] },
        "EUR",
        t,
      ).rental_data,
    ).toMatchObject({ marginal_tax_rate: 0.37, tax: { regime: "home" } })
  })

  it("bring their own rate where it is the same for everyone", () => {
    expect(withUsualTax(inputs(), "IT").marginalTaxRate).toBe("21")
    expect(withUsualTax(inputs(), "ES").marginalTaxRate).toBe("")
  })

  it("amortize the building unless it came with the property", () => {
    const furniture = inputs({ yearlyAmortization: "500" })
    expect(withUsualTax(furniture, "ES").tax?.building_amortization_rate).toBe(
      0.03,
    )
    const loaded = { ...furniture, isBuildingAmortized: true }
    expect(
      withUsualTax(loaded, "ES").tax?.building_amortization_rate,
    ).toBeNull()
    expect(
      withUsualTax({ ...loaded, yearlyAmortization: "" }, "ES").tax
        ?.building_amortization_rate,
    ).toBe(0.03)
  })

  it("stay as they are once chosen, or without a country", () => {
    const chosen = inputs({ tax: customTax("PT") })
    expect(withUsualTax(chosen, "ES")).toBe(chosen)
    const unknown = inputs()
    expect(withUsualTax(unknown, null)).toBe(unknown)
    expect(buildScenarioRequest(unknown, "EUR", "6")).not.toHaveProperty("tax")
  })
})

describe("propertyFromScenario", () => {
  const scenario = (changes: Partial<RentalScenarioInputs> = {}) => ({
    id: "a",
    slot: 0,
    mixId: "a",
    name: " Flat ",
    inputs: inputs(changes),
  })

  it("carries over everything that was typed", () => {
    const draft = propertyFromScenario(
      scenario({
        extraLoans: [extraLoan()],
        renovation: "5000",
        vacancyRate: "5",
        marginalTaxRate: "30",
        yearlyAmortization: "2700",
        valueGrowth: "2",
      }),
      {
        ...analysis,
        loans: [
          { loan_amount: 105000, installment: 497.921, interests: 262.5 },
          { loan_amount: 15000, installment: 200.794, interests: 81.25 },
        ],
      },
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

    const [mortgage, loan, cost, rent] = draft.flows!
    expect(mortgage.payload).toEqual({
      type: LoanType.MORTGAGE,
      loan_amount: 105000,
      principal_outstanding: 105000,
      interest_rate: 0.03,
      interest_type: InterestType.FIXED,
      monthly_interests: 262.5,
    })
    expect(mortgage.periodic_flow?.amount).toBe(497.92)
    expect(loan.payload).toEqual({
      type: LoanType.STANDARD,
      loan_amount: 15000,
      principal_outstanding: 15000,
      interest_rate: 0.065,
      interest_type: InterestType.FIXED,
      monthly_interests: 81.25,
    })
    expect(loan.periodic_flow?.amount).toBe(200.79)
    const years = [mortgage, loan].map(({ periodic_flow: payment }) => {
      const [since, until] = [payment!.since, payment!.until!].map(date =>
        Number(date.slice(0, 4)),
      )
      return until - since
    })
    expect(years).toEqual([25, 8])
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
      { ...analysis, financed: 0, debt: 0, loans: [] },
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
