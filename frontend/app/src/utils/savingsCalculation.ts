import { SavingsPeriodicity, type SavingsCalculationRequest } from "@/types"

export type SavingsMode = "contribution" | "target" | "years" | "retirement"

export interface SavingsScenario {
  id: string
  name: string
  annualReturn: string
  contribution: string
  targetAmount: string
}

/** Everything that is typed in the calculator, which is what gets saved. */
export interface SavingsCalculation {
  baseAmount: string
  years: string
  periodicity: SavingsPeriodicity
  mode: SavingsMode
  scenarios: SavingsScenario[]
  enableRetirement: boolean
  withdrawalAmount: string
  withdrawalYears: string
}

type ScenarioErrors = Partial<
  Record<"annualReturn" | "contribution" | "targetAmount", boolean>
>

export interface SavingsErrors {
  years?: boolean
  scenarios?: Record<string, ScenarioErrors>
  retirement?: { withdrawalAmount?: boolean; withdrawalYears?: boolean }
}

export const newSavingsScenario = (
  id: string,
  annualReturn: string,
): SavingsScenario => ({
  id,
  name: "",
  annualReturn,
  contribution: "500",
  targetAmount: "",
})

export const newSavingsCalculation = (): SavingsCalculation => ({
  baseAmount: "",
  years: "",
  periodicity: SavingsPeriodicity.MONTHLY,
  mode: "contribution",
  scenarios: [newSavingsScenario("1", "7")],
  enableRetirement: false,
  withdrawalAmount: "",
  withdrawalYears: "",
})

export const restoreSavingsCalculation = (
  saved: SavingsCalculation,
): SavingsCalculation => ({ ...newSavingsCalculation(), ...saved })

export const savingsFingerprint = (calculation: SavingsCalculation) =>
  JSON.stringify(calculation)

const decimalOf = (text: string) => {
  const value = parseFloat(text.replace(",", "."))
  return isNaN(value) ? null : value
}
const integerOf = (text: string) => {
  const value = parseInt(text.replace(",", "."))
  return isNaN(value) ? null : value
}

/** What has to be asked for, or which fields keep it from being complete. */
export function buildSavingsRequest({
  baseAmount,
  years,
  periodicity,
  mode,
  scenarios,
  enableRetirement,
  withdrawalAmount,
  withdrawalYears,
}: SavingsCalculation): {
  request: SavingsCalculationRequest | null
  errors: SavingsErrors
} {
  const errors: SavingsErrors = {}

  const wantedYears = mode === "years" ? null : integerOf(years)
  if (mode !== "years" && (wantedYears === null || wantedYears <= 0)) {
    errors.years = true
  }

  const needsContribution = mode === "contribution" || mode === "years"
  const needsTarget = mode === "target" || mode === "years"
  const scenarioErrors: Record<string, ScenarioErrors> = {}
  const scenarioRequests = scenarios.map(scenario => {
    const annualReturn = decimalOf(scenario.annualReturn)
    const contribution = needsContribution
      ? decimalOf(scenario.contribution)
      : null
    const target = needsTarget ? decimalOf(scenario.targetAmount) : null
    const missing: ScenarioErrors = {
      ...(annualReturn === null && { annualReturn: true }),
      ...(needsContribution && contribution === null && { contribution: true }),
      ...(needsTarget && target === null && { targetAmount: true }),
    }
    if (Object.keys(missing).length > 0) scenarioErrors[scenario.id] = missing
    return {
      id: scenario.id,
      annual_market_performance: (annualReturn ?? 0) / 100,
      periodic_contribution: contribution,
      target_amount: target,
    }
  })
  if (Object.keys(scenarioErrors).length > 0) errors.scenarios = scenarioErrors

  const withdrawal = {
    withdrawal_amount: decimalOf(withdrawalAmount),
    withdrawal_years: integerOf(withdrawalYears),
  }
  if (
    enableRetirement &&
    !withdrawal.withdrawal_amount &&
    !withdrawal.withdrawal_years
  ) {
    errors.retirement = {
      withdrawalAmount: !withdrawalAmount,
      withdrawalYears: !withdrawalYears,
    }
  }

  const isComplete = scenarios.length > 0 && Object.keys(errors).length === 0
  return {
    request: isComplete
      ? {
          base_amount: decimalOf(baseAmount) ?? 0,
          years: wantedYears,
          periodicity,
          scenarios: scenarioRequests,
          retirement: enableRetirement ? withdrawal : null,
        }
      : null,
    errors,
  }
}
