import { describe, expect, it } from "vitest"

import type { EntitiesPosition } from "@/types/position"
import {
  SECTORS,
  type ExposureHolding,
  type ExposureWeights,
} from "@/types/instrumentExposure"
import {
  distributeExposure,
  exposureColor,
  regionShareColor,
  exposureKey,
  exposureParts,
  heldInstrumentKeys,
  roundedWeights,
  sumWeights,
} from "@/utils/instrumentExposure"

const holding = (
  key: string,
  region: ExposureWeights | null,
): ExposureHolding => ({
  key,
  kind: "MUTUAL_FUND",
  name: key,
  value: 0,
  code: key,
  ticker: null,
  issuer: null,
  has_sheet: false,
  region: region && {
    dimension: "REGION",
    weights: region,
    source: "FINECT",
    updated_at: "2026-12-29T10:00:00Z",
    manual: false,
    ai: null,
  },
  sector: null,
})

const byKey = new Map(
  [
    holding("WORLD", { UNITED_STATES: 70, JAPAN: 25 }),
    holding("JAPAN", { JAPAN: 100 }),
    holding("NEW", null),
  ].map(held => [held.key, held]),
)

const positions = [
  { name: "World fund", isin: "world", value: 100 },
  { name: "World fund", isin: "WORLD", value: 100 },
  { name: "Japan fund", isin: "JAPAN", value: 50 },
  { name: "New fund", isin: "NEW", value: 300 },
  { name: "Sold", isin: "JAPAN", value: 0 },
]

describe("exposureKey", () => {
  it("is the ISIN, else the symbol, else the name", () => {
    expect(exposureKey({ name: "Apple", symbol: "aapl", isin: " us03 " })).toBe(
      "US03",
    )
    expect(exposureKey({ name: "Apple", symbol: "aapl", isin: "" })).toBe(
      "AAPL",
    )
    expect(exposureKey({ name: "Private etf" })).toBe("PRIVATE ETF")
  })
})

describe("heldInstrumentKeys", () => {
  it("has each stock and fund once, whoever keeps it", () => {
    const broker = (isin: string) => ({
      products: {
        STOCK_ETF: { entries: [{ isin, ticker: "X", name: "X" }] },
        FUND: { entries: [{ isin: "FUND", name: "Fund" }] },
        DEPOSIT: { entries: [{ name: "Deposit" }] },
      },
    })
    const held = {
      positions: { one: [broker("A")], two: [broker("A"), broker("B")] },
    } as unknown as EntitiesPosition

    expect(heldInstrumentKeys(held)).toEqual(["A", "FUND", "B"])
    expect(heldInstrumentKeys(null)).toEqual([])
  })
})

describe("distributeExposure", () => {
  it("adds up the holdings, with what is not known last", () => {
    const slices = distributeExposure(positions, byKey, "REGION")

    expect(slices.map(({ code, value }) => [code, value])).toEqual([
      ["UNITED_STATES", 140],
      ["JAPAN", 100],
      ["UNKNOWN", 310],
    ])
    expect(
      slices.reduce((sum, { percentage }) => sum + percentage, 0),
    ).toBeCloseTo(100)
  })

  it("does not know what has not been looked up yet", () => {
    expect(distributeExposure(positions, byKey, "SECTOR")).toEqual([
      { code: "UNKNOWN", value: 550, percentage: 100 },
    ])
  })

  it("is empty without holdings", () => {
    expect(distributeExposure([], byKey, "REGION")).toEqual([])
  })
})

describe("exposureParts", () => {
  it("lists what each holding puts in the slice, once", () => {
    expect(exposureParts("JAPAN", positions, byKey, "REGION")).toEqual([
      { key: "WORLD", name: "World fund", value: 50, percentage: 25 },
      { key: "JAPAN", name: "Japan fund", value: 50, percentage: 100 },
    ])
    expect(
      exposureParts("UNKNOWN", positions, byKey, "REGION").map(p => p.name),
    ).toEqual(["New fund", "World fund"])
  })
})

describe("roundedWeights", () => {
  it("rounds to two decimals without changing the total", () => {
    const rows = roundedWeights({
      JAPAN: 33.3333,
      UNITED_STATES: 33.3334,
      EUROZONE: 33.3333,
    })

    expect(rows[0]).toEqual(["UNITED_STATES", 33.34])
    expect(sumWeights(Object.fromEntries(rows))).toBeCloseTo(100, 10)
  })

  it("leaves out what rounds to nothing", () => {
    expect(roundedWeights({ JAPAN: 99.998, AFRICA: 0.002 })).toEqual([
      ["JAPAN", 100],
    ])
  })
})

describe("exposureColor", () => {
  it("tells the sectors apart", () => {
    expect(new Set(SECTORS.map(exposureColor)).size).toBe(SECTORS.length)
  })
})

describe("regionShareColor", () => {
  it.each([
    [0.2, 4.99],
    [5, 9.99],
    [10, 19.99],
    [20, 49.99],
    [50, 100],
  ])("is the same from %s to %s %%", (from, to) => {
    expect(regionShareColor(from)).toBe(regionShareColor(to))
  })
})
