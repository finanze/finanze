import { describe, expect, it, vi } from "vitest"

vi.mock("@/services/api", () => ({}))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => ({}) }))

import { manualPositionConfigs } from "@/components/manual/manualPositionConfigs"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import { CryptoCurrencyType } from "@/types/position"
import type { CryptoCurrencyPosition } from "@/types/position"

const config = manualPositionConfigs.crypto

const saved = (
  overrides: Partial<CryptoCurrencyPosition> = {},
): ManualPositionDraft<CryptoCurrencyPosition> =>
  ({
    id: "entry-1",
    localId: "entry-1",
    originalId: "entry-1",
    entityId: "entity-1",
    entityName: "Ledger",
    name: "Bitcoin",
    symbol: "BTC",
    amount: 2,
    type: CryptoCurrencyType.NATIVE,
    market_value: 100000,
    currency: "EUR",
    initial_investment: 60000,
    average_buy_price: 30000,
    investment_currency: "EUR",
    crypto_asset: {
      id: "0b1c5a52-0000-4000-8000-000000000001",
      name: "Bitcoin",
      symbol: "BTC",
      icon_urls: ["a.png", "b.png"],
      external_ids: { COINGECKO: "bitcoin" },
    },
    ...overrides,
  }) as ManualPositionDraft<CryptoCurrencyPosition>

const edited = (
  draft: ManualPositionDraft<CryptoCurrencyPosition>,
  changes: Record<string, unknown> = {},
  defaultCurrency = "EUR",
) =>
  config.buildEntryFromForm(
    { ...config.draftToForm(draft), ...changes },
    { previous: draft, defaultCurrency },
  ) as CryptoCurrencyPosition

const compared = (entry: CryptoCurrencyPosition) =>
  JSON.stringify(config.normalizeDraftForCompare({ ...saved(), ...entry }))

describe("editing a coin", () => {
  it("keeps which coin it is", () => {
    const draft = saved()

    expect(edited(draft, { amount: "3" }).crypto_asset).toEqual(
      draft.crypto_asset,
    )
  })

  it("keeps a coin recorded without an external id", () => {
    const draft = saved()
    draft.crypto_asset = { ...draft.crypto_asset!, external_ids: {} }

    expect(edited(draft).crypto_asset).toEqual(draft.crypto_asset)
  })

  it("sees that only its cost changed", () => {
    const untouched = compared(edited(saved()))

    expect(untouched).toBe(compared(saved()))
    for (const changes of [
      { initial_investment: "70000" },
      { average_buy_price: "35000" },
      { investment_currency: "USD" },
      { initial_investment: "", average_buy_price: "" },
    ]) {
      expect(compared(edited(saved(), changes))).not.toBe(untouched)
    }
  })

  it("keeps the currency its price is in", () => {
    const entry = edited(saved({ currency: "USD" }), { amount: "4" }, "EUR")

    expect(entry.market_value).toBe(200000)
    expect(entry.currency).toBe("USD")
  })

  it("leaves the value to the last known price when it has none", () => {
    const entry = edited(saved({ market_value: null }), { amount: "4" })

    expect(entry.market_value).toBeNull()
    expect(entry.currency).toBe("EUR")
  })
})

describe("adding a coin", () => {
  it("sends the provider along with its id", () => {
    const entry = config.buildEntryFromForm(
      {
        ...config.createEmptyForm({ defaultCurrency: "USD" }),
        entity_id: "entity-1",
        name: "Pepe",
        symbol: "PEPE",
        amount: "10",
        _asset_details: {
          name: "Pepe",
          symbol: "pepe",
          provider: "COINMARKETCAP",
          provider_id: "24478",
          platforms: [],
          price: { EUR: 2, USD: 3 },
          type: CryptoCurrencyType.NATIVE,
        },
      },
      { defaultCurrency: "USD" },
    ) as CryptoCurrencyPosition

    expect(entry.crypto_asset?.external_ids).toEqual({ COINMARKETCAP: "24478" })
    expect(entry.market_value).toBe(30)
    expect(entry.currency).toBe("USD")
  })
})
