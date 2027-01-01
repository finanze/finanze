import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { SellStakeDialog } from "@/components/alternatives/SellStakeDialog"
import { localDay } from "@/components/manual/depositDates"
import en from "@/i18n/locales/en.json"
import { DataSource } from "@/types"
import {
  AlternativeCategory,
  AlternativeState,
  AlternativeStructure,
  ProductType,
} from "@/types/position"
import type { AlternativeHolding } from "@/utils/alternatives"

const api = vi.hoisted(() => ({
  settleManualInvestment: vi.fn(),
  partialAmortizeManualInvestment: vi.fn(),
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

const copy = en.alternatives.sale
const lossCopy = en.alternatives.loss

const stake: AlternativeHolding = {
  id: "stake-1",
  key: "key-1",
  name: "Solar Startup",
  entity: "Hub",
  entityId: "hub",
  entityAccountId: null,
  structure: AlternativeStructure.EQUITY,
  category: AlternativeCategory.STARTUP,
  state: AlternativeState.ACTIVE,
  source: DataSource.MANUAL,
  currency: "EUR",
  invested: 1000,
  pending: 1000,
  value: 1500,
  collected: 0,
  valued: true,
  valueDate: "2026-01-01",
  start: "2025-01-10",
  maturity: null,
  interestRate: null,
  expectedProfit: null,
  info: null,
  valuations: [],
  payments: [],
  contributions: [],
  purchaseRecorded: false,
}

const renderDialog = ({
  lost = false,
  ...overrides
}: Partial<AlternativeHolding> & { lost?: boolean } = {}) => {
  const onClose = vi.fn()
  const onSaved = vi.fn()
  render(
    <SellStakeDialog
      holding={{ ...stake, ...overrides }}
      lost={lost}
      onClose={onClose}
      onSaved={onSaved}
    />,
  )
  return { onClose, onSaved }
}

const type = (label: string | RegExp, value: string) => {
  const input = screen.getByLabelText(label)
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
}
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }))

const common = {
  entity_id: "hub",
  entry_id: "stake-1",
  product_type: ProductType.ALTERNATIVE,
}

describe("SellStakeDialog", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    api.settleManualInvestment.mockResolvedValue(undefined)
    api.partialAmortizeManualInvestment.mockResolvedValue(undefined)
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    vi.restoreAllMocks()
  })

  it("closes a stake sold altogether with its fees and taxes", async () => {
    const { onClose, onSaved } = renderDialog()

    type(/Sale amount/, "1800")
    type(en.transactions.fees, "10")
    type(en.transactions.retentions, "20")
    press(copy.confirm)

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.settleManualInvestment).toHaveBeenCalledWith({
      ...common,
      maturity: localDay(),
      proceeds: 1800,
      fees: 10,
      retentions: 20,
      create_investment_tx: true,
    })
    expect(api.partialAmortizeManualInvestment).not.toHaveBeenCalled()
    expect(onClose).toHaveBeenCalled()
  })

  it("works out what is kept of a partial sale", async () => {
    const { onSaved } = renderDialog()

    press(copy.part)
    type(/Sale amount/, "400")
    expect(screen.getByLabelText(copy.remaining)).toHaveValue("1100")
    type(/Sale amount/, "2000")
    expect(screen.getByLabelText(copy.remaining)).toHaveValue("0")
    type(copy.remaining, "900")
    press(copy.confirm)

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.partialAmortizeManualInvestment).toHaveBeenCalledWith({
      ...common,
      amount: 2000,
      date: localDay(),
      remaining_value: 900,
      fees: 0,
      retentions: 0,
      create_investment_tx: true,
    })
    expect(api.settleManualInvestment).not.toHaveBeenCalled()
  })

  it("does not offer to record a purchase that is already recorded", () => {
    renderDialog({ purchaseRecorded: true })

    expect(screen.queryByRole("switch")).not.toBeInTheDocument()
  })

  it("closes a lost stake telling how much is lost", async () => {
    const { onSaved } = renderDialog({ lost: true, collected: 300 })

    expect(screen.getByText(/with a loss of €700.00/)).toBeInTheDocument()
    expect(screen.queryByLabelText(/Sale amount/)).not.toBeInTheDocument()
    press(lossCopy.confirm)

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.settleManualInvestment).toHaveBeenCalledWith({
      ...common,
      maturity: localDay(),
      proceeds: 0,
      create_investment_tx: true,
    })
    expect(showToast).toHaveBeenCalledWith(lossCopy.success, "success")
  })

  it("tells why the day is not possible", async () => {
    api.settleManualInvestment.mockRejectedValue({
      data: {
        code: "INVALID_TRADE",
        reason: "BEFORE_LAST_MOVEMENT",
        date: "2026-03-05",
        limit: null,
      },
    })
    const { onClose } = renderDialog({ lost: true })

    press(lossCopy.confirm)

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith(
        expect.stringMatching(/before its last movement, on .*2026/),
        "error",
        { reportable: false },
      ),
    )
    expect(onClose).not.toHaveBeenCalled()
  })

  it("asks for what was paid instead of closing it as lost", () => {
    renderDialog()

    press(copy.confirm)
    type(/Sale amount/, "0")
    press(copy.confirm)

    expect(showToast).toHaveBeenCalledTimes(2)
    expect(showToast).toHaveBeenCalledWith(copy.invalidAmount, "error", {
      reportable: false,
    })
    expect(api.settleManualInvestment).not.toHaveBeenCalled()
  })

  it.each([
    [false, copy.confirm],
    [true, lossCopy.confirm],
  ])("rejects a day before the purchase (lost: %s)", (lost, confirm) => {
    renderDialog({ lost, start: "2999-01-10" })

    if (!lost) type(/Sale amount/, "1800")
    press(confirm)

    expect(showToast).toHaveBeenCalledWith(
      en.alternatives.valuation.beforePurchase,
      "error",
      { reportable: false },
    )
    expect(api.settleManualInvestment).not.toHaveBeenCalled()
  })

  it("asks for the value of what is kept when it was emptied", () => {
    renderDialog()

    press(copy.part)
    type(/Sale amount/, "400")
    type(copy.remaining, "")
    press(copy.confirm)

    expect(showToast).toHaveBeenCalledWith(copy.invalidRemaining, "error", {
      reportable: false,
    })
    expect(api.partialAmortizeManualInvestment).not.toHaveBeenCalled()
  })

  it.each([
    [false, copy.confirm, copy.error],
    [true, lossCopy.confirm, lossCopy.error],
  ])(
    "stays open when it cannot be saved (lost: %s)",
    async (lost, confirm, message) => {
      api.settleManualInvestment.mockRejectedValue(new Error("offline"))
      const { onClose, onSaved } = renderDialog({ lost })

      if (!lost) type(/Sale amount/, "1800")
      press(confirm)

      await waitFor(() =>
        expect(showToast).toHaveBeenCalledWith(message, "error", {
          reportable: true,
        }),
      )
      expect(onSaved).not.toHaveBeenCalled()
      expect(onClose).not.toHaveBeenCalled()
      expect(screen.getByRole("button", { name: confirm })).toBeEnabled()
    },
  )
})
