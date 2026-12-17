import { useEffect, useState, type ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { localDay } from "@/components/manual/depositDates"
import {
  HoldingFormTransactions,
  holdingFormDefaults,
  holdingTxOptions,
} from "@/components/manual/holdings/HoldingFormTransactions"
import {
  PurchaseLotsEditor,
  emptyLot,
  lotsToPurchases,
  purchaseTotals,
  type LotDraft,
} from "@/components/manual/holdings/PurchaseLotsEditor"
import {
  currencyDecimals,
  roundMoney,
} from "@/components/manual/holdings/holdingUtils"
import {
  TradeHoldingDialog,
  type HoldingTarget,
} from "@/components/manual/holdings/TradeHoldingDialog"
import { DeleteHoldingDialog } from "@/components/manual/holdings/DeleteHoldingDialog"
import {
  clearSuggestedPrices,
  nextAutoPrice,
  type PriceInstrument,
} from "@/components/manual/holdings/priceSuggestion"
import { ProductType, type InstrumentPriceSuggestion } from "@/types/position"

const api = vi.hoisted(() => ({
  getInstrumentPrice: vi.fn(),
  tradeManualPosition: vi.fn(),
  getManualHoldingLots: vi.fn(),
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ showToast: vi.fn() }),
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))
vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    id,
    value,
    onChange,
  }: {
    id?: string
    value?: string
    onChange: (value: string) => void
  }) => (
    <input
      data-testid={id}
      value={value ?? ""}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))

const PAST = "2023-03-12"
const OTHER = "2023-06-01"
const price = en.management.manualPositions.holdings.price

const close = (
  date: string,
  value: number,
  quoteDate = date,
): InstrumentPriceSuggestion => ({
  date,
  quote_date: quoteDate,
  price: value,
  currency: "EUR",
  quote_price: value,
  quote_currency: "EUR",
  source: "yfinance",
})

const closes: Record<string, InstrumentPriceSuggestion | null> = {
  [PAST]: close(PAST, 34.12, "2023-03-10"),
  [OTHER]: close(OTHER, 40.5),
}

const target: HoldingTarget = {
  entityId: "entity-1",
  entityName: "My broker",
  productType: ProductType.STOCK_ETF,
  entryId: "entry-1",
  name: "World ETF",
  isin: "IE00B4L5Y983",
  ticker: "IWDA",
  equityType: "ETF",
  currency: "EUR",
  shares: 120,
  marketValue: 6600,
  initialInvestment: 6000,
}

const type = (testId: string, value: string) => {
  const input = screen.getByTestId(testId)
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
}

const pick = (testId: string, value: string) =>
  fireEvent.change(screen.getByTestId(testId), { target: { value } })

beforeEach(() => {
  api.getInstrumentPrice.mockImplementation(
    async ({ date }: { date: string }) => closes[date] ?? null,
  )
  api.getManualHoldingLots.mockResolvedValue({
    trades_after: null,
    transaction_ids: [],
  })
  api.tradeManualPosition.mockResolvedValue(null)
})

afterEach(() => {
  cleanup()
  clearSuggestedPrices()
  vi.clearAllMocks()
})

describe("nextAutoPrice", () => {
  const suggestion = close(PAST, 34.12)

  it("fills a price nobody typed with the close of the day", () => {
    expect(
      nextAutoPrice({
        price: 55,
        filled: 55,
        date: PAST,
        todayPrice: 55,
        suggestion,
      }),
    ).toBe(34.12)
    expect(
      nextAutoPrice({
        price: null,
        filled: null,
        date: PAST,
        todayPrice: 55,
        suggestion,
      }),
    ).toBe(34.12)
  })

  it("never replaces a typed price", () => {
    expect(
      nextAutoPrice({
        price: 30,
        filled: 55,
        date: PAST,
        todayPrice: 55,
        suggestion,
      }),
    ).toBeNull()
  })

  it("goes back to the current price for today", () => {
    expect(
      nextAutoPrice({
        price: 34.12,
        filled: 34.12,
        date: localDay(),
        todayPrice: 55,
        suggestion: null,
      }),
    ).toBe(55)
  })

  it("ignores the close of another day", () => {
    expect(
      nextAutoPrice({
        price: 55,
        filled: 55,
        date: OTHER,
        todayPrice: 55,
        suggestion,
      }),
    ).toBeNull()
  })
})

describe("the buy and sell dialog", () => {
  const renderDialog = (overrides: Partial<HoldingTarget> = {}) =>
    render(
      <TradeHoldingDialog
        target={{ ...target, ...overrides }}
        kind="BUY"
        onClose={vi.fn()}
        onTraded={vi.fn()}
      />,
    )

  it("suggests the close of the day picked and says where it comes from", async () => {
    renderDialog()
    expect(screen.getByTestId("trade-price")).toHaveValue("55")

    pick("trade-date", PAST)

    expect(
      await screen.findByTestId("trade-price-suggestion-loading"),
    ).toHaveTextContent(price.lookingUp)
    await waitFor(() =>
      expect(screen.getByTestId("trade-price")).toHaveValue("34.12"),
    )
    expect(screen.getByTestId("trade-price-suggestion-hint")).toHaveTextContent(
      "Close on Mar 10, 2023",
    )
    expect(api.getInstrumentPrice).toHaveBeenCalledWith({
      product_type: ProductType.STOCK_ETF,
      date: PAST,
      currency: "EUR",
      isin: "IE00B4L5Y983",
      ticker: null,
      name: "World ETF",
      equity_type: "ETF",
    })

    // another day refreshes it, today brings the current price back
    pick("trade-date", OTHER)
    await waitFor(() =>
      expect(screen.getByTestId("trade-price")).toHaveValue("40.5"),
    )
    pick("trade-date", localDay())
    await waitFor(() =>
      expect(screen.getByTestId("trade-price")).toHaveValue("55"),
    )
  })

  it("never overwrites a typed price, and offers the close in one tap", async () => {
    renderDialog()
    type("trade-price", "33")

    pick("trade-date", PAST)

    const hint = await screen.findByTestId("trade-price-suggestion-hint")
    expect(screen.getByTestId("trade-price")).toHaveValue("33")
    expect(hint).toHaveTextContent("Close on Mar 10, 2023 · Use €34.12")
    expect(hint).not.toHaveAttribute("data-far")

    fireEvent.click(screen.getByTestId("trade-price-suggestion-use"))
    expect(screen.getByTestId("trade-price")).toHaveValue("34.12")
  })

  it("points out a typed price far from the close, without blocking", async () => {
    renderDialog()
    type("trade-shares", "10")
    type("trade-price", "60")

    pick("trade-date", PAST)

    const hint = await screen.findByTestId("trade-price-suggestion-hint")
    expect(hint).toHaveAttribute("data-far", "true")
    expect(hint).toHaveTextContent("Far from the close on Mar 10, 2023")
    expect(screen.getByTestId("trade-price")).toHaveValue("60")
    expect(screen.getByTestId("trade-amount")).toHaveValue("600")
  })

  it("keeps the field as it is when no close is known", async () => {
    renderDialog()

    pick("trade-date", "2023-01-02")

    await waitFor(() =>
      expect(
        screen.queryByTestId("trade-price-suggestion-loading"),
      ).not.toBeInTheDocument(),
    )
    expect(screen.getByTestId("trade-price")).toHaveValue("55")
    expect(
      screen.queryByTestId("trade-price-suggestion-hint"),
    ).not.toBeInTheDocument()
  })

  it("buys the shares an amount gives at the close", async () => {
    renderDialog({ productType: ProductType.FUND, ticker: null })
    type("trade-amount", "1000")
    expect(screen.getByTestId("trade-shares")).toHaveValue("18.181818")

    pick("trade-date", OTHER)

    await waitFor(() =>
      expect(screen.getByTestId("trade-shares")).toHaveValue("24.691358"),
    )
    expect(screen.getByTestId("trade-amount")).toHaveValue("1000")
    // the amount typed is sent as it is, the shares follow it
    await waitFor(() =>
      expect(api.tradeManualPosition.mock.lastCall?.[0]).toMatchObject({
        amount: 1000,
        shares: 24.691358,
        price: 40.5,
      }),
    )
  })

  it("asks each instrument and day once, and never by name alone", async () => {
    const { unmount } = renderDialog()
    pick("trade-date", PAST)
    await screen.findByTestId("trade-price-suggestion-hint")
    unmount()

    renderDialog()
    pick("trade-date", PAST)
    await screen.findByTestId("trade-price-suggestion-hint")
    expect(api.getInstrumentPrice).toHaveBeenCalledTimes(1)
    cleanup()

    renderDialog({ isin: null, ticker: null })
    pick("trade-date", OTHER)
    await new Promise(resolve => setTimeout(resolve, 500))
    expect(api.getInstrumentPrice).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId("trade-price")).toHaveValue("55")
  })
})

describe("selling everything", () => {
  it("prices the sale at the close of the day it was sold", async () => {
    render(
      <DeleteHoldingDialog
        target={target}
        canSell
        onClose={vi.fn()}
        onSold={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByTestId("delete-holding-sold"))
    expect(screen.getByTestId("delete-holding-price")).toHaveValue("55")

    pick("delete-holding-date", PAST)

    await waitFor(() =>
      expect(screen.getByTestId("delete-holding-price")).toHaveValue("34.12"),
    )
    expect(
      screen.getByTestId("delete-holding-price-suggestion-hint"),
    ).toHaveTextContent("Close on Mar 10, 2023")
  })
})

function LotsHarness({
  initial,
  onLots,
  currentPrice = null,
}: {
  initial: LotDraft[]
  onLots: (lots: LotDraft[]) => void
  currentPrice?: number | null
}) {
  const [lots, setLots] = useState(initial)
  useEffect(() => {
    onLots(lots)
  }, [lots, onLots])
  return (
    <PurchaseLotsEditor
      lots={lots}
      onChange={setLots}
      currency="EUR"
      productType={ProductType.FUND}
      idPrefix="lots"
      instrument={{
        productType: ProductType.FUND,
        currency: "EUR",
        isin: "LU0996182563",
        name: "Fund",
        currentPrice,
      }}
    />
  )
}

describe("purchase lots", () => {
  const renderLots = (
    initial: LotDraft[],
    currentPrice: number | null = null,
  ) => {
    let latest = initial
    render(
      <LotsHarness
        initial={initial}
        onLots={lots => (latest = lots)}
        currentPrice={currentPrice}
      />,
    )
    return () => latest
  }

  it("fills each purchase day's close at once, and keeps typed prices", async () => {
    const lots = renderLots([
      emptyLot({ key: "a", date: PAST, shares: "10" }),
      emptyLot({ key: "b", date: OTHER, shares: "5" }),
      emptyLot({ key: "c", date: OTHER, shares: "1", price: "39" }),
    ])

    await waitFor(() => expect(lots()[1].price).toBe("40.5"))
    expect(lots()[0].price).toBe("34.12")
    expect(lots()[2].price).toBe("39")
    expect(
      screen.getByTestId("lots-lot-2-price-suggestion-hint"),
    ).toHaveTextContent("Use €40.50")

    // a new day for a filled price follows it
    pick("lots-lot-0-date", OTHER)
    await waitFor(() => expect(lots()[0].price).toBe("40.5"))
  })

  it("buys with the amount typed what the close gives", async () => {
    const lots = renderLots([emptyLot({ key: "a" })])

    type("lots-lot-0-amount", "810")
    pick("lots-lot-0-date", OTHER)

    await waitFor(() => expect(lots()[0].price).toBe("40.5"))
    expect(lots()[0].shares).toBe("20")
    // and the amount typed is what is recorded
    expect(lotsToPurchases(lots())).toEqual([
      { date: OTHER, shares: 20, price: 40.5, amount: 810 },
    ])
  })

  it("offers to remove a purchase only when there are several", () => {
    renderLots([emptyLot({ key: "a", date: PAST })])
    expect(screen.queryByTestId("lots-lot-0-remove")).toBeNull()
    cleanup()

    const lots = renderLots([
      emptyLot({ key: "a", date: PAST }),
      emptyLot({ key: "b", date: OTHER }),
    ])
    fireEvent.click(screen.getByTestId("lots-lot-1-remove"))

    expect(lots().map(lot => lot.key)).toEqual(["a"])
    expect(screen.queryByTestId("lots-lot-0-remove")).toBeNull()
  })

  it("says where a price comes from right under it", async () => {
    renderLots([emptyLot({ key: "a", date: PAST, shares: "10" })])

    const hint = await screen.findByTestId("lots-lot-0-price-suggestion-hint")
    const priceCell = screen
      .getByTestId("lots-lot-0-price")
      .closest(".space-y-1") as HTMLElement
    expect(priceCell.nextElementSibling).toBe(hint)
  })

  it("prices a purchase of today at the price the form knows", async () => {
    const lots = renderLots(
      [emptyLot({ key: "a", date: localDay(), shares: "2" })],
      61.25,
    )

    await waitFor(() => expect(lots()[0].price).toBe("61.25"))
    expect(api.getInstrumentPrice).not.toHaveBeenCalled()
  })

  it("leaves a purchase of today empty when no price is known", async () => {
    const lots = renderLots([emptyLot({ key: "a", date: localDay() })])

    await new Promise(resolve => setTimeout(resolve, 50))
    expect(lots()[0].price).toBe("")
  })
})

describe("money in what the forms send", () => {
  it("rounds to the currency's minor unit, halves away from zero", () => {
    expect(currencyDecimals("EUR")).toBe(2)
    expect(currencyDecimals("JPY")).toBe(0)
    expect(currencyDecimals("KWD")).toBe(3)
    expect(roundMoney(7.778215 * 64.2821, "EUR")).toBe(500)
    expect(roundMoney(1.005, "EUR")).toBe(1.01)
    expect(roundMoney(-1.005, "EUR")).toBe(-1.01)
    expect(roundMoney(1234.5, "JPY")).toBe(1235)
  })

  it("adds up purchases as the backend records them", () => {
    const totals = purchaseTotals(
      [
        { date: PAST, shares: 7.778215, price: 64.2821, amount: 500 },
        { date: OTHER, shares: 3, price: 33.333, fees: 0.01 },
      ],
      "EUR",
    )

    // 500 typed, 99.999 recorded as 100.00, and the fee
    expect(totals.invested).toBe(600.01)
  })

  it("sends the amount invested of a single purchase as it was typed", () => {
    expect(
      holdingTxOptions(
        baseForm({
          _purchase_date: PAST,
          initial_investment: "500",
          _last_investment_field: "initial",
        }),
        { shares: 7.778215, average_buy_price: 64.2821 },
      ),
    ).toEqual({
      purchases: [
        { date: PAST, shares: 7.778215, price: 64.2821, amount: 500 },
      ],
    })
  })
})

type Form = ReturnType<typeof baseForm>

const baseForm = (overrides: Record<string, string> = {}) => ({
  entity_id: "entity-1",
  entity_mode: "select" as const,
  new_entity_name: "",
  shares: "",
  average_buy_price: "",
  initial_investment: "",
  market_value: "",
  currency: "EUR",
  _last_investment_field: "",
  ...holdingFormDefaults(),
  ...overrides,
})

function FormHarness({
  initial,
  onForm,
  instrument = {},
}: {
  initial: Form
  onForm: (form: Form) => void
  instrument?: Partial<PriceInstrument>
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
      instrument={{
        productType: ProductType.STOCK_ETF,
        currency: "EUR",
        isin: "IE00B4L5Y983",
        name: "World ETF",
        equityType: "ETF",
        ...instrument,
      }}
    />
  )
}

describe("the add and edit forms", () => {
  const renderForm = (
    initial: Form,
    instrument: Partial<PriceInstrument> = {},
  ) => {
    let latest = initial
    const view = render(
      <FormHarness
        initial={initial}
        onForm={form => (latest = form)}
        instrument={instrument}
      />,
    )
    const rerender = (next: Partial<PriceInstrument>) =>
      view.rerender(
        <FormHarness
          initial={initial}
          onForm={form => (latest = form)}
          instrument={next}
        />,
      )
    return Object.assign(() => latest, { rerender })
  }

  it("waits for a ticker to be complete before looking it up", async () => {
    const form = renderForm(baseForm({ shares: "10" }), {
      isin: "",
      ticker: "AAP",
      tickerSettled: false,
    })

    pick("holding-purchase-date", PAST)
    await new Promise(resolve => setTimeout(resolve, 500))
    expect(api.getInstrumentPrice).not.toHaveBeenCalled()

    form.rerender({ isin: "", ticker: "AAPL", tickerSettled: true })

    await waitFor(() => expect(form().average_buy_price).toBe("34.12"))
    expect(api.getInstrumentPrice).toHaveBeenCalledTimes(1)
    expect(api.getInstrumentPrice.mock.lastCall?.[0]).toMatchObject({
      isin: null,
      ticker: "AAPL",
    })
  })

  it("takes the price the form knows for a purchase made today", async () => {
    const form = renderForm(baseForm({ shares: "10" }), { currentPrice: 61.25 })

    pick("holding-purchase-date", localDay())

    await waitFor(() => expect(form().average_buy_price).toBe("61.25"))
    expect(api.getInstrumentPrice).not.toHaveBeenCalled()
  })

  it("takes the close of the purchase day as the price nobody typed", async () => {
    const form = renderForm(baseForm({ shares: "10" }))

    pick("holding-purchase-date", PAST)

    await waitFor(() => expect(form().average_buy_price).toBe("34.12"))
    expect(form()._last_investment_field).toBe("average")
    expect(
      screen.getByTestId("holding-purchase-price-suggestion-hint"),
    ).toHaveTextContent("Close on Mar 10, 2023")

    // a day without a close takes it back
    pick("holding-purchase-date", "2023-01-02")
    await waitFor(() => expect(form().average_buy_price).toBe(""))
  })

  it("works out the shares an amount invested bought", async () => {
    const form = renderForm(
      baseForm({
        initial_investment: "810",
        _last_investment_field: "initial",
      }),
    )

    pick("holding-purchase-date", OTHER)

    await waitFor(() => expect(form().shares).toBe("20"))
    expect(form().average_buy_price).toBe("40.5")
  })

  it("leaves a typed price alone and offers the close", async () => {
    const form = renderForm(
      baseForm({
        shares: "10",
        average_buy_price: "50",
        _last_investment_field: "average",
      }),
    )

    pick("holding-purchase-date", PAST)

    const hint = await screen.findByTestId(
      "holding-purchase-price-suggestion-hint",
    )
    expect(hint).toHaveAttribute("data-far", "true")
    expect(form().average_buy_price).toBe("50")
    fireEvent.click(screen.getByTestId("holding-purchase-price-suggestion-use"))
    expect(form().average_buy_price).toBe("34.12")
  })

  it("prices a new share count on the day it changed", async () => {
    const form = renderForm(
      baseForm({
        shares: "120",
        _original_entry_id: "entry-1",
        _original_shares: "100",
        _original_market_value: "5500",
      }),
    )
    await waitFor(() => expect(form()._share_change).not.toBe(""))
    expect(screen.getByTestId("holding-share-change-price")).toHaveValue("55")

    pick("holding-share-change-date", PAST)

    await waitFor(() =>
      expect(JSON.parse(form()._share_change)).toMatchObject({
        date: PAST,
        price: 34.12,
      }),
    )
    expect(
      screen.getByTestId("holding-share-change-price-suggestion-hint"),
    ).toHaveTextContent("Close on Mar 10, 2023")
  })
})
