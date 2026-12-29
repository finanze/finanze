import type { RentalCalculationRequest } from "@/types/rental"
import type { SavedCalculation, SavedData } from "@/types/savedCalculation"
import { parseNumberInput } from "@/utils/manualData"
import {
  buildScenarioRequest,
  DEFAULT_BUYER,
  DEFAULT_INPUTS,
  type BuyerInputs,
  type FinancingOptions,
  type RentalScenario,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

/** The financing options that are combined and the ones chosen among them. */
export interface FinancingMix {
  options: FinancingOptions
  chosen: (string | null)[]
}

/** Everything that is typed in the calculator, which is what gets saved. */
export interface RentalCalculation {
  scenarios: RentalScenario[]
  selectedId: string
  target: string
  buyer: BuyerInputs
  /** By the mix of their scenarios, once they are changed. */
  mixes: Record<string, FinancingMix>
}

export const newScenario = (
  slot: number,
  inputs: RentalScenarioInputs = DEFAULT_INPUTS,
  name = "",
  mixId?: string,
): RentalScenario => {
  const id = `${slot}-${Date.now()}`
  return { id, slot, mixId: mixId ?? id, name, inputs }
}

export const newRentalCalculation = (): RentalCalculation => {
  const scenario = newScenario(0)
  return {
    scenarios: [scenario],
    selectedId: scenario.id,
    target: "6",
    buyer: DEFAULT_BUYER,
    mixes: {},
  }
}

export const selectedScenario = ({
  scenarios,
  selectedId,
}: RentalCalculation) =>
  scenarios.find(({ id }) => id === selectedId) ?? scenarios[0]

/** With other ids, so nothing of what was on the screen stays. */
export function restoreRentalCalculation(
  saved: RentalCalculation,
): RentalCalculation {
  const mixIds = new Map<string, string>()
  const scenarios = saved.scenarios.map(({ slot, inputs, name, mixId }) => {
    const scenario = newScenario(
      slot,
      { ...DEFAULT_INPUTS, ...inputs },
      name,
      mixIds.get(mixId),
    )
    mixIds.set(mixId, scenario.mixId)
    return scenario
  })
  const selected = saved.scenarios.indexOf(selectedScenario(saved))
  return {
    scenarios,
    selectedId: scenarios[selected].id,
    target: saved.target,
    buyer: { ...DEFAULT_BUYER, ...saved.buyer },
    mixes: Object.fromEntries(
      [...mixIds].flatMap(([savedId, id]) =>
        saved.mixes[savedId] ? [[id, saved.mixes[savedId]]] : [],
      ),
    ),
  }
}

/** Everything but the ids and which one is selected. */
export const rentalFingerprint = ({
  scenarios,
  target,
  buyer,
  mixes,
}: RentalCalculation) =>
  JSON.stringify([
    scenarios.map(({ slot, name, inputs, mixId }) => [
      slot,
      name,
      inputs,
      mixes[mixId],
    ]),
    target,
    buyer,
  ])

/** The scenario that was selected in a saved one, which stands for it. */
export function mainOfSaved({ data }: SavedCalculation) {
  const saved = data as SavedData<RentalCalculation>
  return {
    currency: saved.currency,
    count: saved.scenarios.length,
    inputs: { ...DEFAULT_INPUTS, ...selectedScenario(saved).inputs },
  }
}

/** Only for the figures of today, as there may be many to work out. */
export function savedRentalRequest(
  calculation: SavedCalculation,
): RentalCalculationRequest | null {
  const { inputs, currency } = mainOfSaved(calculation)
  const request = buildScenarioRequest(inputs, currency)
  return request && { ...request, projection: null }
}

/** The same scenario in another currency. */
export function convertScenarioInputs(
  inputs: RentalScenarioInputs,
  convert: (amount: number) => number,
): RentalScenarioInputs {
  const amount = (text: string) => {
    const value = parseNumberInput(text)
    return value === null ? text : String(Number(convert(value).toFixed(2)))
  }
  const optional = (text: string | null) =>
    text === null ? null : amount(text)
  return {
    ...inputs,
    price: amount(inputs.price),
    expenses:
      inputs.expensesUnit === "amount"
        ? amount(inputs.expenses)
        : inputs.expenses,
    renovation: amount(inputs.renovation),
    financed:
      inputs.financedUnit === "amount"
        ? amount(inputs.financed)
        : inputs.financed,
    pledged: optional(inputs.pledged),
    extraLoans: inputs.extraLoans.map(loan => ({
      ...loan,
      amount: amount(loan.amount),
      pledged: optional(loan.pledged),
    })),
    rent: amount(inputs.rent),
    yearlyCosts: amount(inputs.yearlyCosts),
    yearlyAmortization: amount(inputs.yearlyAmortization),
    marketValue: amount(inputs.marketValue),
  }
}
