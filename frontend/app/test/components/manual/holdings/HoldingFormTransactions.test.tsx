import { useEffect, useState, type ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  HoldingFormTransactions,
  holdingFormDefaults,
  holdingTxOptions,
  validateHoldingTransactions,
} from "@/components/manual/holdings/HoldingFormTransactions"
import { localDay } from "@/components/manual/depositDates"
import { manualPositionConfigs } from "@/components/manual/manualPositionConfigs"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({ tradeManualPosition: vi.fn() }))

vi.mock("@/services/api", async importOriginal => ({
  ...(await importOriginal<typeof import("@/services/api")>()),
  ...api,
}))
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

type Form = ReturnType<typeof baseForm>

const baseForm = (overrides: Record<string, string> = {}) => ({
  entity_id: "entity-1",
  entity_mode: "select" as const,
  new_entity_name: "",
  shares: "120",
  average_buy_price: "50",
  initial_investment: "6000",
  market_value: "6600",
  currency: "EUR",
  _last_investment_field: "average",
  ...holdingFormDefaults(),
  ...overrides,
})

function Harness({
  initial,
  onForm,
}: {
  initial: Form
  onForm: (form: Form) => void
}) {
  const [form, setForm] = useState(initial)
  useEffect(() => {
    onForm(form)
  }, [form, onForm])
  return (
    <HoldingFormTransactions
      form={form}
      updateField={(field, value) =>
        setForm(previous => ({ ...previous, [field]: value }))
      }
      errors={{}}
      productType={ProductType.STOCK_ETF}
      trackingActive={false}
    />
  )
}

const renderHarness = (initial: Form) => {
  let latest = initial
  render(<Harness initial={initial} onForm={form => (latest = form)} />)
  return () => latest
}

const pt = en.management.manualPositions.holdings.purchases

describe("HoldingFormTransactions for a new holding", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("records nothing without a date, and one purchase with today", () => {
    const form = renderHarness(baseForm())

    expect(screen.getByTestId("holding-purchase-hint")).toHaveTextContent(
      pt.noDateHint,
    )
    expect(
      holdingTxOptions(form(), { shares: 120, average_buy_price: 50 }),
    ).toBeUndefined()

    fireEvent.click(screen.getByTestId("holding-purchase-today"))

    expect(screen.getByTestId("holding-purchase-hint")).toHaveTextContent(
      pt.oneDateHint,
    )
    expect(
      holdingTxOptions(form(), { shares: 120, average_buy_price: 50 }),
    ).toEqual({
      purchases: [{ date: localDay(), shares: 120, price: 50 }],
    })
  })

  it("turns into a list of purchases that sets the totals", async () => {
    const form = renderHarness(
      baseForm({
        shares: "1",
        initial_investment: "",
        average_buy_price: "",
        _purchase_lots: JSON.stringify([
          { key: "a", date: "2025-01-10", shares: "80", price: "45", fees: "" },
          { key: "b", date: "2025-02-10", shares: "40", price: "60", fees: "" },
        ]),
      }),
    )

    expect(screen.getByTestId("holding-purchase-totals")).toHaveTextContent(
      "120 shares · €6,000.00 invested · average €50.00",
    )
    await waitFor(() => expect(form().initial_investment).toBe("6000"))
    expect(form().shares).toBe("120")
    expect(form().average_buy_price).toBe("50")
    expect(holdingTxOptions(form(), { shares: 120 })).toEqual({
      purchases: [
        { date: "2025-01-10", shares: 80, price: 45 },
        { date: "2025-02-10", shares: 40, price: 60 },
      ],
    })
  })

  it("keeps the fees of a purchase out of the way until asked for", () => {
    const form = renderHarness(
      baseForm({
        _purchase_lots: JSON.stringify([
          { key: "a", date: "2025-01-10", shares: "80", price: "45", fees: "" },
          {
            key: "b",
            date: "2025-02-10",
            shares: "40",
            price: "60",
            fees: "3",
          },
        ]),
      }),
    )

    expect(screen.queryByTestId("holding-purchase-lot-0-fees")).toBeNull()
    // fees already typed stay in sight
    expect(screen.getByTestId("holding-purchase-lot-1-fees")).toHaveValue("3")

    fireEvent.click(screen.getByTestId("holding-purchase-lot-0-add-fees"))
    fireEvent.change(screen.getByTestId("holding-purchase-lot-0-fees"), {
      target: { value: "2" },
    })

    expect(JSON.parse(form()._purchase_lots)[0].fees).toBe("2")
  })

  it("says how many shares a partial history explains", () => {
    renderHarness(
      baseForm({
        _lots_drive_totals: "0",
        _purchase_lots: JSON.stringify([
          { key: "a", date: "2025-01-10", shares: "80", price: "45", fees: "" },
        ]),
      }),
    )

    expect(screen.getByTestId("holding-purchase-explained")).toHaveTextContent(
      "80 of 120 shares explained by these purchases",
    )
  })

  it("adds purchases starting from the shares typed so far", () => {
    const form = renderHarness(baseForm())

    fireEvent.click(screen.getByTestId("holding-add-purchase"))

    const lots = JSON.parse(form()._purchase_lots)
    expect(lots).toHaveLength(2)
    expect(lots[0]).toMatchObject({ shares: "120", price: "50" })
    expect(screen.getByTestId("holding-purchase-lot-1")).toBeInTheDocument()
  })

  it("flags purchases that are incomplete or exceed the holding", () => {
    const t = (path: string) => path
    expect(
      validateHoldingTransactions(
        baseForm({
          _purchase_lots: JSON.stringify([
            { key: "a", date: "", shares: "10", price: "1", fees: "" },
          ]),
        }),
        t,
      )._purchase_lots,
    ).toBe("management.manualPositions.holdings.purchases.invalidLot")
    expect(
      validateHoldingTransactions(
        baseForm({
          shares: "50",
          _purchase_lots: JSON.stringify([
            {
              key: "a",
              date: "2025-01-01",
              shares: "80",
              price: "1",
              fees: "",
            },
          ]),
        }),
        t,
      )._purchase_lots,
    ).toBe("management.manualPositions.holdings.purchases.exceeds")
  })
})

describe("HoldingFormTransactions for an existing holding", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  const existing = (shares: string) =>
    baseForm({
      shares,
      _original_entry_id: "entry-1",
      _original_shares: "100",
      _original_market_value: "5500",
    })

  it("reads a higher count as a purchase today at the current price", async () => {
    api.tradeManualPosition.mockResolvedValue({
      kind: "BUY",
      shares: 120,
      initial_investment: 6100,
      average_buy_price: 50.8333,
      market_value: 6600,
      closes_position: false,
      realized_gain: null,
      cost_sold: null,
      proceeds: null,
      entry_id: null,
      transactions: { created: [], updated: [], deleted: [] },
    })
    const form = renderHarness(existing("120"))

    expect(screen.getByTestId("holding-share-change")).toHaveTextContent(
      "+20 shares: purchase",
    )
    expect(screen.getByTestId("holding-share-change-price")).toHaveValue("55")
    await waitFor(() => expect(form().initial_investment).toBe("6100"))
    expect(form().market_value).toBe("6600")
    expect(api.tradeManualPosition.mock.lastCall?.[0]).toMatchObject({
      kind: "BUY",
      shares: 20,
      price: 55,
      date: localDay(),
      entry_id: "entry-1",
      preview: true,
    })
    expect(holdingTxOptions(form(), { shares: 120 })).toEqual({
      share_change: { kind: "TRADE", date: localDay(), price: 55 },
    })
  })

  it("can be a correction instead, which records nothing", () => {
    api.tradeManualPosition.mockResolvedValue(null)
    const form = renderHarness(existing("90"))

    expect(screen.getByTestId("holding-share-change")).toHaveTextContent(
      "−10 shares: sale",
    )
    expect(screen.getByTestId("holding-share-change-trade")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
    fireEvent.click(screen.getByTestId("holding-share-change-correction"))

    expect(
      screen.getByTestId("holding-share-change-correction"),
    ).toHaveAttribute("aria-pressed", "true")
    expect(screen.getByTestId("holding-share-change")).toHaveTextContent(
      en.management.manualPositions.holdings.shareChange.correctionHint,
    )
    expect(holdingTxOptions(form(), { shares: 90 })).toEqual({
      share_change: { kind: "CORRECTION", date: localDay(), price: 55 },
    })
  })

  it("keeps what was paid when a purchase turns out to be a correction", async () => {
    api.tradeManualPosition.mockResolvedValue({
      kind: "BUY",
      shares: 120,
      initial_investment: 6100,
      average_buy_price: 50.8333,
      market_value: 6600,
      closes_position: false,
      realized_gain: null,
      cost_sold: null,
      proceeds: null,
      entry_id: null,
      transactions: { created: [], updated: [], deleted: [] },
    })
    const form = renderHarness({
      ...existing("120"),
      initial_investment: "5000",
    })
    await waitFor(() => expect(form().initial_investment).toBe("6100"))

    fireEvent.click(screen.getByTestId("holding-share-change-correction"))

    await waitFor(() => expect(form().initial_investment).toBe("5000"))
    expect(form()._last_investment_field).toBe("initial")
  })

  it("asks for the fees of the trade only when there are some", () => {
    api.tradeManualPosition.mockResolvedValue(null)
    const form = renderHarness(existing("120"))

    expect(screen.queryByTestId("holding-share-change-fees")).toBeNull()
    fireEvent.click(screen.getByTestId("holding-share-change-add-fees"))
    fireEvent.change(screen.getByTestId("holding-share-change-fees"), {
      target: { value: "4" },
    })

    expect(holdingTxOptions(form(), { shares: 120 })).toEqual({
      share_change: { kind: "TRADE", date: localDay(), price: 55, fees: 4 },
    })
  })

  it("says nothing while the count is unchanged", () => {
    renderHarness(existing("100"))

    expect(screen.queryByTestId("holding-share-change")).toBeNull()
  })
})

describe("stock config", () => {
  it("sends the purchases with the new entry", () => {
    const config = manualPositionConfigs.stocks
    const form = {
      ...config.createEmptyForm({ defaultCurrency: "EUR" }),
      entity_id: "entity-1",
      name: "World ETF",
      isin: "IE00WORLD001",
      shares: "10",
      average_buy_price: "50",
      _purchase_date: "2025-01-10",
    }

    const entry = config.buildEntryFromForm(form, {})
    const payload = config.toPayloadEntry({
      ...entry,
      localId: "local",
      entityId: "entity-1",
      entityName: "Broker",
    })

    expect(payload.tx_options).toEqual({
      purchases: [{ date: "2025-01-10", shares: 10, price: 50 }],
    })
  })
})

describe("totals set by the purchases", () => {
  afterEach(cleanup)

  const lookup = (path: string): string =>
    path
      .split(".")
      .reduce<unknown>(
        (node, key) => (node as Record<string, unknown>)?.[key],
        en,
      ) as string

  const renderFields = (overrides: Record<string, string>) => {
    const config = manualPositionConfigs.stocks
    const form = {
      ...config.createEmptyForm({ defaultCurrency: "EUR" }),
      entity_id: "entity-1",
      name: "World ETF",
      shares: "120",
      average_buy_price: "50",
      initial_investment: "6000",
      _purchase_lots: JSON.stringify([
        { key: "a", date: "2025-01-10", shares: "120", price: "50", fees: "" },
      ]),
      ...overrides,
    }
    const updateField = vi.fn()
    render(
      <>
        {config.renderFormFields({
          form,
          updateField,
          errors: {},
          clearError: vi.fn(),
          t: lookup,
          entityOptions: [],
          currencyOptions: ["EUR"],
          defaultCurrency: "EUR",
          locale: "en-US",
          mode: "create",
          canEditEntity: true,
          exchangeRates: null,
        })}
      </>,
    )
    return updateField
  }

  it("shows them as worked out, not typed", () => {
    renderFields({})

    expect(document.getElementById("shares")).toHaveAttribute("readonly")
    expect(screen.getAllByText(pt.fromPurchases).length).toBeGreaterThanOrEqual(
      3,
    )
  })

  it("lets them be typed once the holding has more than the purchases", () => {
    renderFields({ _lots_drive_totals: "0" })

    expect(document.getElementById("shares")).not.toHaveAttribute("readonly")
    expect(screen.queryByText(pt.fromPurchases)).toBeNull()
  })
})

describe("a stock known by its ticker", () => {
  afterEach(cleanup)

  const renderTicker = (settled: string) => {
    const config = manualPositionConfigs.stocks
    const updateField = vi.fn()
    render(
      <>
        {config.renderFormFields({
          form: {
            ...config.createEmptyForm({ defaultCurrency: "EUR" }),
            ticker: "AAP",
            _ticker_settled: settled,
          },
          updateField,
          errors: {},
          clearError: vi.fn(),
          t: (path: string) => path,
          entityOptions: [],
          currencyOptions: ["EUR"],
          defaultCurrency: "EUR",
          locale: "en-US",
          mode: "create",
          canEditEntity: true,
          exchangeRates: null,
        })}
      </>,
    )
    return updateField
  }

  it("is complete once its field is left", () => {
    const updateField = renderTicker("")

    fireEvent.blur(document.getElementById("ticker")!)

    expect(updateField).toHaveBeenCalledWith("_ticker_settled", "1")
  })

  it("is not complete again while it is being typed", () => {
    const updateField = renderTicker("1")

    fireEvent.change(document.getElementById("ticker")!, {
      target: { value: "AAPL" },
    })

    expect(updateField).toHaveBeenCalledWith("ticker", "AAPL")
    expect(updateField).toHaveBeenCalledWith("_ticker_settled", "")
  })

  it("a saved draft counts as complete", () => {
    const form = manualPositionConfigs.stocks.draftToForm({
      ticker: "AAPL",
    } as never)

    expect(form._ticker_settled).toBe("1")
  })
})
