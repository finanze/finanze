import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { SettleDepositDialog } from "@/components/manual/SettleDepositDialog"
import { localDay } from "@/components/manual/depositDates"

const api = vi.hoisted(() => ({
  getManualDepositTransactions: vi.fn(),
  settleManualDeposit: vi.fn(),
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
const display = vi.hoisted(() => ({ mode: "NONE" }))
vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: display.mode, setMode: () => {} }),
}))

const target = {
  entityId: "entity-1",
  entryId: "deposit-1",
  name: "One year deposit",
  entityName: "My bank",
  amount: 5000,
  currency: "EUR",
  interestRate: 0.02,
  creation: "2025-01-01T00:00:00",
  maturity: "2025-04-01",
}

const renderDialog = (overrides = {}) => {
  const onClose = vi.fn()
  const onSettled = vi.fn()
  render(
    <SettleDepositDialog
      target={{ ...target, ...overrides }}
      onClose={onClose}
      onSettled={onSettled}
    />,
  )
  return { onClose, onSettled }
}

const settle = en.management.manualPositions.deposits.settle

describe("SettleDepositDialog", () => {
  beforeEach(() => {
    localStorage.clear()
    api.getManualDepositTransactions.mockResolvedValue({ transactions: [] })
    api.settleManualDeposit.mockResolvedValue({
      transactions: {
        created: ["tx-1", "tx-2", "tx-3"],
        updated: [],
        deleted: [],
      },
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    display.mode = "NONE"
  })

  it("hides the amounts of what is received in private mode", async () => {
    display.mode = "PRIVATE"
    renderDialog()
    await screen.findByTestId("settle-deposit-create-investment")

    const net = screen.getByTestId("settle-deposit-net")
    expect(net).toHaveTextContent("€••••")
    expect(net).toHaveTextContent("principal")
    expect(net.textContent).not.toMatch(/\d/)
  })

  it("shows the amounts of what is received outside private mode", () => {
    renderDialog()

    expect(screen.getByTestId("settle-deposit-net")).toHaveTextContent(
      "€5,000.00 principal + €24.66 net interest",
    )
  })

  it("prefills the contractual interest of a matured deposit and settles it", async () => {
    const { onClose, onSettled } = renderDialog()

    expect(screen.getByTestId("settle-deposit-interest")).toHaveValue("24.66")
    expect(screen.getByTestId("settle-deposit-net")).toHaveTextContent(
      "€5,024.66",
    )
    await screen.findByTestId("settle-deposit-create-investment")

    fireEvent.click(screen.getByRole("button", { name: "19%" }))
    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("4.69")
    expect(screen.getByTestId("settle-deposit-net")).toHaveTextContent(
      "€5,019.97",
    )

    fireEvent.click(screen.getByTestId("settle-deposit-confirm"))

    await waitFor(() => expect(onSettled).toHaveBeenCalled())
    expect(api.settleManualDeposit).toHaveBeenCalledWith({
      entity_id: "entity-1",
      entry_id: "deposit-1",
      payout_date: "2025-04-01",
      interests: 24.66,
      retentions: 4.69,
      create_investment_tx: true,
    })
    expect(onSettled).toHaveBeenCalledWith({
      created: ["tx-1", "tx-2", "tx-3"],
      updated: [],
      deleted: [],
    })
    expect(onClose).toHaveBeenCalled()
  })

  it("preselects the withholding applied on the last settlement", async () => {
    const first = renderDialog()
    fireEvent.click(screen.getByTestId("settle-deposit-retention-26"))
    fireEvent.click(screen.getByTestId("settle-deposit-confirm"))
    await waitFor(() => expect(first.onSettled).toHaveBeenCalled())
    cleanup()

    renderDialog({ entryId: "deposit-2" })

    expect(screen.getByTestId("settle-deposit-retention-26")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("6.41")
  })

  it("forgets the withholding once a settlement applies none", async () => {
    localStorage.setItem("manualDeposits.retentionPercent", "19")
    const first = renderDialog()
    fireEvent.click(screen.getByTestId("settle-deposit-retention-19"))
    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("0")
    fireEvent.click(screen.getByTestId("settle-deposit-confirm"))
    await waitFor(() => expect(first.onSettled).toHaveBeenCalled())
    cleanup()

    renderDialog({ entryId: "deposit-2" })

    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("0")
    expect(screen.getByTestId("settle-deposit-retention-19")).toHaveAttribute(
      "aria-pressed",
      "false",
    )
  })

  it("remembers a withholding rate with decimals", () => {
    localStorage.setItem("manualDeposits.retentionPercent", "31.4")
    renderDialog()

    expect(screen.getByTestId("settle-deposit-retention-31.4")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
  })

  it("starts without withholding when the stored preference is not offered", () => {
    localStorage.setItem("manualDeposits.retentionPercent", "21")
    renderDialog()

    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("0")
  })

  it("starts without withholding when the stored preference is unusable", () => {
    localStorage.setItem("manualDeposits.retentionPercent", "not-a-number")
    renderDialog()

    expect(screen.getByTestId("settle-deposit-retention")).toHaveValue("0")
  })

  it("does not offer the investment when the deposit already has it", async () => {
    api.getManualDepositTransactions.mockResolvedValue({
      transactions: [{ id: "tx-0", type: "INVESTMENT" }],
    })
    renderDialog()

    await waitFor(() =>
      expect(api.getManualDepositTransactions).toHaveBeenCalled(),
    )
    expect(
      screen.queryByTestId("settle-deposit-create-investment"),
    ).not.toBeInTheDocument()
    fireEvent.click(screen.getByTestId("settle-deposit-confirm"))

    await waitFor(() => expect(api.settleManualDeposit).toHaveBeenCalled())
    expect(api.settleManualDeposit.mock.calls[0][0].create_investment_tx).toBe(
      false,
    )
  })

  it("defaults to today and flags an early cancellation before maturity", () => {
    const later = new Date()
    later.setDate(later.getDate() + 30)
    renderDialog({ maturity: localDay(later), creation: "2020-01-01T00:00:00" })

    expect(screen.getByText(settle.payoutEarly)).toBeInTheDocument()
  })

  it("lets a manual interest be reset to the contractual one", () => {
    renderDialog()
    const interest = screen.getByTestId("settle-deposit-interest")

    fireEvent.focus(interest)
    fireEvent.change(interest, { target: { value: "20" } })
    fireEvent.blur(interest)
    expect(screen.getByTestId("settle-deposit-net")).toHaveTextContent(
      "€5,020.00",
    )

    fireEvent.click(screen.getByRole("button", { name: settle.interestsReset }))
    expect(screen.getByTestId("settle-deposit-interest")).toHaveValue("24.66")
  })

  it("blocks a withholding above the interest", () => {
    renderDialog()
    const retention = screen.getByTestId("settle-deposit-retention")

    fireEvent.focus(retention)
    fireEvent.change(retention, { target: { value: "30" } })
    fireEvent.blur(retention)

    expect(
      screen.getByText(settle.validation.retentionsAboveInterest),
    ).toBeInTheDocument()
    expect(screen.getByTestId("settle-deposit-confirm")).toBeDisabled()
  })

  it("reports a failed settlement", async () => {
    api.settleManualDeposit.mockRejectedValue(new Error("boom"))
    const { onSettled } = renderDialog()

    fireEvent.click(screen.getByTestId("settle-deposit-confirm"))

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith(settle.error, "error"),
    )
    expect(onSettled).not.toHaveBeenCalled()
  })
})
