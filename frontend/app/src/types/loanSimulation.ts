import type { FlowFrequency } from "@/types"
import type { InstallmentFrequency } from "@/types/position"

/** Ends the loan sooner, or lowers its installments. */
export type RepaymentEffect = "TERM" | "INSTALLMENT"

export interface LoanRepaymentRequest {
  amount: number
  date: string
  /** Null when it is done once. */
  frequency: FlowFrequency | null
  until: string | null
  effect: RepaymentEffect
}

/** Rates are fractions. Either the installments or the installment is given. */
export interface LoanSimulationRequest {
  principal: number
  interest_rate: number
  first_installment: string
  installments: number | null
  installment: number | null
  frequency: InstallmentFrequency
  rate_changes: { date: string; interest_rate: number }[]
  repayment_fee_rate: number
  scenarios: LoanRepaymentRequest[][]
  returns: number[]
  with_periods: boolean
}

export interface LoanPeriod {
  date: string
  interests: number
  principal: number
  repaid: number
  fee: number
  outstanding: number
}

export interface LoanSchedule {
  installments: number
  end: string
  first_installment: number
  last_installment: number
  interests: number
  total: number
  periods: LoanPeriod[] | null
}

export interface LoanScenarioResult extends LoanSchedule {
  repaid: number
  fees: number
  savings: number
  installments_saved: number
  /** Null while nothing is repaid, and zero when it is never worth it. */
  break_even_return: number | null
  /** One for each of the returns that were asked. */
  advantages: number[]
}

export interface LoanSimulation {
  start: string
  loan: LoanSchedule
  scenarios: LoanScenarioResult[]
}
