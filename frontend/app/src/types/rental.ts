import type { FlowFrequency } from "@/types"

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
  years?: number | null
}

export interface RentalProjectionRequest {
  years: number
  rent_growth: number | null
  cost_growth: number | null
  value_growth: number | null
  sale_expense_rate: number | null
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
  projection?: RentalProjectionRequest | null
  target_coc?: number | null
}

/** Amounts are monthly and rates are fractions. */
export interface RentalReturns {
  income: number
  cashflow: number
  tax_deductible: number
  taxable_base: number
  tax: number | null
  net_cashflow: number | null
  roi: number | null
  coc: number | null
  coc_with_amortization: number | null
  net_coc: number | null
  roe: number | null
  debt_coverage: number | null
  payback_months: number | null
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

export interface RentalProjection {
  periods: RentalPeriod[]
  profit: number
  irr: number | null
}

export interface RentalTargets {
  max_purchase_price: number | null
  min_rent: number | null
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
}
