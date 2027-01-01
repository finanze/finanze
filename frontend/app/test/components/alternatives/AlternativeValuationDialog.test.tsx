import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AlternativeValuationDialog } from "@/components/alternatives/AlternativeValuationDialog"
import { localDay } from "@/components/manual/depositDates"
import en from "@/i18n/locales/en.json"
import { DataSource } from "@/types"
import {
  AlternativeCategory,
  AlternativeState,
  AlternativeStructure,
} from "@/types/position"
import type { AlternativeHolding } from "@/utils/alternatives"

const api = vi.hoisted(() => ({ saveAlternativeValuation: vi.fn() }))
const showToast = vi.hoisted(() => vi.fn())

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ showToast }),
}))

const copy = en.alternatives.valuation

const stake: AlternativeHolding = {
  id: "stake-1",
  key: "key-1",
  name: "Solar Startup",
  entity: "Hub",
  entityId: "hub",
  entityAccountId: "account-1",
  structure: AlternativeStructure.EQUITY,
  category: AlternativeCategory.STARTUP,
  state: AlternativeState.ACTIVE,
  source: DataSource.REAL,
  currency: "EUR",
  invested: 1000,
  pending: 1000,
  value: 1000,
  collected: 0,
  valued: false,
  valueDate: null,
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

const renderDialog = (overrides: Partial<AlternativeHolding> = {}) => {
  const onClose = vi.fn()
  const onSaved = vi.fn()
  render(
    <AlternativeValuationDialog
      holding={{ ...stake, ...overrides }}
      onClose={onClose}
      onSaved={onSaved}
    />,
  )
  return { onClose, onSaved }
}

const valueInput = () => screen.getByLabelText(copy.value)
const typeValue = (value: string) => {
  fireEvent.change(valueInput(), { target: { value } })
  fireEvent.blur(valueInput())
}
const save = () =>
  fireEvent.click(screen.getByRole("button", { name: en.common.save }))

describe("AlternativeValuationDialog", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    api.saveAlternativeValuation.mockResolvedValue(undefined)
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    vi.restoreAllMocks()
  })

  it("saves the value, the day and the note", async () => {
    const { onClose, onSaved } = renderDialog()

    typeValue("2500")
    expect(screen.getByTestId("valuation-multiple")).toHaveTextContent(
      "€1,000.00 invested.",
    )
    fireEvent.change(screen.getByLabelText(/^Note/), {
      target: { value: " Second round " },
    })
    save()

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.saveAlternativeValuation).toHaveBeenCalledWith({
      entity_id: "hub",
      entity_account_id: "account-1",
      key: "key-1",
      date: localDay(),
      value: 2500,
      note: "Second round",
    })
    expect(onClose).toHaveBeenCalled()
    expect(showToast).toHaveBeenCalledWith(copy.success, "success")
  })

  it("accepts that it is worth nothing", async () => {
    const { onSaved } = renderDialog()

    typeValue("0")
    save()

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.saveAlternativeValuation).toHaveBeenCalledWith(
      expect.objectContaining({ value: 0, note: null }),
    )
  })

  it("only offers the growth of the company, over the capital still in", () => {
    renderDialog({
      pending: 800,
      collected: 300,
      info: { entry_company_value: 2_000_000, company_value: 3_000_000 },
    })

    expect(valueInput()).toHaveValue("1000")
    expect(screen.getByTestId("valuation-multiple")).toHaveTextContent(
      "counting the €300.00 already collected",
    )
    fireEvent.click(screen.getByRole("button", { name: /^Use / }))

    expect(valueInput()).toHaveValue("1200")
    expect(api.saveAlternativeValuation).not.toHaveBeenCalled()
  })

  it("asks for a value before saving", () => {
    const { onSaved } = renderDialog()

    typeValue("")
    save()

    expect(showToast).toHaveBeenCalledWith(copy.invalid, "error", {
      reportable: false,
    })
    expect(api.saveAlternativeValuation).not.toHaveBeenCalled()
    expect(onSaved).not.toHaveBeenCalled()
  })

  it("does not value it before it was bought", () => {
    renderDialog({ start: "2999-01-01" })

    save()

    expect(showToast).toHaveBeenCalledWith(copy.beforePurchase, "error", {
      reportable: false,
    })
    expect(api.saveAlternativeValuation).not.toHaveBeenCalled()
  })

  it("stays open with what was typed when it cannot be saved", async () => {
    api.saveAlternativeValuation.mockRejectedValue(new Error("offline"))
    const { onClose, onSaved } = renderDialog()

    typeValue("2500")
    save()

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith(copy.error, "error"),
    )
    expect(onSaved).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
    expect(valueInput()).toHaveValue("2500")
    expect(screen.getByRole("button", { name: en.common.save })).toBeEnabled()
  })
})
