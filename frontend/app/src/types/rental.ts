import type { FlowFrequency } from "@/types"
import type { InterestType } from "@/types/position"

export interface RentalFlowRequest {
  amount: number
  frequency: FlowFrequency
  currency: string
  enabled: boolean
  until: string | null
}

export interface RentalCostRequest extends RentalFlowRequest {
  tax_deductible: boolean
}

/** Without an amount the loan is a new one, and its installment is worked out. */
export interface RentalLoanRequest extends Omit<RentalFlowRequest, "amount"> {
  amount: number | null
  loan_amount: number | null
  principal_outstanding: number | null
  installment_interests: number | null
  financed_rate?: number | null
  interest_rate?: number | null
  interest_type?: InterestType
  euribor_rate?: number | null
  fixed_years?: number | null
  fixed_interest_rate?: number | null
  years?: number | null
  pledged?: number | null
}

export type RentalTaxReductionBase = "INCOME" | "PROFIT"

export type RentalTaxLosses =
  "NOT_COMPENSATED" | "COMPENSATED" | "COMPENSATED_EXCEPT_INTERESTS"

/** What the taxes on rents of most countries have in common, as fractions. */
export interface RentalTax {
  country: string | null
  /** Null when it is not like any of the known ones. */
  regime: string | null
  deduct_costs: boolean
  deduct_interests: boolean
  deduct_amortizations: boolean
  /** False when they only count for the time it is rented. */
  deduct_while_vacant: boolean
  /** Null when only the other amortizations count. */
  building_amortization_rate: number | null
  building_share: number | null
  reduction_rate: number
  reduction_base: RentalTaxReductionBase
  surcharge_rate: number
  losses: RentalTaxLosses
}

/** What a bank looks at in who asks for the loans. */
export interface RentalBuyerRequest {
  income: number | null
  installments: number
  max_debt_ratio: number
  rent_share: number
  available_cash: number | null
}

export interface RentalProjectionRequest {
  years: number
  rent_growth: number | null
  cost_growth: number | null
  value_growth: number | null
  sale_expense_rate: number | null
  /** Only worked out when asked for. */
  yearly_returns?: boolean
}

export interface RentalCalculationRequest {
  currency: string
  purchase_price: number
  purchase_expenses: number[]
  purchase_expense_rate?: number | null
  market_value: number
  rents: RentalFlowRequest[]
  costs: RentalCostRequest[]
  loans: RentalLoanRequest[]
  vacancy_rate: number | null
  annual_amortizations: number[]
  marginal_tax_rate: number | null
  tax?: RentalTax
  projection?: RentalProjectionRequest | null
  target_coc?: number | null
  buyer?: RentalBuyerRequest | null
  /** Other sets of loans to compare for the same rental. */
  financings?: RentalLoanRequest[][]
}

/** How the taxable base is reached from the rent. */
export interface RentalTaxDetail {
  costs: number
  interests: number
  amortizations: number
  reduction: number
  base: number
}

/** Amounts are monthly and rates are fractions. */
export interface RentalReturns {
  income: number
  cashflow: number
  tax_deductible: number
  taxable_base: number
  /** Below zero when it is saved from other income. */
  tax: number | null
  net_cashflow: number | null
  roi: number | null
  coc: number | null
  coc_with_amortization: number | null
  net_coc: number | null
  roe: number | null
  debt_coverage: number | null
  tax_detail: RentalTaxDetail
  /** Since the purchase and with the rent alone. */
  payback_months: number | null
  /** Only when the rent or the costs grow. */
  payback_months_without_growth: number | null
}

/** One year, with what selling at its end would leave. */
export interface RentalPeriod {
  end: string
  income: number
  costs: number
  loan_payments: number
  interests: number
  tax: number | null
  net_cashflow: number
  market_value: number
  debt: number
  profit: number
}

export interface RentalYearReturns {
  coc: number | null
  /** The yearly return of selling at the end of that year. */
  irr: number | null
}

export interface RentalProjection {
  periods: RentalPeriod[]
  profit: number
  /** Asked for along the way, on top of the own capital. */
  cash_to_add: number
  irr: number | null
  yearly_returns: RentalYearReturns[] | null
}

export interface RentalTargets {
  max_purchase_price: number | null
  min_rent: number | null
}

export interface RentalAffordability {
  debt_ratio: number | null
  debt_ratio_without_rent: number | null
  spare_installment: number | null
  cash_left: number | null
  within_limits: boolean
}

export interface RentalLoanTerms {
  loan_amount: number
  installment: number
  interests: number
}

export interface RentalAnalysis {
  total_cost: number
  financed: number
  own_capital: number
  market_value: number
  debt: number
  equity: number
  costs: number
  loan_payments: number
  interests: number
  total_expenses: number
  full_occupancy: RentalReturns
  gross_yield: number | null
  vacancy_rate: number | null
  vacancy_loss: number | null
  with_vacancy: RentalReturns | null
  projection: RentalProjection | null
  targets: RentalTargets | null
  pledged: number
  loans: RentalLoanTerms[]
  affordability: RentalAffordability | null
  /** Without the years of their projection. */
  financings: RentalAnalysis[]
}
