import { describe, expect, it } from "vitest"

import {
  type HoldingIdentity,
  findManualHolding,
  formatUnitPrice,
  holdingAssetKey,
  invalidTradeMessage,
  invalidTradeOf,
  priceInput,
  quantityInput,
  roundPrice,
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
    expect(
      holdingAssetKey(ProductType.STOCK_ETF, {
        isin: "IE00X",
        ticker: "X",
        name: "N",
      }),
    ).toBe("IE00X")
    expect(
      holdingAssetKey(ProductType.STOCK_ETF, {
        isin: " ",
        ticker: "MSFT",
        name: "N",
      }),
    ).toBe("MSFT")
    expect(
      holdingAssetKey(ProductType.FUND, {
        isin: "",
        ticker: "T",
        name: "Fund",
      }),
    ).toBe("Fund")
  })
})

describe("coins", () => {
  const wallet = (assets: object[], source = DataSource.MANUAL) =>
    ({
      positions: {
        "entity-1": [
          {
            source,
            products: { [ProductType.CRYPTO]: { entries: [{ assets }] } },
          },
        ],
      },
    }) as unknown as EntitiesPosition

  it("are followed by contract, then symbol, then name, as the backend does", () => {
    const key = (asset: HoldingIdentity) =>
      holdingAssetKey(ProductType.CRYPTO, asset)

    expect(key({ contractAddress: "0xABc1", symbol: "USDC" })).toBe("0xabc1")
    expect(key({ contractAddress: "EPjFWdd5", symbol: "USDC" })).toBe(
      "EPjFWdd5",
    )
    expect(key({ contractAddress: " ", symbol: "btc", name: "Bitcoin" })).toBe(
      "BTC",
    )
    expect(key({ symbol: "ñandú", name: "x" })).toBe("ñANDú")
    expect(key({ symbol: "", name: "Thing" })).toBe("Thing")
  })

  it("are found inside the wallet they are kept in", () => {
    const data = wallet([
      { id: "a", name: "Bitcoin", symbol: "BTC", amount: 0.5 },
      { id: "b", name: "Solana", symbol: "SOL", amount: 12 },
    ])

    expect(
      findManualHolding(data, "entity-1", ProductType.CRYPTO, {
        symbol: "btc",
        name: "anything",
      }),
    ).toEqual({ entryId: "a", name: "Bitcoin", shares: 0.5 })
    expect(
      findManualHolding(data, "entity-1", ProductType.CRYPTO, {
        symbol: "BTC",
        contractAddress: "0x1",
      }),
    ).toBeNull()
  })

  it("are counted by their symbol", () => {
    const words = unitWords(
      es.management.manualPositions.holdings.units,
      ProductType.CRYPTO,
      "btc",
    )

    expect(withUnits("Precio por {unit}", words)).toBe("Precio por BTC")
    expect(words.label).toBe("Cantidad")
    // a symbol is taken as it is, whatever it has in it
    expect(
      withUnits(
        "{shares} {units}",
        unitWords(
          es.management.manualPositions.holdings.units,
          ProductType.CRYPTO,
          "$$$&",
        ),
      ),
    ).toBe("{shares} $$$&")
  })

  it("keep the digits of prices far below a cent", () => {
    expect(roundPrice(0.0000078123456789)).toBe(0.0000078123457)
    expect(roundPrice(41234.56789)).toBe(41234.5679)
    expect(roundPrice(0)).toBe(0)
    expect(priceInput(0.0000078123456789)).toBe("0.0000078123457")
    expect(priceInput(null)).toBe("")
    expect(formatUnitPrice(0.0000078123, "en-US", "EUR")).toBe("€0.000007812")
    expect(formatUnitPrice(41234.5, "en-US", "EUR")).toBe("€41,234.50")
    expect(quantityInput(0.123456789, ProductType.CRYPTO)).toBe("0.12345679")
    expect(quantityInput(0.123456789, ProductType.FUND)).toBe("0.123457")
  })
})

describe("findManualHolding", () => {
  it("finds the one hand-kept holding of the asset", () => {
    const data = positions([
      { id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 },
      { id: "b", name: "Other", isin: "IE00OTHER001", shares: 5 },
    ])

    expect(
      findManualHolding(data, "entity-1", ProductType.STOCK_ETF, {
        isin: "IE00WORLD001",
        name: "anything",
      }),
    ).toEqual({ entryId: "a", name: "World ETF", shares: 10 })
  })

  it("stays out of the way when it is not clear which holding it is", () => {
    const twice = positions([
      { id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 },
      { id: "b", name: "World ETF", isin: "IE00WORLD001", shares: 5 },
    ])
    expect(
      findManualHolding(twice, "entity-1", ProductType.STOCK_ETF, {
        isin: "IE00WORLD001",
      }),
    ).toBeNull()
    const reported = positions(
      [{ id: "a", name: "World ETF", isin: "IE00WORLD001", shares: 10 }],
      DataSource.REAL,
    )
    expect(
      findManualHolding(reported, "entity-1", ProductType.STOCK_ETF, {
        isin: "IE00WORLD001",
      }),
    ).toBeNull()
    expect(
      findManualHolding(twice, "entity-1", ProductType.DEPOSIT, {
        isin: "IE00WORLD001",
      }),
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
