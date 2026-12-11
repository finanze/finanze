import { describe, expect, it } from "vitest"

import {
  findManualHolding,
  holdingAssetKey,
  invalidTradeMessage,
  invalidTradeOf,
  unitWords,
  withUnits,
} from "@/components/manual/holdings/holdingUtils"
import es from "@/i18n/locales/es.json"
import { DataSource } from "@/types"
import { ProductType, type EntitiesPosition } from "@/types/position"

const positions = (
  entries: Record<string, unknown>[],
  source = DataSource.MANUAL,
) =>
  ({
    positions: {
      "entity-1": [
        {
          id: "gp",
          source,
          products: { [ProductType.STOCK_ETF]: { entries } },
        },
      ],
    },
  }) as unknown as EntitiesPosition

describe("holdingAssetKey", () => {
  it("follows the backend: ISIN, then ticker for stocks, then name", () => {
    expect(holdingAssetKey(ProductType.STOCK_ETF, "IE00X", "X", "N")).toBe(
      "IE00X",
    )
    expect(holdingAssetKey(ProductType.STOCK_ETF, " ", "MSFT", "N")).toBe(
      "MSFT",
    )
    expect(holdingAssetKey(ProductType.FUND, "", "T", "Fund")).toBe("Fund")
  })
})

describe("findManualHolding", () => {
  it("finds the one hand-kept holding of the asset", () => {
    const data = positions([
      { id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 },
      { id: "b", name: "Other", isin: "IE00OTHER001", shares: 5 },
    ])

    expect(
      findManualHolding(
        data,
        "entity-1",
        ProductType.STOCK_ETF,
        "IE00WORLD001",
        null,
        "anything",
      ),
    ).toEqual({ entryId: "a", name: "World ETF", shares: 10 })
  })

  it("stays out of the way when it is not clear which holding it is", () => {
    const twice = positions([
      { id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 },
      { id: "b", name: "World ETF", isin: "IE00WORLD001", shares: 5 },
    ])
    expect(
      findManualHolding(
        twice,
        "entity-1",
        ProductType.STOCK_ETF,
        "IE00WORLD001",
      ),
    ).toBeNull()
    const reported = positions(
      [{ id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 }],
      DataSource.REAL,
    )
    expect(
      findManualHolding(
        reported,
        "entity-1",
        ProductType.STOCK_ETF,
        "IE00WORLD001",
      ),
    ).toBeNull()
    expect(
      findManualHolding(twice, "entity-1", ProductType.DEPOSIT, "IE00WORLD001"),
    ).toBeNull()
  })
})

describe("refused trades", () => {
  it("are told apart from other failures", () => {
    expect(
      invalidTradeOf({
        data: {
          code: "INVALID_TRADE",
          reason: "MORE_THAN_HELD",
          date: null,
          limit: "120",
        },
      }),
    ).toEqual({ reason: "MORE_THAN_HELD", date: null, limit: "120" })
    expect(invalidTradeOf(new Error("boom"))).toBeNull()
    expect(invalidTradeOf({ data: { code: "NOT_FOUND" } })).toBeNull()
  })

  it("read with their date and limit", () => {
    expect(
      invalidTradeMessage(
        { reason: "EXCEEDS_HISTORY", date: "2025-03-01", limit: "100" },
        {
          EXCEEDS_HISTORY:
            "Purchases up to {date} can explain at most {limit} shares.",
        },
        "en-US",
        value => value.toLocaleString("en-US"),
      ),
    ).toBe("Purchases up to Mar 1, 2025 can explain at most 100 shares.")
  })
})

describe("unit words", () => {
  const holdings = es.management.manualPositions.holdings

  it("call stock units títulos and fund units participaciones in Spanish", () => {
    const stock = unitWords(holdings.units, ProductType.STOCK_ETF)
    const fund = unitWords(holdings.units, ProductType.FUND)

    expect(withUnits(holdings.shareChange.increase, stock)).toBe(
      "+{shares} títulos: compra",
    )
    expect(withUnits(holdings.trade.price, fund)).toBe(
      "Precio por participación",
    )
    expect(
      invalidTradeMessage(
        { reason: "MORE_THAN_HELD", date: null, limit: "5" },
        holdings.errors,
        "es-ES",
        value => String(value),
        fund,
      ),
    ).toBe("Solo tienes 5 participaciones.")
  })
})
