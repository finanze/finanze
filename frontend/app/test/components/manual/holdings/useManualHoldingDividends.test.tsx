import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { FindAllDividendsButton } from "@/components/manual/holdings/FindAllDividendsButton"
import {
  useManualHoldingActions,
  type HoldingDraftLike,
} from "@/components/manual/holdings/useManualHoldingActions"
import { DataSource } from "@/types"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({
  applyManualSplit: vi.fn(),
  completeManualHistory: vi.fn(),
  findManualDividends: vi.fn(),
  findManualSplits: vi.fn(),
  getInstrumentPrice: vi.fn(),
  getManualHoldingLots: vi.fn(),
  getManualHoldingTransactions: vi.fn(),
  recordManualDividends: vi.fn(),
}))
const state = vi.hoisted(() => ({
  manual: {
    isEditMode: false,
    isQuickMode: true,
    hasLocalChanges: false,
    removeByOriginalId: vi.fn(),
  },
  positionsData: null as unknown,
  refreshEntity: vi.fn(),
  showToast: vi.fn(),
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    showToast: state.showToast,
    settings: { general: {} },
  }),
}))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({
    positionsData: state.positionsData,
    refreshEntity: state.refreshEntity,
  }),
}))
vi.mock("@/components/manual/ManualPositionsManager", () => ({
  useManualPositions: () => state.manual,
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const draft = (overrides: Partial<HoldingDraftLike> = {}) => ({
  originalId: "entry-1",
  entityId: "entity-1",
  entityName: "My broker",
  name: "Big Bank",
  isin: "ES01",
  currency: "EUR",
  shares: 100,
  ...overrides,
})

const found = (overrides = {}) => ({
  status: "DONE",
  suggestions: [
    {
      ex_date: "2025-04-10",
      date: "2025-04-24",
      pay_date_known: true,
      shares: 100,
      certainty: "KNOWN",
      per_share: 0.25,
      per_share_currency: "EUR",
      amount: 25,
      price: 0.25,
      currency: "EUR",
      discarded: false,
      withholding: [],
    },
  ],
  already_recorded: 0,
  unknown_shares: 0,
  first_recorded: "2025-03-01",
  searched_since: "2025-03-01",
  retention_rate: null,
  retention_as_estimated: false,
  source: "extraetf",
  symbol: null,
  ...overrides,
})

const onEntryMoved = vi.fn()

function Page({ drafts }: { drafts: (HoldingDraftLike | null)[] }) {
  const holdings = useManualHoldingActions(
    ProductType.STOCK_ETF,
    undefined,
    onEntryMoved,
  )
  return (
    <>
      <FindAllDividendsButton drafts={drafts} holdings={holdings} />
      {holdings.dialogs}
    </>
  )
}

const renderPage = (drafts: (HoldingDraftLike | null)[]) =>
  render(
    <MemoryRouter>
      <Page drafts={drafts} />
    </MemoryRouter>,
  )

describe("the dividends of the holdings of a page", () => {
  beforeEach(() => {
    state.positionsData = null
    state.manual.isEditMode = false
    state.manual.isQuickMode = true
    state.manual.hasLocalChanges = false
    api.getManualHoldingTransactions.mockResolvedValue({ holdings: [] })
    api.findManualDividends.mockResolvedValue(found())
    api.findManualSplits.mockResolvedValue({ suggestions: [] })
    api.getInstrumentPrice.mockResolvedValue({ suggestion: null })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("shows the logo of who issues an ETF", async () => {
    renderPage([draft({ type: "ETF", issuer: "Vanguard" })])
    fireEvent.click(screen.getByTestId("find-all-dividends"))

    const dialog = await screen.findByTestId("dividends-dialog")
    expect(dialog.querySelector("img")).toHaveAttribute(
      "src",
      "icons/issuers/vanguard.png",
    )
  })

  it("looks for those of the saved ones and refreshes their entities", async () => {
    api.recordManualDividends.mockResolvedValue({
      transactions: { created: ["tx"], updated: [], deleted: [] },
    })
    renderPage([
      draft(),
      draft({ originalId: "entry-2", isin: "ES02", entityId: "entity-2" }),
      draft({ originalId: "entry-3", isin: "ES03" }),
      draft({ originalId: undefined }),
      null,
    ])

    fireEvent.click(screen.getByTestId("find-all-dividends"))
    await waitFor(() =>
      expect(screen.getByTestId("dividends-confirm")).toBeEnabled(),
    )
    expect(
      api.findManualDividends.mock.calls.map(([, , entryId]) => entryId),
    ).toEqual(["entry-1", "entry-2", "entry-3"])
    fireEvent.click(screen.getByTestId("dividends-confirm"))

    await waitFor(() => expect(state.showToast).toHaveBeenCalledOnce())
    expect(state.refreshEntity.mock.calls).toEqual([["entity-1"], ["entity-2"]])
    await waitFor(() =>
      expect(screen.queryByTestId("dividends-dialog")).toBeNull(),
    )
  })

  it("is not offered without any, nor over unsaved changes", () => {
    renderPage([null, draft({ originalId: undefined })])
    expect(screen.queryByTestId("find-all-dividends")).toBeNull()
    cleanup()

    state.manual.isEditMode = true
    state.manual.isQuickMode = false
    state.manual.hasLocalChanges = true
    renderPage([draft()])
    expect(screen.getByTestId("find-all-dividends")).toBeDisabled()
  })

  it("looks again for one whose history is completed on the way", async () => {
    api.findManualDividends.mockResolvedValueOnce(
      found({ suggestions: [], unknown_shares: 2 }),
    )
    api.getManualHoldingLots.mockResolvedValue({
      shares: 100,
      explained_shares: 0,
      purchase_windows: [{ after: null, until: "2025-03-01", shares: 100 }],
    })
    api.completeManualHistory.mockResolvedValue({
      entry_id: "entry-9",
      entry_ids: { "entry-1": "entry-9" },
      transactions: { created: ["buy"], updated: [], deleted: [] },
    })
    renderPage([draft()])
    fireEvent.click(screen.getByTestId("find-all-dividends"))
    fireEvent.click(await screen.findByTestId("dividends-0-complete-history"))

    for (const [field, value] of [
      ["shares", "100"],
      ["price", "9"],
    ]) {
      const input = await screen.findByTestId(`complete-history-lot-0-${field}`)
      fireEvent.focus(input)
      fireEvent.change(input, { target: { value } })
      fireEvent.blur(input)
    }
    fireEvent.click(screen.getByTestId("complete-history-confirm"))

    expect(
      await screen.findByTestId("dividends-0-2025-04-10"),
    ).toBeInTheDocument()
    expect(onEntryMoved).toHaveBeenCalledWith("entry-1", "entry-9")
    expect(api.findManualDividends.mock.calls.at(-1)?.[2]).toBe("entry-9")
  })

  it("records them on the ids an update of the quotes leaves", async () => {
    const positions = (first: string, second: string) => ({
      positions: {
        "entity-1": [
          {
            source: DataSource.REAL,
            products: {
              [ProductType.STOCK_ETF]: {
                entries: [{ id: "synced", name: "Big Bank", isin: "ES01" }],
              },
            },
          },
          {
            source: DataSource.MANUAL,
            products: {
              [ProductType.STOCK_ETF]: {
                entries: [
                  { id: first, name: "Big Bank", isin: "ES01" },
                  { id: second, name: "Oil", isin: "ES02" },
                ],
              },
            },
          },
        ],
      },
    })
    api.recordManualDividends.mockResolvedValue({
      transactions: { created: ["tx"], updated: [], deleted: [] },
    })
    const drafts = [draft(), draft({ originalId: "entry-2", isin: "ES02" })]
    state.positionsData = positions("entry-1", "entry-2")
    const { rerender } = renderPage(drafts)
    fireEvent.click(screen.getByTestId("find-all-dividends"))
    await waitFor(() =>
      expect(screen.getByTestId("dividends-confirm")).toBeEnabled(),
    )
    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-details"))

    state.positionsData = positions("entry-8", "entry-9")
    rerender(
      <MemoryRouter>
        <Page drafts={drafts} />
      </MemoryRouter>,
    )

    // what was under way stays as it was
    expect(
      screen.getByTestId("dividends-0-2025-04-10-details"),
    ).toHaveAttribute("aria-expanded", "true")
    fireEvent.click(screen.getByTestId("dividends-confirm"))
    await waitFor(() =>
      expect(
        api.recordManualDividends.mock.calls.map(([{ entry_id }]) => entry_id),
      ).toEqual(["entry-8", "entry-9"]),
    )
  })

  it("follows every holding of the entity once a split is applied", async () => {
    api.findManualSplits.mockImplementation(
      async (_entity: string, _type: string, entryId: string) => ({
        suggestions:
          entryId === "entry-1"
            ? [
                {
                  date: "2024-06-10",
                  new: 10,
                  old: 1,
                  shares: 100,
                  shares_after: 1000,
                  market_value: 1210,
                  market_value_after: 12100,
                  currency: "EUR",
                  discarded: false,
                },
              ]
            : [],
      }),
    )
    api.applyManualSplit.mockResolvedValue({
      entry_ids: { "entry-1": "entry-8", "entry-2": "entry-9" },
      transactions: { created: ["split"], updated: [], deleted: [] },
    })
    api.recordManualDividends.mockResolvedValue({
      transactions: { created: ["tx"], updated: [], deleted: [] },
    })
    renderPage([draft(), draft({ originalId: "entry-2", isin: "ES02" })])
    const button = screen.getByTestId("find-all-dividends")
    expect(button).toHaveTextContent("Dividends and splits")
    fireEvent.click(button)
    const apply = await screen.findByTestId("dividends-0-split-apply")
    await waitFor(() => expect(apply).toBeEnabled())

    fireEvent.click(apply)

    expect(
      await screen.findByTestId("dividends-0-2025-04-10"),
    ).toBeInTheDocument()
    expect(state.showToast).toHaveBeenCalledOnce()
    expect(state.refreshEntity).toHaveBeenCalledExactlyOnceWith("entity-1")
    expect(onEntryMoved).toHaveBeenCalledExactlyOnceWith("entry-1", "entry-8")
    expect(api.findManualDividends.mock.calls.at(-1)?.[2]).toBe("entry-8")

    fireEvent.click(screen.getByTestId("dividends-confirm"))
    await waitFor(() =>
      expect(
        api.recordManualDividends.mock.calls.map(([{ entry_id }]) => entry_id),
      ).toEqual(["entry-8", "entry-9"]),
    )
  })
})
