import type { ReactNode } from "react"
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
  TradeHoldingDialog,
  type HoldingTarget,
} from "@/components/manual/holdings/TradeHoldingDialog"
import { localDay } from "@/components/manual/depositDates"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({
  tradeManualPosition: vi.fn(),
  getManualHoldingLots: vi.fn(),
  getInstrumentPrice: vi.fn(),
}))
const showToast = vi.hoisted(() => vi.fn())

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ showToast }),
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const stock = {
  entityId: "entity-1",
  entityName: "My broker",
  productType: ProductType.STOCK_ETF as const,
  entryId: "entry-1",
  name: "World ETF",
  currency: "EUR",
  shares: 120,
  marketValue: 6600,
  initialInvestment: 6000,
}

const changes = { created: [], updated: [], deleted: [] }
const ht = en.management.manualPositions.holdings

const coin: HoldingTarget = {
  entityId: "entity-1",
  entityName: "My exchange",
  productType: ProductType.CRYPTO,
  entryId: "coin-1",
  name: "Pepe",
  symbol: "PEPE",
  provider: "COINGECKO",
  providerId: "pepe",
  currency: "EUR",
  shares: 1000000,
  marketValue: 7.8123,
  initialInvestment: 0,
}

const renderDialog = (kind: "BUY" | "SELL", target: HoldingTarget = stock) => {
  const onClose = vi.fn()
  const onTraded = vi.fn()
  render(
    <TradeHoldingDialog
      target={target}
      kind={kind}
      onClose={onClose}
      onTraded={onTraded}
    />,
  )
  return { onClose, onTraded }
}

const type = (testId: string, value: string) => {
  const input = screen.getByTestId(testId)
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
}

describe("TradeHoldingDialog", () => {
  beforeEach(() => {
    api.getManualHoldingLots.mockResolvedValue({
      trades_after: "2025-03-01",
      transaction_ids: [],
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("prefills the current price and today, and previews a sale by FIFO", async () => {
    api.tradeManualPosition.mockResolvedValue({
      kind: "SELL",
      shares: 60,
      initial_investment: 2700,
      average_buy_price: 45,
      market_value: 3300,
      closes_position: false,
      realized_gain: -5,
      cost_sold: 3300,
      proceeds: 3295,
      entry_id: null,
      transactions: changes,
    })
    const { onTraded, onClose } = renderDialog("SELL")

    expect(screen.getByTestId("trade-price")).toHaveValue("55")
    expect(
      await screen.findByText(/Trades have to be dated after/),
    ).toBeInTheDocument()
    type("trade-shares", "60")
    expect(screen.getByTestId("trade-amount")).toHaveValue("3300")

    expect(await screen.findByTestId("trade-gain")).toHaveTextContent("-€5.00")
    expect(screen.getByTestId("trade-summary")).toHaveTextContent(
      "60 shares left, €2,700.00 invested.",
    )
    expect(api.tradeManualPosition).toHaveBeenLastCalledWith({
      entity_id: "entity-1",
      product_type: ProductType.STOCK_ETF,
      entry_id: "entry-1",
      kind: "SELL",
      date: localDay(),
      shares: 60,
      price: 55,
      fees: 0,
      preview: true,
    })

    fireEvent.click(screen.getByTestId("trade-confirm"))

    await waitFor(() => expect(onTraded).toHaveBeenCalled())
    expect(api.tradeManualPosition.mock.lastCall?.[0].preview).toBe(false)
    expect(onClose).toHaveBeenCalled()
  })

  it("fills every share for a sale of everything and says it closes", async () => {
    api.tradeManualPosition.mockResolvedValue({
      kind: "SELL",
      shares: 0,
      initial_investment: 0,
      average_buy_price: null,
      market_value: 0,
      closes_position: true,
      realized_gain: 600,
      cost_sold: 6000,
      proceeds: 6600,
      entry_id: null,
      transactions: changes,
    })
    renderDialog("SELL")

    fireEvent.click(screen.getByTestId("trade-sell-all"))

    expect(screen.getByTestId("trade-shares")).toHaveValue("120")
    expect(await screen.findByText(ht.trade.closes)).toBeInTheDocument()
  })

  it("works the amount back into shares", () => {
    renderDialog("BUY")

    type("trade-amount", "1100")

    expect(screen.getByTestId("trade-shares")).toHaveValue("20")
  })

  it("explains a refused trade and does not let it through", async () => {
    api.tradeManualPosition.mockRejectedValue({
      data: {
        code: "INVALID_TRADE",
        reason: "BEFORE_FIRST_RECORD",
        date: "2025-03-01",
        limit: null,
      },
    })
    renderDialog("BUY")

    type("trade-shares", "10")

    expect(await screen.findByTestId("trade-error")).toHaveTextContent(
      "Trades that change this position have to be dated after Mar 1, 2025, when it was first saved.",
    )
    expect(screen.getByTestId("trade-confirm")).toBeDisabled()
  })

  it("refuses to sell more than is held without asking the backend", () => {
    renderDialog("SELL")

    type("trade-shares", "130")

    expect(screen.getByTestId("trade-error")).toHaveTextContent(
      "You only hold 120 shares.",
    )
    expect(api.tradeManualPosition).not.toHaveBeenCalled()
  })

  describe("of a coin", () => {
    const answer = (changes: object) =>
      api.tradeManualPosition.mockResolvedValue({
        kind: "BUY",
        shares: 2000000,
        initial_investment: 12,
        average_buy_price: 0.000006,
        market_value: 15.6,
        closes_position: false,
        realized_gain: null,
        cost_sold: null,
        proceeds: null,
        entry_id: null,
        transactions: { created: [], updated: [], deleted: [] },
        ...changes,
      })

    it("keeps the digits of a price far below a cent", async () => {
      answer({})
      renderDialog("BUY", coin)

      expect(screen.getByTestId("trade-price")).toHaveValue("0.0000078123")
      type("trade-amount", "7.8123")
      expect(screen.getByTestId("trade-shares")).toHaveValue("1000000")
      expect(await screen.findByTestId("trade-result")).toHaveTextContent(
        "You will hold 2,000,000 PEPE, €12.00 invested at an average of €0.000006.",
      )
    })

    it("fills the price of today with the digits a price is kept with", () => {
      answer({ kind: "REWARD" })
      renderDialog("BUY", {
        ...coin,
        name: "Bitcoin",
        symbol: "BTC",
        providerId: "bitcoin",
        shares: 0.05,
        marketValue: 2201.89767915,
      })

      expect(screen.getByTestId("trade-price")).toHaveValue("44037.9536")
      fireEvent.click(screen.getByTestId("trade-kind-reward"))
      expect(screen.getByTestId("trade-price")).toHaveValue("44037.9536")
    })

    it("records what was received without asking for an amount", async () => {
      answer({ kind: "REWARD", initial_investment: null })
      const { onTraded } = renderDialog("BUY", coin)

      fireEvent.click(screen.getByTestId("trade-kind-reward"))
      expect(screen.queryByTestId("trade-amount")).toBeNull()
      expect(screen.queryByTestId("trade-add-fees")).toBeNull()
      type("trade-shares", "0.00000001")
      type("trade-price", "")

      await waitFor(() =>
        expect(screen.getByTestId("trade-confirm")).toBeEnabled(),
      )
      expect(api.tradeManualPosition).toHaveBeenLastCalledWith({
        entity_id: "entity-1",
        product_type: ProductType.CRYPTO,
        entry_id: "coin-1",
        kind: "REWARD",
        date: localDay(),
        shares: 0.00000001,
        price: 0,
        preview: true,
      })
      fireEvent.click(screen.getByTestId("trade-confirm"))
      await waitFor(() => expect(onTraded).toHaveBeenCalled())
    })

    it("does not show a gain it cannot work out", async () => {
      answer({ kind: "SELL", initial_investment: null, proceeds: 3.9 })
      renderDialog("SELL", coin)

      type("trade-shares", "500000")

      expect(await screen.findByTestId("trade-no-cost")).toHaveTextContent(
        "You get €3.90. Without knowing what it cost, the gain cannot be worked out.",
      )
      expect(screen.queryByTestId("trade-gain")).toBeNull()
    })
  })

  it("offers units received without paying only for coins", () => {
    renderDialog("BUY")

    expect(screen.queryByTestId("trade-kind-reward")).toBeNull()
  })
})
