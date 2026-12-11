import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { CompleteHistoryDialog } from "@/components/manual/holdings/CompleteHistoryDialog"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({
  completeManualHistory: vi.fn(),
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

const target = {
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

const lots = {
  shares: 120,
  cost: 6000,
  explained_shares: 0,
  unexplained_shares: 120,
  unexplained_unit_cost: 50,
  unexplained_cost_estimated: false,
  excess_shares: 0,
  cost_mismatch: false,
  lots: [],
  sales: [],
  transaction_ids: [],
  first_recorded: "2025-03-01",
  trades_after: "2025-03-01",
  purchase_windows: [
    { after: null, until: "2025-03-01", shares: 100 },
    { after: "2025-03-01", until: "2025-03-20", shares: 20 },
  ],
}

const type = (testId: string, value: string) => {
  const input = screen.getByTestId(testId)
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
}

const renderDialog = () => {
  const handlers = { onClose: vi.fn(), onRecorded: vi.fn() }
  render(<CompleteHistoryDialog target={target} {...handlers} />)
  return handlers
}

describe("CompleteHistoryDialog", () => {
  beforeEach(() => {
    api.getManualHoldingLots.mockResolvedValue(lots)
    api.completeManualHistory.mockResolvedValue({
      transactions: { created: ["tx-1"], updated: [], deleted: [] },
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("says in plain words where purchases fit", async () => {
    renderDialog()

    const windows = await screen.findByTestId("complete-history-windows")
    expect(windows).toHaveTextContent(
      "Purchases up to Mar 1, 2025 can explain up to 100 shares.",
    )
    expect(windows).toHaveTextContent(
      "Between Mar 1, 2025 and Mar 20, 2025 the position grew by 20 shares.",
    )
  })

  it("records purchases that fit the windows", async () => {
    const { onRecorded } = renderDialog()
    await screen.findByTestId("complete-history-lot-0")

    type("complete-history-lot-0-shares", "100")
    type("complete-history-lot-0-price", "45")
    fireEvent.click(screen.getByTestId("complete-history-add"))
    // a second purchase inside the later window, picked through the form state
    expect(screen.getByTestId("complete-history-lot-1")).toBeInTheDocument()
    fireEvent.click(
      within(screen.getByTestId("complete-history-lot-1")).getByRole("button", {
        name: en.management.manualPositions.holdings.purchases.remove,
      }),
    )
    fireEvent.click(screen.getByTestId("complete-history-confirm"))

    await waitFor(() => expect(onRecorded).toHaveBeenCalled())
    expect(api.completeManualHistory).toHaveBeenCalledWith({
      entity_id: "entity-1",
      product_type: ProductType.STOCK_ETF,
      entry_id: "entry-1",
      purchases: [{ date: "2025-03-01", shares: 100, price: 45 }],
      update_cost: false,
    })
  })

  it("shows the cost purchases explaining every share would give", async () => {
    api.completeManualHistory.mockImplementation(async request =>
      request.preview
        ? {
            explains_everything: true,
            cost: 4500,
            current_cost: 6000,
            can_update_cost: true,
            transactions: { created: [], updated: [], deleted: [] },
          }
        : { transactions: { created: ["tx-1"], updated: [], deleted: [] } },
    )
    renderDialog()
    await screen.findByTestId("complete-history-lot-0")

    type("complete-history-lot-0-shares", "100")
    type("complete-history-lot-0-price", "45")

    expect(
      await screen.findByText(
        "Also set the invested amount to €4,500.00, what these purchases cost (now €6,000.00)",
      ),
    ).toBeInTheDocument()
    expect(api.completeManualHistory.mock.calls[0][0]).toMatchObject({
      preview: true,
      purchases: [{ date: "2025-03-01", shares: 100, price: 45 }],
    })
    fireEvent.click(screen.getByTestId("complete-history-confirm"))

    await waitFor(() =>
      expect(api.completeManualHistory.mock.lastCall?.[0]).toMatchObject({
        update_cost: true,
      }),
    )
    expect(api.completeManualHistory.mock.lastCall?.[0].preview).toBeUndefined()
  })

  it("does not offer the cost while purchases leave shares unexplained", async () => {
    api.completeManualHistory.mockResolvedValue({
      explains_everything: false,
      cost: 6000,
      current_cost: 6000,
      can_update_cost: false,
      transactions: { created: [], updated: [], deleted: [] },
    })
    renderDialog()
    await screen.findByTestId("complete-history-lot-0")

    type("complete-history-lot-0-shares", "50")
    type("complete-history-lot-0-price", "45")

    await waitFor(() => expect(api.completeManualHistory).toHaveBeenCalled())
    expect(screen.queryByTestId("complete-history-update-cost")).toBeNull()
  })

  it("flags a purchase beyond what the saves leave room for", async () => {
    renderDialog()
    await screen.findByTestId("complete-history-lot-0")

    type("complete-history-lot-0-shares", "110")
    type("complete-history-lot-0-price", "45")

    expect(
      screen.getByText(
        "Purchases up to Mar 1, 2025 can explain at most 100 shares.",
      ),
    ).toBeInTheDocument()
    expect(screen.getByTestId("complete-history-confirm")).toBeDisabled()
  })

  it("shows the backend's reason when it still refuses", async () => {
    api.completeManualHistory.mockRejectedValue({
      data: {
        code: "INVALID_TRADE",
        reason: "OUTSIDE_HISTORY",
        date: "2025-03-01",
        limit: null,
      },
    })
    renderDialog()
    await screen.findByTestId("complete-history-lot-0")
    type("complete-history-lot-0-shares", "10")
    type("complete-history-lot-0-price", "45")

    fireEvent.click(screen.getByTestId("complete-history-confirm"))

    expect(
      await screen.findByTestId("complete-history-error"),
    ).toHaveTextContent("No saved position can show a purchase on Mar 1, 2025.")
  })
})
