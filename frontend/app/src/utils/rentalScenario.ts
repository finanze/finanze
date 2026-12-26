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
import type { RentalAnalysis, RentalCalculationRequest } from "@/types/rental"
import { parseNumberInput } from "@/utils/manualData"

/** One colour each, so the lines of the chart can be told apart. */
export const MAX_SCENARIOS = 4

export type AmountUnit = "rate" | "amount"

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
  rent: string
  vacancyRate: string
  yearlyCosts: string
  marginalTaxRate: string
  yearlyAmortization: string
  marketValue: string
  saleYears: string
  saleExpenses: string
  valueGrowth: string
  rentGrowth: string
  costGrowth: string
}

export type ScenarioField = Exclude<
  keyof RentalScenarioInputs,
  "expensesUnit" | "financedUnit"
>

export interface RentalScenario {
  id: string
  /** Its place among the free ones, for the colour and the default name. */
  slot: number
  name: string
  inputs: RentalScenarioInputs
}

export const scenarioColor = ({ slot }: RentalScenario) =>
  `hsl(var(--scenario-${slot + 1}))`

export const DEFAULT_INPUTS: RentalScenarioInputs = {
  price: "",
  expenses: "10",
  expensesUnit: "rate",
  renovation: "",
  financed: "80",
  financedUnit: "rate",
  interestRate: "3",
  loanYears: "30",
  rent: "",
  vacancyRate: "",
  yearlyCosts: "",
  marginalTaxRate: "",
  yearlyAmortization: "",
  marketValue: "",
  saleYears: "10",
  saleExpenses: "",
  valueGrowth: "",
  rentGrowth: "",
  costGrowth: "",
}

interface FieldRange {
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

const numberOf = (text: string) => parseNumberInput(text) ?? 0

const toText = (value: number | null | undefined, decimals = 2) =>
  value ? String(Number(value.toFixed(decimals))) : ""

const amountOf = (text: string, unit: AmountUnit, price: number) =>
  unit === "amount" ? numberOf(text) : (price * numberOf(text)) / 100

export const isPriced = (inputs: RentalScenarioInputs) =>
  numberOf(inputs.price) > 0

export function getInvalidFields(inputs: RentalScenarioInputs) {
  const hasLoan = numberOf(inputs.financed) > 0
  return new Set(
    (Object.keys(FIELD_RANGES) as ScenarioField[]).filter(field => {
      const isLoanField = LOAN_FIELDS.includes(field)
      if (isLoanField && !hasLoan) return false
      const value = parseNumberInput(inputs[field])
      if (value === null) return isLoanField
      const { min, max, integer } = FIELD_RANGES[field]!
      return value < min || value > max || (integer && !Number.isInteger(value))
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

export function buildScenarioRequest(
  inputs: RentalScenarioInputs,
  currency: string,
  targetCoc: string,
): RentalCalculationRequest | null {
  if (!isPriced(inputs) || getInvalidFields(inputs).size > 0) return null

  const rate = (text: string) => {
    const value = parseNumberInput(text)
    return value === null ? null : value / 100
  }
  const flow = (frequency: FlowFrequency) => ({
    frequency,
    currency,
    enabled: true,
    until: null,
  })
  const price = numberOf(inputs.price)
  const inAmount = {
    expenses: inputs.expensesUnit === "amount",
    financed: inputs.financedUnit === "amount",
  }
  const saleYears = parseNumberInput(inputs.saleYears)

  return {
    currency,
    purchase_price: price,
    purchase_expenses: [
      numberOf(inputs.renovation),
      inAmount.expenses ? numberOf(inputs.expenses) : 0,
    ],
    purchase_expense_rate: inAmount.expenses ? null : rate(inputs.expenses),
    market_value: numberOf(inputs.marketValue) || price,
    rents: [{ ...flow(FlowFrequency.MONTHLY), amount: numberOf(inputs.rent) }],
    costs: [
      {
        ...flow(FlowFrequency.YEARLY),
        amount: numberOf(inputs.yearlyCosts),
        tax_deductible: true,
      },
    ],
    loans:
      numberOf(inputs.financed) > 0
        ? [
            {
              ...flow(FlowFrequency.MONTHLY),
              amount: null,
              loan_amount: inAmount.financed ? numberOf(inputs.financed) : null,
              financed_rate: inAmount.financed ? null : rate(inputs.financed),
              interest_rate: rate(inputs.interestRate),
              years: numberOf(inputs.loanYears),
              principal_outstanding: null,
              installment_interests: null,
            },
          ]
        : [],
    vacancy_rate: rate(inputs.vacancyRate),
    annual_amortizations: [numberOf(inputs.yearlyAmortization)],
    marginal_tax_rate: rate(inputs.marginalTaxRate),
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
  }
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
 * A saved property as if it were bought today at the same price, which is why
 * its current value and debt are left out.
 */
export function scenarioFromProperty(
  property: RealEstate,
  convert: (amount: number) => number,
): RentalScenarioInputs {
  const { analysis, rental_data: rental, purchase_info: purchase } = property
  const amount = (value: number | null | undefined) =>
    toText(value ? convert(value) : value)

  const mainLoan = property.flows
    .filter(flow => flow.flow_subtype === RealEstateFlowSubtype.LOAN)
    .map(flow => ({
      flow: flow.periodic_flow,
      loan: flow.payload as Partial<LoanPayload>,
    }))
    .sort((a, b) => (b.loan.loan_amount ?? 0) - (a.loan.loan_amount ?? 0))
    .at(0)
  const loanYears = yearsBetween(mainLoan?.flow?.since, mainLoan?.flow?.until)

  return {
    ...DEFAULT_INPUTS,
    price: amount(purchase.price),
    expenses: amount(purchase.expenses.reduce((sum, e) => sum + e.amount, 0)),
    expensesUnit: "amount",
    financed: amount(analysis?.financed),
    financedUnit: "amount",
    interestRate: mainLoan
      ? String(Number(((currentRate(mainLoan.loan) ?? 0) * 100).toFixed(3)))
      : DEFAULT_INPUTS.interestRate,
    loanYears: loanYears ? String(loanYears) : DEFAULT_INPUTS.loanYears,
    rent: amount(analysis?.full_occupancy.income),
    vacancyRate: toText((rental?.vacancy_rate ?? 0) * 100),
    yearlyCosts: amount((analysis?.costs ?? 0) * 12),
    marginalTaxRate: toText((rental?.marginal_tax_rate ?? 0) * 100),
    yearlyAmortization: amount(
      rental?.amortizations.reduce((sum, a) => sum + a.amount, 0),
    ),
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
  const loanEnd = new Date(today)
  loanEnd.setFullYear(today.getFullYear() + numberOf(inputs.loanYears))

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
  const rate = (text: string) => {
    const value = numberOf(text)
    return value ? value / 100 : undefined
  }
  const amortization = numberOf(inputs.yearlyAmortization)
  const marketValue = numberOf(inputs.marketValue) || price
  const loan: LoanPayload = {
    type: LoanType.MORTGAGE,
    loan_amount: analysis.financed,
    principal_outstanding: analysis.debt,
    interest_rate: rate(inputs.interestRate) ?? 0,
    interest_type: InterestType.FIXED,
    monthly_interests: Number(analysis.interests.toFixed(2)),
  }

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
      annual_appreciation: rate(inputs.valueGrowth) ?? null,
    },
    flows: [
      ...flow(
        RealEstateFlowSubtype.LOAN,
        flows.genericNames.mortgage,
        "banknote",
        analysis.loan_payments,
        loan,
        { until: loanEnd },
      ),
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
      marginal_tax_rate: rate(inputs.marginalTaxRate),
      vacancy_rate: rate(inputs.vacancyRate) ?? null,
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
