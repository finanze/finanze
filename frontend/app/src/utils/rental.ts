import {
  FlowFrequency,
  RealEstateFlowSubtype,
  type CostPayload,
  type LoanPayload,
  type PurchaseExpense,
  type RealEstateFlow,
} from "@/types"
import { InstallmentFrequency } from "@/types/position"
import type {
  RentalAnalysis,
  RentalCalculationRequest,
  RentalFlowRequest,
  RentalReturns,
  RentalTax,
} from "@/types/rental"

const INSTALLMENT_FLOW_FREQUENCY: Record<InstallmentFrequency, FlowFrequency> =
  {
    [InstallmentFrequency.WEEKLY]: FlowFrequency.WEEKLY,
    [InstallmentFrequency.BIWEEKLY]: FlowFrequency.BIWEEKLY,
    [InstallmentFrequency.SEMIMONTHLY]: FlowFrequency.SEMIMONTHLY,
    [InstallmentFrequency.MONTHLY]: FlowFrequency.MONTHLY,
    [InstallmentFrequency.BIMONTHLY]: FlowFrequency.EVERY_TWO_MONTHS,
    [InstallmentFrequency.QUARTERLY]: FlowFrequency.QUARTERLY,
    [InstallmentFrequency.SEMIANNUAL]: FlowFrequency.SEMIANNUALLY,
    [InstallmentFrequency.YEARLY]: FlowFrequency.YEARLY,
  }

export const installmentToFlowFrequency = (
  frequency?: InstallmentFrequency | null,
): FlowFrequency =>
  (frequency && INSTALLMENT_FLOW_FREQUENCY[frequency]) || FlowFrequency.MONTHLY

export const flowToInstallmentFrequency = (
  frequency?: FlowFrequency | null,
): InstallmentFrequency | undefined =>
  Object.values(InstallmentFrequency).find(
    installment => INSTALLMENT_FLOW_FREQUENCY[installment] === frequency,
  )

export const pickRentalReturns = (
  analysis: RentalAnalysis | null | undefined,
  countVacancy: boolean,
): RentalReturns | null =>
  (countVacancy && analysis?.with_vacancy) || analysis?.full_occupancy || null

interface RentalFormData {
  currency: string
  purchase_info: { price: number | null; expenses: PurchaseExpense[] }
  flows: RealEstateFlow[]
  rental_data?: {
    marginal_tax_rate?: number | null
    vacancy_rate?: number | null
    amortizations: { amount: number }[]
    tax?: RentalTax | null
  }
}

const toFlowRequest = (
  { periodic_flow: payment }: RealEstateFlow,
  currency: string,
): RentalFlowRequest => ({
  amount: payment?.amount || 0,
  frequency: payment?.frequency ?? FlowFrequency.MONTHLY,
  currency: payment?.currency || currency,
  enabled: payment?.enabled ?? false,
  until: payment?.until || null,
})

export function buildRentalRequest(
  form: RentalFormData,
  marketValue: number | null | undefined,
): RentalCalculationRequest {
  const flowsOf = (...subtypes: RealEstateFlowSubtype[]) =>
    form.flows.filter(flow => subtypes.includes(flow.flow_subtype))

  return {
    currency: form.currency,
    purchase_price: form.purchase_info.price || 0,
    purchase_expenses: form.purchase_info.expenses.map(e => e.amount || 0),
    market_value: marketValue || 0,
    rents: flowsOf(RealEstateFlowSubtype.RENT).map(flow =>
      toFlowRequest(flow, form.currency),
    ),
    costs: flowsOf(
      RealEstateFlowSubtype.COST,
      RealEstateFlowSubtype.SUPPLY,
    ).map(flow => ({
      ...toFlowRequest(flow, form.currency),
      tax_deductible: (flow.payload as CostPayload).tax_deductible ?? false,
    })),
    loans: flowsOf(RealEstateFlowSubtype.LOAN).map(flow => {
      const loan = flow.payload as Partial<LoanPayload>
      return {
        ...toFlowRequest(flow, form.currency),
        loan_amount: loan.loan_amount ?? null,
        principal_outstanding: loan.principal_outstanding ?? null,
        installment_interests: loan.monthly_interests ?? null,
        interest_rate: loan.interest_rate ?? null,
        interest_type: loan.interest_type,
        euribor_rate: loan.euribor_rate ?? null,
        fixed_years: loan.fixed_years ?? null,
        fixed_interest_rate: loan.fixed_interest_rate ?? null,
      }
    }),
    vacancy_rate: form.rental_data?.vacancy_rate ?? null,
    annual_amortizations: (form.rental_data?.amortizations ?? []).map(
      a => a.amount || 0,
    ),
    marginal_tax_rate: form.rental_data?.marginal_tax_rate ?? null,
    ...(form.rental_data?.tax && { tax: form.rental_data.tax }),
  }
}
