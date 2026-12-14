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
import { DeleteHoldingDialog } from "@/components/manual/holdings/DeleteHoldingDialog"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({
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

const target = {
  entityId: "entity-1",
  entityName: "My broker",
  productType: ProductType.FUND as const,
  entryId: "entry-1",
  name: "Global Fund",
  currency: "EUR",
  shares: 100,
  marketValue: 6000,
  initialInvestment: 5000,
}

const renderDialog = (canSell = true) => {
  const handlers = { onClose: vi.fn(), onSold: vi.fn(), onDelete: vi.fn() }
  render(
    <DeleteHoldingDialog target={target} canSell={canSell} {...handlers} />,
  )
  return handlers
}

describe("DeleteHoldingDialog", () => {
  beforeEach(() => {
    api.getManualHoldingLots.mockResolvedValue({
      transaction_ids: ["tx-1", "tx-2"],
    })
    api.tradeManualPosition.mockResolvedValue({
      kind: "SELL",
      shares: 0,
      initial_investment: 0,
      average_buy_price: null,
      market_value: 0,
      closes_position: true,
      realized_gain: 1000,
      cost_sold: 5000,
      proceeds: 6000,
      entry_id: null,
      transactions: { created: ["tx-3"], updated: [], deleted: [] },
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("records the sale of every share with its gain", async () => {
    const { onSold, onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-holding-sold"))

    expect(screen.getByTestId("delete-holding-price")).toHaveValue("60")
    expect(await screen.findByTestId("delete-holding-gain")).toHaveTextContent(
      "€1,000.00",
    )
    expect(api.tradeManualPosition.mock.lastCall?.[0]).toMatchObject({
      kind: "SELL",
      shares: 100,
      price: 60,
      product_type: ProductType.FUND,
      preview: true,
    })
    fireEvent.click(screen.getByTestId("delete-holding-confirm-sale"))

    await waitFor(() => expect(onSold).toHaveBeenCalled())
    expect(api.tradeManualPosition.mock.lastCall?.[0].preview).toBe(false)
    expect(onDelete).not.toHaveBeenCalled()
  })

  it("deletes a holding added by mistake with its transactions by default", async () => {
    const { onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-holding-mistake"))
    const toggle = await screen.findByTestId("delete-holding-transactions")
    expect(toggle).toHaveAttribute("aria-checked", "true")
    expect(
      screen.getByText("Also delete its 2 transactions"),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("delete-holding-confirm"))

    expect(onDelete).toHaveBeenCalledWith(true)
  })

  it("can keep the transactions, with a warning", async () => {
    const { onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-holding-mistake"))
    fireEvent.click(await screen.findByTestId("delete-holding-transactions"))

    expect(
      screen.getByText(
        en.management.manualPositions.holdings.delete.keepTransactionsWarning,
      ),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("delete-holding-confirm"))
    expect(onDelete).toHaveBeenCalledWith(false)
  })

  it("asks to save pending edits before a sale", () => {
    renderDialog(false)

    expect(screen.getByTestId("delete-holding-sold")).toBeDisabled()
    expect(
      screen.getByText(
        en.management.manualPositions.holdings.delete.saveChangesFirst,
      ),
    ).toBeInTheDocument()
  })
})
