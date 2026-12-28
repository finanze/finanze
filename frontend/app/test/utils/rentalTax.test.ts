import { describe, expect, it } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  applyCountry,
  applyRegime,
  customTax,
  defaultTaxSettings,
  findRegime,
  isBuildingAmortized,
  regimesOf,
  settleTax,
  usualLosses,
} from "@/utils/rentalTax"

const COUNTRIES = ["ES", "PT", "IT", "FR", "DE", "AT", "LU", "IE"]
const ON_ITS_OWN = { hasBuildingAmortized: false }
const regime = (country: string, id: string) =>
  regimesOf(country).find(option => option.id === id)!

describe("the regimes of each country", () => {
  it.each(COUNTRIES)("%s has them, all with a name", country => {
    const regimes = regimesOf(country)
    expect(regimes.length).toBeGreaterThan(0)
    for (const { id } of regimes)
      expect(en.realEstate.taxes.regimes[id]).toBeTruthy()
  })

  it("has none for a country whose rules are not known", () => {
    expect(regimesOf("BE")).toEqual([])
    expect(regimesOf(null)).toEqual([])
    expect(defaultTaxSettings("BE", 0.4)).toEqual({
      tax: customTax("BE"),
      rate: 0.4,
    })
  })

  it("knows what each country does with the losses", () => {
    expect(usualLosses("ES")).toBe("COMPENSATED_EXCEPT_INTERESTS")
    expect(usualLosses("DE")).toBe("COMPENSATED")
    expect(usualLosses("BE")).toBe("COMPENSATED")
  })
})

describe("changing the regime or the country", () => {
  const spain = defaultTaxSettings("ES", 0.37)

  it("keeps the rate of the user while it is the marginal one", () => {
    const seasonal = applyRegime(
      spain,
      "ES",
      regime("ES", "noReduction"),
      ON_ITS_OWN,
    )
    expect(seasonal).toMatchObject({ rate: 0.37, tax: { reduction_rate: 0 } })
    expect(applyCountry(spain, "FR", ON_ITS_OWN).rate).toBe(0.37)
  })

  it("does not take a fixed rate for the marginal one", () => {
    const italy = applyCountry(spain, "IT", ON_ITS_OWN)
    expect(italy).toMatchObject({ rate: 0.21, tax: { regime: "flatRate" } })
    expect(applyCountry(italy, "ES", ON_ITS_OWN).rate).toBeNull()
    expect(applyCountry(italy, "BE", ON_ITS_OWN)).toEqual({
      tax: customTax("BE"),
      rate: null,
    })
  })

  it("does not amortize the building twice", () => {
    const { tax } = applyCountry(spain, "DE", { hasBuildingAmortized: true })
    expect(tax).toMatchObject({
      deduct_amortizations: true,
      building_amortization_rate: null,
    })
    expect(findRegime(tax)?.id).toBe("general")
  })
})

describe("isBuildingAmortized", () => {
  const amortizations = [{ amount: 2700 }]
  const { tax } = defaultTaxSettings("ES", null)

  it("takes the building as part of what was typed without the taxes", () => {
    expect(isBuildingAmortized({ amortizations })).toBe(true)
    expect(isBuildingAmortized({ amortizations, tax: customTax("ES") })).toBe(
      true,
    )
  })

  it("leaves it out when the taxes already have it, or there is nothing", () => {
    expect(isBuildingAmortized({ amortizations, tax })).toBe(false)
    expect(isBuildingAmortized({ amortizations: [] })).toBe(false)
    expect(isBuildingAmortized(null)).toBe(false)
  })
})

describe("settleTax", () => {
  const amortizations = [{ amount: 2700 }]
  const NEW = { isSaved: false, hasBuildingAmortized: false }
  const SAVED = { isSaved: true, hasBuildingAmortized: true }

  it("gives a new property the usual taxes of the country", () => {
    const { tax, rate } = settleTax({ amortizations: [] }, "ES", NEW)
    expect(tax).toMatchObject({
      country: "ES",
      regime: "home",
      building_amortization_rate: 0.03,
      deduct_while_vacant: false,
    })
    expect(rate).toBeNull()
  })

  it("keeps amortizing the building when furniture is added", () => {
    const { tax } = settleTax({ amortizations }, "ES", NEW)
    expect(tax.building_amortization_rate).toBe(0.03)
  })

  it("keeps the figures of one saved with only a rate", () => {
    expect(
      settleTax({ marginal_tax_rate: 0.3, amortizations }, "ES", SAVED),
    ).toEqual({ tax: customTax("ES"), rate: 0.3 })
    expect(customTax("ES").deduct_while_vacant).toBe(true)
  })

  it("starts a saved one without a rate like the others", () => {
    const { tax } = settleTax({ amortizations }, "ES", SAVED)
    expect(tax).toMatchObject({
      regime: "home",
      building_amortization_rate: null,
    })
  })

  it("never changes what was chosen", () => {
    const tax = customTax("PT")
    expect(
      settleTax({ tax, marginal_tax_rate: 0.1, amortizations }, "ES", SAVED),
    ).toEqual({ tax, rate: 0.1 })
  })
})
