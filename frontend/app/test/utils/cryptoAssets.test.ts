import { describe, expect, it } from "vitest"
import { cryptoAssetIdentity, cryptoUnitPrice } from "@/utils/cryptoAssets"

describe("cryptoUnitPrice", () => {
  it("takes the preferred currency however it is written", () => {
    expect(cryptoUnitPrice({ EUR: 90, USD: 100 }, "usd")).toEqual({
      price: 100,
      currency: "USD",
    })
    expect(cryptoUnitPrice({ eur: 90, usd: 100 }, "EUR")).toEqual({
      price: 90,
      currency: "EUR",
    })
  })

  it("never labels a price with a currency it is not in", () => {
    expect(cryptoUnitPrice({ USD: 100 }, "EUR")).toEqual({
      price: 100,
      currency: "USD",
    })
    expect(cryptoUnitPrice({ CHF: 95 }, "EUR")).toEqual({
      price: 95,
      currency: "CHF",
    })
  })

  it("knows when there is none", () => {
    expect(cryptoUnitPrice({}, "EUR")).toBeNull()
    expect(cryptoUnitPrice(null, "EUR")).toBeNull()
  })
})

describe("cryptoAssetIdentity", () => {
  const asset = { id: "uuid", name: "Bitcoin", symbol: "BTC" }

  it("is the provider and the id it gives the coin", () => {
    expect(
      cryptoAssetIdentity({ ...asset, external_ids: { COINMARKETCAP: "1" } }),
    ).toEqual({ provider: "COINMARKETCAP", providerId: "1" })
  })

  it("is never the app's own id", () => {
    expect(cryptoAssetIdentity({ ...asset, external_ids: {} })).toBeNull()
    expect(cryptoAssetIdentity(null)).toBeNull()
  })
})
