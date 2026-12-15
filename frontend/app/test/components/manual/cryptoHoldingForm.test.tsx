import { useState, type ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  averageInput,
  cryptoCost,
  plainNumber,
} from "@/components/manual/cryptoHoldingForm"
import { localDay } from "@/components/manual/depositDates"
import { clearSuggestedPrices } from "@/components/manual/holdings/priceSuggestion"
import {
  manualPositionConfigs,
  type CryptoFormState,
} from "@/components/manual/manualPositionConfigs"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import { CryptoCurrencyType } from "@/types/position"
import type { CryptoCurrencyPosition } from "@/types/position"

const api = vi.hoisted(() => ({
  tradeManualPosition: vi.fn(),
  getInstrumentPrice: vi.fn(),
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => ({}) }))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))
vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    id,
    value,
    onChange,
  }: {
    id: string
    value: string
    onChange: (value: string) => void
  }) => (
    <input
      id={id}
      data-testid={id}
      value={value}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))

const config = manualPositionConfigs.crypto
const holdings = en.management.manualPositions.holdings

const translate = (path: string) =>
  path
    .split(".")
    .reduce<any>((node, key) => node?.[key], en) as unknown as string

const details = (price: Record<string, number> = { eur: 50000 }) => ({
  name: "Bitcoin",
  symbol: "btc",
  provider: "COINGECKO",
  provider_id: "bitcoin",
  platforms: [],
  price,
  type: CryptoCurrencyType.NATIVE,
})

const newForm = (overrides: Partial<CryptoFormState> = {}): CryptoFormState =>
  ({
    ...config.createEmptyForm({ defaultCurrency: "EUR" } as any),
    entity_id: "entity-1",
    name: "Bitcoin",
    symbol: "BTC",
    _asset_details: details(),
    _selected_asset: details(),
    ...overrides,
  }) as CryptoFormState

const saved = (overrides: Partial<CryptoCurrencyPosition> = {}) =>
  ({
    id: "coin-1",
    localId: "coin-1",
    originalId: "coin-1",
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
      id: "x",
      name: "Bitcoin",
      symbol: "BTC",
      icon_urls: null,
      external_ids: { COINGECKO: "bitcoin" },
    },
    ...overrides,
  }) as ManualPositionDraft<CryptoCurrencyPosition>

const renderForm = (initial: CryptoFormState, mode: "create" | "edit") => {
  let latest = initial
  function Harness() {
    const [form, setForm] = useState(initial)
    latest = form
    return config.renderFormFields({
      form,
      updateField: (field: string, value: string) =>
        setForm(previous => ({ ...previous, [field]: value })),
      errors: {},
      clearError: () => {},
      t: translate,
      entityOptions: [],
      currencyOptions: ["EUR", "USD"],
      defaultCurrency: "EUR",
      locale: "en-US",
      mode,
      canEditEntity: true,
      exchangeRates: { EUR: { USD: 1.25 }, USD: { EUR: 0.8 } },
    } as any) as any
  }
  render(<Harness />)
  return {
    form: () => latest,
    entry: (previous?: ManualPositionDraft<CryptoCurrencyPosition>) =>
      config.buildEntryFromForm(latest, {
        previous,
        defaultCurrency: "EUR",
      }) as any,
    errors: () =>
      config.validateForm(latest, { t: translate, currencyOptions: [] }) as any,
  }
}

const type = (element: HTMLElement, value: string) => {
  fireEvent.focus(element)
  fireEvent.change(element, { target: { value } })
  fireEvent.blur(element)
}
const field = (id: string) => document.getElementById(id) as HTMLInputElement

beforeEach(() => {
  clearSuggestedPrices()
  api.getInstrumentPrice.mockResolvedValue(null)
})
afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe("the cost of a coin", () => {
  const cost = (
    amount: string,
    initial: string,
    average: string,
    last: string,
  ) =>
    cryptoCost({
      amount,
      initial_investment: initial,
      average_buy_price: average,
      _last_investment_field: last,
    })

  it("follows what was typed last and the amount", () => {
    expect(cost("0.5", "", "30000", "average").initial).toBe("15000")
    // an amount of money, without the digits the product leaves
    expect(cost("0.12345678", "", "65740.3101", "average").initial).toBe(
      "8116.087",
    )
    expect(cost("1000", "", "0.0000078", "average").initial).toBe("0.0078")
    expect(cost("0.5", "15000", "1", "initial").average).toBe("30000")
    expect(cost("3", "0.3", "", "initial").average).toBe("0.1")
    expect(cost("", "15000", "", "initial").average).toBe("")
    // as saved, until something is typed
    expect(cost("0.5", "1", "1", "")).toEqual({ initial: "1", average: "1" })
  })

  it("is never written with an exponent", () => {
    expect(cost("100000000", "780", "", "initial").average).toBe("0.0000078")
    expect(averageInput(65110.94827927876)).toBe("65110.94828")
    expect(averageInput(0.00000780123456789)).toBe("0.000007801234568")
    expect(plainNumber(1e-8)).toBe("0.00000001")
    expect(plainNumber(1234567890.1234567)).toBe("1234567890.1234567")
  })
})

describe("adding a coin", () => {
  it("records nothing without a date", () => {
    const { entry } = renderForm(newForm(), "create")

    type(field("amount"), "0.5")
    type(field("average_buy_price"), "30000")

    expect(entry().initial_investment).toBe(15000)
    expect(entry()._tx_options).toBeUndefined()
    expect(config.toPayloadEntry(entry())).not.toHaveProperty("tx_options")
  })

  it("takes the close of the day and records the purchase", async () => {
    api.getInstrumentPrice.mockResolvedValue({
      date: "2024-03-10",
      quote_date: "2024-03-10",
      price: 63000.5,
      currency: "EUR",
      quote_price: 69000,
      quote_currency: "USD",
      source: "defillama",
      approximate: false,
    })
    const { entry, form } = renderForm(newForm(), "create")

    type(field("amount"), "0.5")
    fireEvent.change(screen.getByTestId("holding-purchase-date"), {
      target: { value: "2024-03-10" },
    })

    await waitFor(() => expect(form().average_buy_price).toBe("63000.5"))
    expect(api.getInstrumentPrice).toHaveBeenCalledWith({
      product_type: "CRYPTO",
      date: "2024-03-10",
      currency: "EUR",
      provider: "COINGECKO",
      provider_id: "bitcoin",
    })
    expect(field("initial_investment")).toHaveValue("31500.25")
    expect(config.toPayloadEntry(entry())).toMatchObject({
      initial_investment: 31500.25,
      average_buy_price: 63000.5,
      tx_options: {
        purchases: [{ date: "2024-03-10", shares: 0.5, price: 63000.5 }],
      },
    })
  })

  it("says a price that is not the close of the day is approximate", async () => {
    api.getInstrumentPrice.mockResolvedValue({
      date: "2017-12-17",
      quote_date: "2017-12-17",
      price: 16000,
      currency: "EUR",
      quote_price: 19000,
      quote_currency: "USD",
      source: "defillama:approximate",
      approximate: true,
    })
    renderForm(newForm({ _purchase_date: "2017-12-17" }), "create")

    expect(await screen.findByText(/Approximate price on/)).toBeInTheDocument()
  })

  it("says nothing is recorded when there is no price", async () => {
    const { entry } = renderForm(newForm(), "create")

    type(field("amount"), "0.5")
    fireEvent.change(screen.getByTestId("holding-purchase-date"), {
      target: { value: "2012-03-10" },
    })

    await waitFor(() =>
      expect(screen.getByTestId("holding-purchase-hint")).toHaveTextContent(
        holdings.purchases.noPriceHint,
      ),
    )
    expect(entry()._tx_options).toBeUndefined()
    expect(entry().initial_investment).toBeNull()
  })

  it("keeps the amount paid as it was typed", () => {
    const { entry } = renderForm(newForm(), "create")

    type(field("initial_investment"), "1000")
    type(field("amount"), "0.03")
    fireEvent.click(screen.getByTestId("holding-purchase-today"))

    const { purchases } = entry()._tx_options
    expect(purchases).toHaveLength(1)
    expect(purchases[0]).toMatchObject({
      date: localDay(),
      shares: 0.03,
      amount: 1000,
    })
    expect(entry().initial_investment).toBe(1000)
  })

  it("records coins received without paying as costing nothing", async () => {
    const { entry, errors } = renderForm(newForm({ amount: "12" }), "create")

    fireEvent.click(screen.getByTestId("holding-received"))
    fireEvent.change(screen.getByTestId("holding-purchase-lot-0-date"), {
      target: { value: "2012-03-10" },
    })

    expect(screen.queryByTestId("holding-purchase-lot-0-amount")).toBeNull()
    await waitFor(() => expect(entry().initial_investment).toBe(0))
    expect(errors()).toEqual({})
    expect(entry()).toMatchObject({
      amount: 12,
      average_buy_price: 0,
      investment_currency: "EUR",
      _tx_options: {
        purchases: [
          { date: "2012-03-10", shares: 12, price: 0, received: true },
        ],
      },
    })
  })

  it("adds up purchases and what was received", async () => {
    const { entry, form } = renderForm(
      newForm({
        _purchase_lots: JSON.stringify([
          {
            key: "a",
            date: "2024-01-10",
            shares: "1",
            price: "100",
            fees: "2",
          },
          {
            key: "b",
            date: "2024-02-10",
            shares: "0.00000001",
            price: "120",
            fees: "",
            received: true,
          },
        ]),
      }),
      "create",
    )

    await waitFor(() => expect(form().amount).toBe("1.00000001"))
    expect(entry().initial_investment).toBe(102)
    expect(entry()._tx_options.purchases[1]).toEqual({
      date: "2024-02-10",
      shares: 0.00000001,
      price: 120,
      received: true,
    })
    expect(field("amount")).toHaveAttribute("readonly")
  })

  it("sends the currency of the purchases even when the total is unknown", () => {
    const { entry } = renderForm(
      newForm({
        amount: "5",
        investment_currency: "USD",
        _lots_drive_totals: "0",
        _purchase_lots: JSON.stringify([
          { key: "a", date: "2024-01-10", shares: "1", price: "100", fees: "" },
        ]),
      }),
      "create",
    )

    expect(entry()).toMatchObject({
      initial_investment: null,
      investment_currency: "USD",
    })
  })

  it("keeps the choices of a draft edited before saving", () => {
    const { entry } = renderForm(
      newForm({
        amount: "5",
        initial_investment: "700",
        _last_investment_field: "initial",
        _lots_drive_totals: "0",
        _purchase_lots: JSON.stringify([
          { key: "a", date: "2024-01-10", shares: "1", price: "100", fees: "" },
        ]),
      }),
      "create",
    )
    const draft = entry()
    cleanup()

    const again = renderForm(config.draftToForm(draft), "create")

    expect(again.entry()).toMatchObject({
      amount: 5,
      initial_investment: 700,
      _tx_options: draft._tx_options,
    })
  })

  it("hides the contract once the coin is picked", () => {
    renderForm(newForm({ contract_address: "0xabc" }), "create")

    expect(field("contract_address")).toBeNull()
    expect(screen.getByText("0xabc")).toBeInTheDocument()
  })
})

describe("changing the amount of a coin", () => {
  const trade = {
    kind: "BUY",
    shares: 3,
    initial_investment: 110000,
    average_buy_price: 36666.67,
    market_value: 150000,
    closes_position: false,
    realized_gain: null,
    cost_sold: null,
    proceeds: null,
    entry_id: null,
    transactions: { created: [], updated: [], deleted: [] },
  }

  it("is a purchase at today's price unless said otherwise", async () => {
    api.tradeManualPosition.mockResolvedValue(trade)
    const draft = saved()
    const { entry } = renderForm(config.draftToForm(draft), "edit")

    type(field("amount"), "3")

    await waitFor(() => expect(entry(draft).initial_investment).toBe(110000))
    expect(entry(draft)._tx_options).toEqual({
      share_change: { kind: "TRADE", date: localDay(), price: 50000 },
    })
    expect(entry(draft).market_value).toBe(150000)
  })

  it("can be received without paying, or a correction", async () => {
    api.tradeManualPosition.mockResolvedValue({
      ...trade,
      kind: "REWARD",
      initial_investment: 60000,
      average_buy_price: 20000,
    })
    const draft = saved()
    const { entry } = renderForm(config.draftToForm(draft), "edit")
    type(field("amount"), "3")

    fireEvent.click(screen.getByTestId("holding-share-change-reward"))
    await waitFor(() =>
      expect(api.tradeManualPosition).toHaveBeenLastCalledWith(
        expect.objectContaining({ kind: "REWARD", shares: 1 }),
      ),
    )
    await waitFor(() => expect(entry(draft).average_buy_price).toBe(20000))
    expect(entry(draft).initial_investment).toBe(60000)
    expect(entry(draft)._tx_options.share_change.kind).toBe("REWARD")

    fireEvent.click(screen.getByTestId("holding-share-change-correction"))
    expect(entry(draft)._tx_options.share_change.kind).toBe("CORRECTION")
  })

  it("gives back what was paid when it was not a purchase after all", async () => {
    api.tradeManualPosition.mockResolvedValue(trade)
    const draft = saved()
    const { entry } = renderForm(config.draftToForm(draft), "edit")
    const paid = entry(draft).initial_investment
    type(field("amount"), "3")
    await waitFor(() => expect(entry(draft).initial_investment).toBe(110000))

    fireEvent.click(screen.getByTestId("holding-share-change-correction"))
    expect(entry(draft).initial_investment).toBe(paid)
    expect(entry(draft).average_buy_price).toBeCloseTo(paid / 3)

    // a purchase again, and then the amount it had
    fireEvent.click(screen.getByTestId("holding-share-change-trade"))
    await waitFor(() => expect(entry(draft).initial_investment).toBe(110000))
    type(field("amount"), String(draft.amount))
    await waitFor(() => expect(entry(draft).initial_investment).toBe(paid))
    expect(entry(draft).average_buy_price).toBeCloseTo(paid / draft.amount)
    expect(entry(draft)._tx_options).toBeUndefined()
  })

  it("gives it back too when the edit was left for later", async () => {
    api.tradeManualPosition.mockResolvedValue(trade)
    const draft = saved()
    const first = renderForm(config.draftToForm(draft), "edit")
    const paid = first.entry(draft).initial_investment
    type(field("amount"), "3")
    await waitFor(() =>
      expect(first.entry(draft).initial_investment).toBe(110000),
    )
    const staged = { ...draft, ...first.entry(draft) }
    cleanup()

    const again = renderForm(config.draftToForm(staged), "edit")
    fireEvent.click(screen.getByTestId("holding-share-change-correction"))

    await waitFor(() =>
      expect(again.entry(staged).initial_investment).toBe(paid),
    )
  })

  it("stops being received once there is less", async () => {
    api.tradeManualPosition.mockResolvedValue(trade)
    const draft = saved()
    const { entry } = renderForm(config.draftToForm(draft), "edit")
    type(field("amount"), "3")
    fireEvent.click(screen.getByTestId("holding-share-change-reward"))

    type(field("amount"), "1")

    await waitFor(() =>
      expect(entry(draft)._tx_options.share_change.kind).toBe("TRADE"),
    )
  })

  it("is not saved as a purchase without a price", async () => {
    const draft = saved({ market_value: null })
    const { errors } = renderForm(config.draftToForm(draft), "edit")

    type(field("amount"), "3")

    await waitFor(() =>
      expect(errors().amount).toBe(holdings.shareChange.needsPrice),
    )
    fireEvent.click(screen.getByTestId("holding-share-change-correction"))
    await waitFor(() => expect(errors()).toEqual({}))
  })

  it("cannot be received when there is less", () => {
    renderForm(config.draftToForm(saved()), "edit")

    type(field("amount"), "1")

    expect(screen.queryByTestId("holding-share-change-reward")).toBeNull()
  })

  it("leaves a coin opened and closed as it was", () => {
    const draft = saved({
      amount: 0.00000001,
      average_buy_price: 1234567.123456789,
      initial_investment: 0.0123,
    })
    const { entry } = renderForm(config.draftToForm(draft), "edit")

    expect(
      config.normalizeDraftForCompare({ ...draft, ...entry(draft) }),
    ).toEqual(config.normalizeDraftForCompare(draft))
  })
})
