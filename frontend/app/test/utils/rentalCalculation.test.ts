import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  SavedCalculationType,
  type SavedCalculation,
} from "@/types/savedCalculation"
import {
  convertScenarioInputs,
  mainOfSaved,
  newRentalCalculation,
  newScenario,
  rentalFingerprint,
  restoreRentalCalculation,
  savedRentalRequest,
  type RentalCalculation,
} from "@/utils/rentalCalculation"
import {
  DEFAULT_INPUTS,
  financingOptionsFrom,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

const FLAT = { ...DEFAULT_INPUTS, price: "150000", rent: "900" }
const HAGGLED = { ...FLAT, price: "135000" }

const MIX = { options: financingOptionsFrom(FLAT), chosen: ["a", null] }

/** A flat and a cheaper copy that shares its mix, plus another one apart. */
const typed = (): RentalCalculation => {
  const flat = newScenario(0, FLAT, "Flat")
  const haggled = newScenario(1, HAGGLED, "Haggled", flat.mixId)
  const house = newScenario(2, { ...FLAT, rent: "1200" })
  return {
    ...newRentalCalculation(),
    scenarios: [flat, haggled, house],
    selectedId: haggled.id,
    target: "8",
    mixes: { [flat.mixId]: MIX },
  }
}

const savedOf = (
  calculation: RentalCalculation,
  currency = "EUR",
): SavedCalculation => ({
  id: "saved",
  type: SavedCalculationType.RENTAL,
  name: "Flat",
  data: JSON.parse(JSON.stringify({ ...calculation, currency })),
  created_at: "2026-12-29T10:00:00Z",
  updated_at: "2026-12-29T10:00:00Z",
})

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

describe("restoreRentalCalculation", () => {
  it("brings everything back under other ids", () => {
    const saved = typed()
    vi.advanceTimersByTime(1000)

    const restored = restoreRentalCalculation(saved)

    const ids = saved.scenarios.map(({ id }) => id)
    expect(restored.scenarios.some(({ id }) => ids.includes(id))).toBe(false)
    expect(
      restored.scenarios.map(({ name, inputs }) => [name, inputs]),
    ).toEqual(saved.scenarios.map(({ name, inputs }) => [name, inputs]))
    expect(restored.selectedId).toBe(restored.scenarios[1].id)
    expect(restored.target).toBe("8")
  })

  it("keeps the mix of the scenarios that share it", () => {
    const saved = typed()
    vi.advanceTimersByTime(1000)

    const { scenarios, mixes } = restoreRentalCalculation(saved)

    expect(scenarios[1].mixId).toBe(scenarios[0].mixId)
    expect(scenarios[2].mixId).not.toBe(scenarios[0].mixId)
    expect(mixes).toEqual({ [scenarios[0].mixId]: MIX })
  })

  it("fills in the fields that did not exist when it was saved", () => {
    const saved = typed()
    const older: Partial<RentalScenarioInputs> = { ...FLAT }
    delete older.costGrowth
    saved.scenarios[0].inputs = older as RentalScenarioInputs

    const [first] = restoreRentalCalculation(saved).scenarios

    expect(first.inputs).toEqual(FLAT)
  })
})

describe("rentalFingerprint", () => {
  it("is the same after saving and opening it", () => {
    const calculation = typed()
    const fingerprint = rentalFingerprint(calculation)
    vi.advanceTimersByTime(1000)

    expect(rentalFingerprint(restoreRentalCalculation(calculation))).toBe(
      fingerprint,
    )
  })

  it("does not depend on which scenario is selected", () => {
    const calculation = typed()

    expect(
      rentalFingerprint({
        ...calculation,
        selectedId: calculation.scenarios[0].id,
      }),
    ).toBe(rentalFingerprint(calculation))
  })

  it.each<[string, (calculation: RentalCalculation) => RentalCalculation]>([
    ["the target", c => ({ ...c, target: "9" })],
    ["the buyer", c => ({ ...c, buyer: { ...c.buyer, income: "3000" } })],
    ["the scenarios", c => ({ ...c, scenarios: c.scenarios.slice(0, 2) })],
    [
      "a name",
      c => ({
        ...c,
        scenarios: c.scenarios.map(s => ({ ...s, name: "Other" })),
      }),
    ],
    ["the financing options", c => ({ ...c, mixes: {} })],
  ])("changes with %s", (_, change) => {
    const calculation = typed()

    expect(rentalFingerprint(change(calculation))).not.toBe(
      rentalFingerprint(calculation),
    )
  })
})

describe("the main scenario of a saved one", () => {
  it("is the one that was selected", () => {
    expect(mainOfSaved(savedOf(typed(), "USD"))).toEqual({
      currency: "USD",
      count: 3,
      inputs: HAGGLED,
    })
  })

  it("asks only for its figures of today, in its currency", () => {
    const request = savedRentalRequest(savedOf(typed(), "USD"))

    expect(request).toMatchObject({ currency: "USD", projection: null })
    expect(request).not.toHaveProperty("financings")
  })

  it("has nothing to ask for without a price", () => {
    expect(savedRentalRequest(savedOf(newRentalCalculation()))).toBeNull()
  })
})

describe("convertScenarioInputs", () => {
  const double = (amount: number) => amount * 2

  it("converts the amounts and leaves rates and years alone", () => {
    const converted = convertScenarioInputs(
      {
        ...FLAT,
        yearlyCosts: "1200,5",
        pledged: "1000",
        extraLoans: [
          {
            id: "family",
            amount: "5000",
            interestRate: "1",
            years: "10",
            pledged: null,
          },
        ],
      } as RentalScenarioInputs,
      double,
    )

    expect(converted).toMatchObject({
      price: "300000",
      rent: "1800",
      yearlyCosts: "2401",
      pledged: "2000",
      expenses: "10",
      financed: "70",
      interestRate: "3",
      loanYears: "25",
      renovation: "",
      extraLoans: [
        { amount: "10000", interestRate: "1", years: "10", pledged: null },
      ],
    })
  })

  it("converts the expenses and the loan when they are amounts", () => {
    expect(
      convertScenarioInputs(
        {
          ...FLAT,
          expenses: "9000",
          expensesUnit: "amount",
          financed: "100000",
          financedUnit: "amount",
        },
        double,
      ),
    ).toMatchObject({ expenses: "18000", financed: "200000" })
  })
})
