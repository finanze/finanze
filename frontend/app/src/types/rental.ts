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

export interface RentalLoanRequest extends RentalFlowRequest {
  loan_amount: number | null
  principal_outstanding: number | null
  installment_interests: number | null
}

export interface RentalCalculationRequest {
  currency: string
  purchase_price: number
  purchase_expenses: number[]
  market_value: number
  rents: RentalFlowRequest[]
  costs: RentalCostRequest[]
  loans: RentalLoanRequest[]
  vacancy_rate: number | null
  annual_amortizations: number[]
  marginal_tax_rate: number | null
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
  payback_months: number | null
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
  total_expenses: number
  full_occupancy: RentalReturns
  vacancy_rate: number | null
  vacancy_loss: number | null
  with_vacancy: RentalReturns | null
}
