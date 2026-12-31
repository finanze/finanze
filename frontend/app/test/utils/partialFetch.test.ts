import { describe, expect, it } from "vitest"

import de from "@/i18n/locales/de.json"
import en from "@/i18n/locales/en.json"
import es from "@/i18n/locales/es.json"
import fr from "@/i18n/locales/fr.json"
import it_ from "@/i18n/locales/it.json"
import pt from "@/i18n/locales/pt.json"
import type { FetchResponse } from "@/types"
import { ProductType } from "@/types/position"
import {
  formatPartialFetchMessage,
  hasMissingData,
  missesOnlyProducts,
} from "@/utils/partialFetch"

const products: FetchResponse["details"] = {
  completedFeatures: ["POSITION"],
  failedProducts: [ProductType.ALTERNATIVE, ProductType.REAL_ESTATE_CF],
}
const features: FetchResponse["details"] = {
  completedFeatures: ["POSITION"],
  failedFeatures: ["TRANSACTIONS"],
}

describe("formatPartialFetchMessage", () => {
  it("names the products that could not be read", () => {
    expect(
      formatPartialFetchMessage(es as unknown as typeof en, "SEGO", products),
    ).toBe(
      "No se han podido obtener todos los datos de estos productos de SEGO: Alternativos, Cf. Inmobiliario. Se ha conservado lo que ya tenías.",
    )
  })

  it("tells the features and the products together", () => {
    const message = formatPartialFetchMessage(en, "SEGO", {
      ...features,
      ...products,
    })

    expect(message).toBe(
      "Some features could not be loaded for SEGO: Transactions. Some data of these SEGO products could not be loaded: Alternatives, Real Estate Cf. What you already had has been kept.",
    )
  })

  it("adds that the access was blocked", () => {
    const message = formatPartialFetchMessage(en, "SEGO", {
      ...features,
      blocked: true,
    })

    expect(message).toContain("Transactions")
    expect(message).toContain(en.errors.BLOCKED.replace("{entity}", "SEGO"))
  })

  it("has something to say when nothing is named", () => {
    expect(formatPartialFetchMessage(en, "SEGO", undefined)).toBe(
      en.errors.PARTIALLY_COMPLETED.replace("{entity}", "SEGO"),
    )
  })

  it.each([en, es, de, fr, it_, pt])("leaves no placeholder", t => {
    const message = formatPartialFetchMessage(t as typeof en, "SEGO", {
      ...features,
      ...products,
      blocked: true,
    })

    expect(message).toContain(t.enums.productType.ALTERNATIVE)
    expect(message).not.toMatch(/[{}]/)
  })
})

describe("what is missing", () => {
  it.each([
    [undefined, false, false],
    [{ failedFeatures: [], failedProducts: [] }, false, false],
    [features, true, false],
    [products, true, true],
    [{ ...features, ...products }, true, false],
    [{ ...products, blocked: true }, true, false],
  ])("%j", (details, missing, onlyProducts) => {
    expect(hasMissingData(details)).toBe(missing)
    expect(missesOnlyProducts(details)).toBe(onlyProducts)
  })
})
