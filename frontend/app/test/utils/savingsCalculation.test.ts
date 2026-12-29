import { describe, expect, it } from "vitest"

import { SavingsPeriodicity } from "@/types"
import {
  buildSavingsRequest,
  newSavingsCalculation,
  newSavingsScenario,
  restoreSavingsCalculation,
  savingsFingerprint,
  type SavingsCalculation,
} from "@/utils/savingsCalculation"

const typed = (
  changes: Partial<SavingsCalculation> = {},
): SavingsCalculation => ({
  ...newSavingsCalculation(),
  baseAmount: "10000",
  years: "10",
  ...changes,
})

describe("buildSavingsRequest", () => {
  it("asks for the growth of a fixed contribution", () => {
    expect(buildSavingsRequest(typed())).toEqual({
      request: {
        base_amount: 10000,
        years: 10,
        periodicity: SavingsPeriodicity.MONTHLY,
        scenarios: [
          {
            id: "1",
            annual_market_performance: 0.07,
            periodic_contribution: 500,
            target_amount: null,
          },
        ],
        retirement: null,
      },
      errors: {},
    })
  })

  it("starts from nothing when there is no initial amount", () => {
    expect(
      buildSavingsRequest(typed({ baseAmount: "" })).request?.base_amount,
    ).toBe(0)
  })

  it.each(["", "0"])("needs the years, and %j is not enough", years => {
    expect(buildSavingsRequest(typed({ years }))).toEqual({
      request: null,
      errors: { years: true },
    })
  })

  it("asks for the years when they are what has to be found", () => {
    const scenarios = [
      { ...newSavingsScenario("1", "4,5"), targetAmount: "50000" },
    ]

    const { request, errors } = buildSavingsRequest(
      typed({ mode: "years", years: "", scenarios }),
    )

    expect(errors).toEqual({})
    expect(request?.years).toBeNull()
    expect(request?.scenarios[0]).toMatchObject({
      annual_market_performance: 0.045,
      periodic_contribution: 500,
      target_amount: 50000,
    })
  })

  it("points at the empty fields of each scenario", () => {
    const scenarios = [
      { ...newSavingsScenario("1", "7"), targetAmount: "50000" },
      newSavingsScenario("2", ""),
    ]

    expect(buildSavingsRequest(typed({ mode: "target", scenarios }))).toEqual({
      request: null,
      errors: {
        scenarios: { "2": { annualReturn: true, targetAmount: true } },
      },
    })
  })

  it("needs how much or how long to withdraw in the retirement", () => {
    const calculation = typed({ enableRetirement: true })

    expect(buildSavingsRequest(calculation)).toEqual({
      request: null,
      errors: { retirement: { withdrawalAmount: true, withdrawalYears: true } },
    })
    expect(
      buildSavingsRequest({ ...calculation, withdrawalYears: "20" }).request
        ?.retirement,
    ).toEqual({ withdrawal_amount: null, withdrawal_years: 20 })
  })

  it("has nothing to ask for without scenarios", () => {
    expect(buildSavingsRequest(typed({ scenarios: [] })).request).toBeNull()
  })
})

describe("restoreSavingsCalculation", () => {
  it("brings back what was typed", () => {
    const saved = typed({ enableRetirement: true, withdrawalYears: "20" })

    const restored = restoreSavingsCalculation(
      JSON.parse(JSON.stringify(saved)),
    )

    expect(restored).toEqual(saved)
    expect(savingsFingerprint(restored)).toBe(savingsFingerprint(saved))
  })

  it("does not depend on the order in which the fields come back", () => {
    const saved = typed()
    const shuffled = Object.fromEntries(
      Object.entries(saved).reverse(),
    ) as unknown as SavingsCalculation

    expect(savingsFingerprint(restoreSavingsCalculation(shuffled))).toBe(
      savingsFingerprint(saved),
    )
  })

  it("fills in the fields that did not exist when it was saved", () => {
    const older: Partial<SavingsCalculation> = typed()
    delete older.withdrawalYears

    expect(restoreSavingsCalculation(older as SavingsCalculation)).toEqual(
      typed(),
    )
  })
})
