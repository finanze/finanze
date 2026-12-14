import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { DeleteDepositDialog } from "@/components/manual/DeleteDepositDialog"

const api = vi.hoisted(() => ({ getManualDepositTransactions: vi.fn() }))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))

const strings = en.management.manualPositions.deposits.delete

const renderDialog = (canSettle = true) => {
  const props = { onClose: vi.fn(), onSettle: vi.fn(), onDelete: vi.fn() }
  render(
    <DeleteDepositDialog
      target={{
        entityId: "entity-1",
        entryId: "deposit-1",
        name: "One year deposit",
        canSettle,
      }}
      {...props}
    />,
  )
  return props
}

describe("DeleteDepositDialog", () => {
  beforeEach(() => {
    api.getManualDepositTransactions.mockResolvedValue({
      transactions: [{ id: "tx-1", type: "INVESTMENT" }],
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("sends a matured deposit to settlement", () => {
    const { onSettle, onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-deposit-matured"))

    expect(onSettle).toHaveBeenCalled()
    expect(onDelete).not.toHaveBeenCalled()
  })

  it("deletes a mistake with its transactions by default", async () => {
    const { onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-deposit-mistake"))
    expect(
      await screen.findByText(strings.deleteTransactionsSingle),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("delete-deposit-confirm"))

    expect(onDelete).toHaveBeenCalledWith(true)
  })

  it("warns before keeping the transactions of a mistake", async () => {
    const { onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-deposit-mistake"))
    fireEvent.click(await screen.findByTestId("delete-deposit-transactions"))

    expect(
      screen.getByText(strings.keepTransactionsWarning),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("delete-deposit-confirm"))
    expect(onDelete).toHaveBeenCalledWith(false)
  })

  it("does not offer to keep transactions a deposit does not have", async () => {
    api.getManualDepositTransactions.mockResolvedValue({ transactions: [] })
    const { onDelete } = renderDialog()

    fireEvent.click(screen.getByTestId("delete-deposit-mistake"))
    await waitFor(() =>
      expect(screen.getByTestId("delete-deposit-confirm")).toBeEnabled(),
    )

    expect(screen.queryByTestId("delete-deposit-transactions")).toBeNull()
    fireEvent.click(screen.getByTestId("delete-deposit-confirm"))
    expect(onDelete).toHaveBeenCalledWith(false)
  })

  it("asks to save pending changes before settling", () => {
    renderDialog(false)

    expect(screen.getByTestId("delete-deposit-matured")).toBeDisabled()
    expect(screen.getByText(strings.saveChangesFirst)).toBeInTheDocument()
  })
})
