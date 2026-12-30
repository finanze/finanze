import type { RealEstateFormData } from "@/components/RealEstateFormModal"
import type { Translations } from "@/i18n"
import {
  FlowFrequency,
  FlowType,
  RealEstateFlowSubtype,
  type LoanPayload,
  type RealEstate,
  type RealEstateFlow,
  type RealEstateFlowPayload,
} from "@/types"
import { InterestType, LoanType } from "@/types/position"
import type {
  RentalAnalysis,
  RentalBuyerRequest,
  RentalCalculationRequest,
  RentalLoanRequest,
  RentalTax,
} from "@/types/rental"
import { parseNumberInput } from "@/utils/manualData"
import {
  customTax,
  defaultTaxSettings,
  isBuildingAmortized,
  type RentalTaxSettings,
} from "@/utils/rentalTax"

/** One colour each, so the lines of the chart can be told apart. */
export const MAX_SCENARIOS = 4
/** Loans apart from the main one. */
export const MAX_EXTRA_LOANS = 3
/** With less own money than this share of the cost, its rates mean nothing. */
const MIN_OWN_SHARE = 0.05

export type AmountUnit = "rate" | "amount"

/** A loan apart from the main one. */
export interface ExtraLoanInputs {
  id: string
  amount: string
  interestRate: string
  years: string
  /** Null until it is said that something is pledged. */
  pledged: string | null
}

export type ExtraLoanField = "amount" | "interestRate" | "years"

/** What is typed for one option, as text. Rates are percentages. */
export interface RentalScenarioInputs {
  price: string
  expenses: string
  expensesUnit: AmountUnit
  renovation: string
  financed: string
  financedUnit: AmountUnit
  interestRate: string
  loanYears: string
  pledged: string | null
  extraLoans: ExtraLoanInputs[]
  rent: string
  vacancyRate: string
  yearlyCosts: string
  /** Null until it is known where the taxes are paid. */
  tax: RentalTax | null
  marginalTaxRate: string
  /** Of anything but the building, unless it says so. */
  yearlyAmortization: string
  isBuildingAmortized: boolean
  marketValue: string
  saleYears: string
  saleExpenses: string
  valueGrowth: string
  rentGrowth: string
  costGrowth: string
}

export type ScenarioField = Exclude<
  keyof RentalScenarioInputs,
  | "expensesUnit"
  | "financedUnit"
  | "pledged"
  | "extraLoans"
  | "tax"
  | "isBuildingAmortized"
>

/** Who buys, the same for every option. */
export interface BuyerInputs {
  income: string
  installments: string
  availableCash: string
  maxDebtRatio: string
  rentShare: string
}

export interface RentalScenario {
  id: string
  /** Its place among the free ones, for the colour and the default name. */
  slot: number
  /** The same in the ones that come from each other. */
  mixId: string
  name: string
  inputs: RentalScenarioInputs
}

export const scenarioColor = ({ slot }: Pick<RentalScenario, "slot">) =>
  `hsl(var(--scenario-${slot + 1}))`

export const DEFAULT_INPUTS: RentalScenarioInputs = {
  price: "",
  expenses: "10",
  expensesUnit: "rate",
  renovation: "",
  financed: "70",
  financedUnit: "rate",
  interestRate: "3",
  loanYears: "25",
  pledged: null,
  extraLoans: [],
  rent: "",
  vacancyRate: "",
  yearlyCosts: "",
  tax: null,
  marginalTaxRate: "",
  yearlyAmortization: "",
  isBuildingAmortized: false,
  marketValue: "",
  saleYears: "10",
  saleExpenses: "",
  valueGrowth: "",
  rentGrowth: "",
  costGrowth: "",
}

export const DEFAULT_BUYER: BuyerInputs = {
  income: "",
  installments: "",
  availableCash: "",
  maxDebtRatio: "35",
  rentShare: "50",
}

export const newExtraLoan = (): ExtraLoanInputs => ({
  id: `${Date.now()}-${Math.random()}`,
  amount: "",
  interestRate: "6",
  years: "8",
  pledged: null,
})

export interface FieldRange {
  min: number
  max: number
  integer?: boolean
}

const RATE: FieldRange = { min: 0, max: 100 }
const GROWTH: FieldRange = { min: -50, max: 50 }
const YEARS: FieldRange = { min: 1, max: 50, integer: true }

export const FIELD_RANGES: Partial<Record<ScenarioField, FieldRange>> = {
  interestRate: RATE,
  loanYears: YEARS,
  vacancyRate: RATE,
  marginalTaxRate: RATE,
  saleYears: YEARS,
  saleExpenses: RATE,
  valueGrowth: GROWTH,
  rentGrowth: GROWTH,
  costGrowth: GROWTH,
}

const LOAN_FIELDS: ScenarioField[] = ["interestRate", "loanYears"]

export const EXTRA_LOAN_RANGES: Partial<Record<ExtraLoanField, FieldRange>> = {
  interestRate: RATE,
  years: YEARS,
}

export const BUYER_RANGES: Partial<Record<keyof BuyerInputs, FieldRange>> = {
  maxDebtRatio: RATE,
  rentShare: RATE,
}

const numberOf = (text: string) => parseNumberInput(text) ?? 0

const toText = (value: number | null | undefined, decimals = 2) =>
  value ? String(Number(value.toFixed(decimals))) : ""

/** The taxes of the country, until others are chosen. */
export function withUsualTax(
  inputs: RentalScenarioInputs,
  country: string | null,
): RentalScenarioInputs {
  if (inputs.tax || !country) return inputs
  return withTaxSettings(
    inputs,
    defaultTaxSettings(country, rate(inputs.marginalTaxRate), {
      hasBuildingAmortized: hasBuildingAmortized(inputs),
    }),
  )
}

export const taxSettingsOf = (
  inputs: RentalScenarioInputs,
): RentalTaxSettings => ({
  tax: inputs.tax ?? customTax(null),
  rate: rate(inputs.marginalTaxRate),
})

export const withTaxSettings = (
  inputs: RentalScenarioInputs,
  { tax, rate }: RentalTaxSettings,
): RentalScenarioInputs => ({
  ...inputs,
  tax,
  marginalTaxRate: rate === null ? "" : String(Number((rate * 100).toFixed(4))),
})

export const hasBuildingAmortized = (inputs: RentalScenarioInputs) =>
  inputs.isBuildingAmortized && numberOf(inputs.yearlyAmortization) > 0

const amountOf = (text: string, unit: AmountUnit, price: number) =>
  unit === "amount" ? numberOf(text) : (price * numberOf(text)) / 100

export const isPriced = (inputs: RentalScenarioInputs) =>
  numberOf(inputs.price) > 0

export const isWithin = (value: number, { min, max, integer }: FieldRange) =>
  value >= min && value <= max && (!integer || Number.isInteger(value))

/** Nothing is wrong with a loan until its amount is typed. */
export function getInvalidLoanFields(loan: ExtraLoanInputs) {
  const isBorrowed = numberOf(loan.amount) > 0
  return new Set(
    (Object.keys(EXTRA_LOAN_RANGES) as ExtraLoanField[]).filter(field => {
      const value = parseNumberInput(loan[field])
      return (
        isBorrowed &&
        (value === null || !isWithin(value, EXTRA_LOAN_RANGES[field]!))
      )
    }),
  )
}

export const getInvalidBuyerFields = (buyer: BuyerInputs) =>
  new Set(
    (Object.keys(BUYER_RANGES) as (keyof BuyerInputs)[]).filter(field => {
      const value = parseNumberInput(buyer[field])
      return value !== null && !isWithin(value, BUYER_RANGES[field]!)
    }),
  )

export function getInvalidFields(inputs: RentalScenarioInputs) {
  const hasLoan = numberOf(inputs.financed) > 0
  return new Set(
    (Object.keys(FIELD_RANGES) as ScenarioField[]).filter(field => {
      const isLoanField = LOAN_FIELDS.includes(field)
      if (isLoanField && !hasLoan) return false
      const value = parseNumberInput(inputs[field])
      if (value === null) return isLoanField
      return !isWithin(value, FIELD_RANGES[field]!)
    }),
  )
}

/** Changes between a percentage of the price and an amount of the same worth. */
export function toggleUnit(
  inputs: RentalScenarioInputs,
  field: "expenses" | "financed",
): RentalScenarioInputs {
  const unitField = `${field}Unit` as const
  const price = numberOf(inputs.price)
  const value = numberOf(inputs[field])
  const toAmount = inputs[unitField] === "rate"
  const converted = toAmount ? (price * value) / 100 : (value / price) * 100
  return {
    ...inputs,
    [unitField]: toAmount ? "amount" : "rate",
    [field]: price > 0 ? toText(converted) : "",
  }
}

const rate = (text: string) => {
  const value = parseNumberInput(text)
  return value === null ? null : value / 100
}

/** The loans that are really asked for, first the main one. */
function buildLoans(
  inputs: RentalScenarioInputs,
  currency: string,
): RentalLoanRequest[] {
  const inAmount = inputs.financedUnit === "amount"
  const newLoan = {
    frequency: FlowFrequency.MONTHLY,
    currency,
    enabled: true,
    until: null,
    amount: null,
    principal_outstanding: null,
    installment_interests: null,
  }
  const main: RentalLoanRequest = {
    ...newLoan,
    loan_amount: inAmount ? numberOf(inputs.financed) : null,
    financed_rate: inAmount ? null : rate(inputs.financed),
    interest_rate: rate(inputs.interestRate),
    years: numberOf(inputs.loanYears),
    pledged: numberOf(inputs.pledged ?? ""),
  }
  return [
    ...(numberOf(inputs.financed) > 0 ? [main] : []),
    ...borrowedLoans(inputs).map(loan => ({
      ...newLoan,
      loan_amount: numberOf(loan.amount),
      interest_rate: rate(loan.interestRate),
      years: numberOf(loan.years),
      pledged: numberOf(loan.pledged ?? ""),
    })),
  ]
}

const borrowedLoans = ({ extraLoans }: RentalScenarioInputs) =>
  extraLoans.filter(loan => numberOf(loan.amount) > 0)

/** Nothing to compare until the income or the cash are typed. */
export function buildBuyerRequest(
  buyer: BuyerInputs,
): RentalBuyerRequest | null {
  const income = numberOf(buyer.income)
  const cash = parseNumberInput(buyer.availableCash)
  if (getInvalidBuyerFields(buyer).size > 0) return null
  if (income <= 0 && cash === null) return null
  return {
    income,
    installments: numberOf(buyer.installments),
    max_debt_ratio:
      rate(buyer.maxDebtRatio) ?? numberOf(DEFAULT_BUYER.maxDebtRatio) / 100,
    rent_share: rate(buyer.rentShare) ?? 0,
    available_cash: cash,
  }
}

export function buildScenarioRequest(
  inputs: RentalScenarioInputs,
  currency: string,
  targetCoc = "",
  buyer: BuyerInputs = DEFAULT_BUYER,
): RentalCalculationRequest | null {
  if (!isPriced(inputs) || getInvalidFields(inputs).size > 0) return null
  if (inputs.extraLoans.some(loan => getInvalidLoanFields(loan).size > 0)) {
    return null
  }

  const flow = (frequency: FlowFrequency) => ({
    frequency,
    currency,
    enabled: true,
    until: null,
  })
  const price = numberOf(inputs.price)
  const expensesInAmount = inputs.expensesUnit === "amount"
  const saleYears = parseNumberInput(inputs.saleYears)

  return {
    currency,
    purchase_price: price,
    purchase_expenses: [
      numberOf(inputs.renovation),
      expensesInAmount ? numberOf(inputs.expenses) : 0,
    ],
    purchase_expense_rate: expensesInAmount ? null : rate(inputs.expenses),
    market_value: numberOf(inputs.marketValue) || price,
    rents: [{ ...flow(FlowFrequency.MONTHLY), amount: numberOf(inputs.rent) }],
    costs: [
      {
        ...flow(FlowFrequency.YEARLY),
        amount: numberOf(inputs.yearlyCosts),
        tax_deductible: true,
      },
    ],
    loans: buildLoans(inputs, currency),
    vacancy_rate: rate(inputs.vacancyRate),
    annual_amortizations: [numberOf(inputs.yearlyAmortization)],
    marginal_tax_rate: rate(inputs.marginalTaxRate),
    ...(inputs.tax && { tax: inputs.tax }),
    projection:
      saleYears === null
        ? null
        : {
            years: saleYears,
            rent_growth: rate(inputs.rentGrowth),
            cost_growth: rate(inputs.costGrowth),
            value_growth: rate(inputs.valueGrowth),
            sale_expense_rate: rate(inputs.saleExpenses),
          },
    target_coc: rate(targetCoc),
    buyer: buildBuyerRequest(buyer),
  }
}

export type ScenarioNotice = "overfinanced" | "fewOwnMoney" | "noCosts"

/** What makes the figures look better than they are. */
export function getNotices(
  inputs: RentalScenarioInputs,
  analysis: RentalAnalysis | null,
): ScenarioNotice[] {
  if (!analysis) return []
  const { own_capital: own, total_cost: cost } = analysis
  return [
    ...(own <= 0
      ? (["overfinanced"] as const)
      : own < cost * MIN_OWN_SHARE
        ? (["fewOwnMoney"] as const)
        : []),
    ...(numberOf(inputs.rent) > 0 && numberOf(inputs.yearlyCosts) <= 0
      ? (["noCosts"] as const)
      : []),
  ]
}

/** How much is financed and at which rate, as banks charge more for more. */
export interface MortgageOption {
  id: string
  financed: string
  interestRate: string
}

export interface FinancingOptions {
  mortgages: MortgageOption[]
  years: number[]
  extraLoans: ExtraLoanInputs[]
}

export const FINANCING_YEARS = [10, 15, 20, 25, 30, 35, 40]
/** The most that are worked out at once. */
export const MAX_FINANCINGS = 100

const financedShare = ({
  financed,
  financedUnit,
  price,
}: RentalScenarioInputs) =>
  Number(
    (financedUnit === "rate"
      ? numberOf(financed)
      : (numberOf(financed) / numberOf(price)) * 100
    ).toFixed(2),
  )

const financingKey = (
  mortgageId: string,
  years: number,
  loans: ExtraLoanInputs[],
) => [mortgageId, years, ...loans.map(loan => loan.id)].join("|")

/** The option that is like the scenario, if it is among the ones it starts with. */
export const currentFinancingKey = (inputs: RentalScenarioInputs) =>
  financingKey(
    String(financedShare(inputs)),
    numberOf(inputs.loanYears),
    borrowedLoans(inputs),
  )

/** Some options around what the scenario already has. */
export function financingOptionsFrom(
  inputs: RentalScenarioInputs,
): FinancingOptions {
  const { interestRate, loanYears } = inputs
  const share = financedShare(inputs)
  const shares = new Set([60, 70, 80])
  if (share > 0 && share <= 100) shares.add(share)
  const years = FINANCING_YEARS.filter(
    option => Math.abs(option - (numberOf(loanYears) || 25)) <= 5,
  )
  return {
    mortgages: [...shares]
      .sort((a, b) => a - b)
      .map(value => ({
        id: String(value),
        financed: String(value),
        interestRate: interestRate || DEFAULT_INPUTS.interestRate,
      })),
    years: years.length > 0 ? years : [25],
    extraLoans: borrowedLoans(inputs),
  }
}

/** Its key stays the same while the figures of its loans change. */
export interface FinancingOption {
  key: string
  mortgageId: string
  inputs: RentalScenarioInputs
}

/** Every option as a whole scenario, with no loans at all in the first one. */
export function combineFinancings(
  inputs: RentalScenarioInputs,
  { mortgages, years, extraLoans }: FinancingOptions,
): FinancingOption[] {
  const withLoans = (changes: Partial<RentalScenarioInputs>) => ({
    ...inputs,
    pledged: null,
    extraLoans: [],
    ...changes,
  })
  const complete = mortgages.filter(({ financed, interestRate }) => {
    const share = numberOf(financed)
    const interest = parseNumberInput(interestRate)
    return share > 0 && interest !== null && isWithin(interest, RATE)
  })
  const extras = extraLoans.filter(
    loan => numberOf(loan.amount) > 0 && getInvalidLoanFields(loan).size === 0,
  )
  return [
    {
      key: "",
      mortgageId: "",
      inputs: withLoans({ financed: "", financedUnit: "rate" }),
    },
    ...complete.flatMap(({ id, financed, interestRate }) =>
      years.flatMap(loanYears =>
        [[], ...extras.map(loan => [loan])].map(loans => ({
          key: financingKey(id, loanYears, loans),
          mortgageId: id,
          inputs: withLoans({
            financed,
            financedUnit: "rate",
            interestRate,
            loanYears: String(loanYears),
            pledged: inputs.pledged,
            extraLoans: loans,
          }),
        })),
      ),
    ),
  ]
}

/** One request with the loans of every option, in the same order. */
export function buildFinancingsRequest(
  options: FinancingOption[],
  currency: string,
  buyer: BuyerInputs,
): RentalCalculationRequest | null {
  const request =
    options.length <= MAX_FINANCINGS
      ? buildScenarioRequest(options[0].inputs, currency, "", buyer)
      : null
  return (
    request && {
      ...request,
      financings: options.map(({ inputs }) => buildLoans(inputs, currency)),
    }
  )
}

/** With the returns of every year, which the rest do without. */
export function buildEvolutionRequest(
  inputs: RentalScenarioInputs,
  currency: string,
): RentalCalculationRequest | null {
  const request = buildScenarioRequest(inputs, currency)
  return request?.projection
    ? {
        ...request,
        projection: { ...request.projection, yearly_returns: true },
      }
    : null
}

const isoDate = (date: Date) =>
  [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, "0"))
    .join("-")

const yearsBetween = (since?: string | null, until?: string | null) => {
  if (!since || !until) return null
  const days = (Date.parse(until) - Date.parse(since)) / 86_400_000
  const years = Math.round(days / 365.25)
  return years >= YEARS.min && years <= YEARS.max ? years : null
}

const currentRate = (loan: Partial<LoanPayload>) => {
  if (loan.interest_type === InterestType.VARIABLE) {
    return (loan.interest_rate ?? 0) + (loan.euribor_rate ?? 0)
  }
  if (loan.interest_type === InterestType.MIXED) {
    return loan.fixed_interest_rate ?? loan.interest_rate
  }
  return loan.interest_rate
}

/**
 * A saved property as if it were bought today at the same price, but worth what
 * it is worth now. What has been paid of its loans is left out.
 */
export function scenarioFromProperty(
  property: RealEstate,
  convert: (amount: number) => number,
  taxCountry: string | null,
): RentalScenarioInputs {
  const { analysis, rental_data: rental, purchase_info: purchase } = property
  const amount = (value: number | null | undefined) =>
    toText(value ? convert(value) : value)

  const [mainLoan, ...otherLoans] = property.flows
    .filter(flow => flow.flow_subtype === RealEstateFlowSubtype.LOAN)
    .map(({ periodic_flow: payment, payload }, index) => {
      const years = yearsBetween(payment?.since, payment?.until)
      const interest = currentRate(payload as Partial<LoanPayload>) ?? 0
      return {
        amount: analysis?.loans[index]?.loan_amount ?? 0,
        interestRate: String(Number((interest * 100).toFixed(3))),
        years: String(years ?? DEFAULT_INPUTS.loanYears),
      }
    })
    .filter(loan => loan.amount > 0)
    .sort((a, b) => b.amount - a.amount)

  return {
    ...DEFAULT_INPUTS,
    price: amount(purchase.price),
    expenses: amount(purchase.expenses.reduce((sum, e) => sum + e.amount, 0)),
    expensesUnit: "amount",
    financed: amount(mainLoan?.amount),
    financedUnit: "amount",
    interestRate: mainLoan?.interestRate ?? DEFAULT_INPUTS.interestRate,
    loanYears: mainLoan?.years ?? DEFAULT_INPUTS.loanYears,
    extraLoans: otherLoans.slice(0, MAX_EXTRA_LOANS).map(loan => ({
      ...newExtraLoan(),
      ...loan,
      amount: amount(loan.amount),
    })),
    rent: amount(analysis?.full_occupancy.income),
    vacancyRate: toText((rental?.vacancy_rate ?? 0) * 100),
    yearlyCosts: amount((analysis?.costs ?? 0) * 12),
    // the ones saved before their taxes could be set keep the same figures
    tax:
      rental?.tax ?? (rental?.marginal_tax_rate ? customTax(taxCountry) : null),
    marginalTaxRate: toText((rental?.marginal_tax_rate ?? 0) * 100),
    yearlyAmortization: amount(
      rental?.amortizations.reduce((sum, a) => sum + a.amount, 0),
    ),
    isBuildingAmortized: isBuildingAmortized(rental),
    marketValue: amount(property.valuation_info.estimated_market_value),
    valueGrowth: toText(
      (property.valuation_info.annual_appreciation ?? 0) * 100,
    ),
  }
}

/** A property to be saved with what was typed and the installment worked out. */
export function propertyFromScenario(
  { name, inputs }: RentalScenario,
  analysis: RentalAnalysis,
  currency: string,
  t: Translations,
): Partial<RealEstateFormData> {
  const { flows, amortizations, purchase } = t.realEstate
  const today = new Date()
  const price = numberOf(inputs.price)
  const yearsFromNow = (years: string) => {
    const end = new Date(today)
    end.setFullYear(today.getFullYear() + numberOf(years))
    return end
  }

  const flow = (
    flow_subtype: RealEstateFlowSubtype,
    description: string,
    icon: string,
    amount: number,
    payload: RealEstateFlowPayload,
    {
      frequency = FlowFrequency.MONTHLY,
      until = undefined as Date | undefined,
    } = {},
  ): RealEstateFlow[] =>
    amount > 0
      ? [
          {
            flow_subtype,
            description,
            payload,
            periodic_flow: {
              name: description,
              amount: Number(amount.toFixed(2)),
              flow_type:
                flow_subtype === RealEstateFlowSubtype.RENT
                  ? FlowType.EARNING
                  : FlowType.EXPENSE,
              frequency,
              category: "",
              enabled: true,
              since: isoDate(today),
              until: until && isoDate(until),
              currency,
              icon,
            },
          },
        ]
      : []

  const expense = (concept: string, amount: number) =>
    amount > 0 ? [{ concept, amount: Number(amount.toFixed(2)) }] : []
  const someRate = (text: string) => rate(text) || undefined
  const amortization = numberOf(inputs.yearlyAmortization)
  const marketValue = numberOf(inputs.marketValue) || price
  const loans = [
    ...(numberOf(inputs.financed) > 0
      ? [
          {
            type: LoanType.MORTGAGE,
            name: flows.genericNames.mortgage,
            interestRate: inputs.interestRate,
            years: inputs.loanYears,
          },
        ]
      : []),
    ...borrowedLoans(inputs).map(({ interestRate, years }) => ({
      type: LoanType.STANDARD,
      name: flows.genericNames.loan,
      interestRate,
      years,
    })),
  ]

  return {
    currency,
    basic_info: { name: name.trim(), is_residence: false, is_rented: true },
    purchase_info: {
      date: isoDate(today),
      price,
      expenses: [
        ...expense(
          purchase.expenses,
          amountOf(inputs.expenses, inputs.expensesUnit, price),
        ),
        ...expense(
          flows.purchaseConcepts.renovation,
          numberOf(inputs.renovation),
        ),
      ],
    },
    valuation_info: {
      estimated_market_value: marketValue,
      valuations: [
        { date: isoDate(today), amount: marketValue, market_value: true },
      ],
      annual_appreciation: someRate(inputs.valueGrowth) ?? null,
    },
    flows: [
      ...loans.flatMap(({ type, name, interestRate, years }, index) => {
        const terms = analysis.loans[index]
        return flow(
          RealEstateFlowSubtype.LOAN,
          name,
          "banknote",
          terms.installment,
          {
            type,
            loan_amount: terms.loan_amount,
            principal_outstanding: terms.loan_amount,
            interest_rate: rate(interestRate) ?? 0,
            interest_type: InterestType.FIXED,
            monthly_interests: Number(terms.interests.toFixed(2)),
          } satisfies LoanPayload,
          { until: yearsFromNow(years) },
        )
      }),
      ...flow(
        RealEstateFlowSubtype.COST,
        flows.costs,
        "house",
        numberOf(inputs.yearlyCosts),
        { tax_deductible: true },
        { frequency: FlowFrequency.YEARLY },
      ),
      ...flow(
        RealEstateFlowSubtype.RENT,
        flows.genericNames.rent,
        "hand-coins",
        numberOf(inputs.rent),
        {},
      ),
    ],
    rental_data: {
      tax: inputs.tax,
      marginal_tax_rate: someRate(inputs.marginalTaxRate),
      vacancy_rate: someRate(inputs.vacancyRate) ?? null,
      amortizations:
        amortization > 0
          ? [
              {
                concept: amortizations.title,
                base_amount: amortization,
                percentage: 100,
                amount: amortization,
              },
            ]
          : [],
    },
  }
}
