import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { useManualPositions } from "@/components/manual/ManualPositionsManager"
import en from "@/i18n/locales/en.json"
import AlternativesInvestmentPage from "@/pages/AlternativesInvestmentPage"
import { DataSource, EntityOrigin, EntityType, type Entity } from "@/types"
import type { AlternativeEntry } from "@/types/historic"
import {
  AlternativeCategory,
  AlternativeState,
  AlternativeStructure,
  AlternativeValueSource,
  ProductType,
  type AlternativeDetail,
  type EntitiesPosition,
  type ProductPositions,
} from "@/types/position"

type ManualState = ReturnType<typeof useManualPositions>

const state = vi.hoisted(() => ({
  positionsData: null as EntitiesPosition | null,
  entities: [] as Entity[],
  settings: { general: { defaultCurrency: "EUR", editMode: "STANDARD" } },
  exchangeRates: {},
  showToast: vi.fn(),
  refreshEntity: vi.fn(),
}))

const api = vi.hoisted(() => ({
  getHistoric: vi.fn(),
  saveAlternativeValuation: vi.fn(),
  deleteAlternativeValuation: vi.fn(),
  settleManualInvestment: vi.fn(),
  partialAmortizeManualInvestment: vi.fn(),
  unsettleManualInvestment: vi.fn(),
  deleteHistoricEntry: vi.fn(),
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/hooks/useEntityImages", () => ({ useEntityImages: () => ({}) }))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({
    positionsData: state.positionsData,
    isLoading: false,
    refreshEntity: state.refreshEntity,
  }),
}))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => state }))
vi.mock("@/components/goals/CategoryGoalButton", () => ({
  CategoryGoalButton: () => null,
}))
vi.mock("@/components/manual/ManualPositionsManager", () => ({
  ManualPositionsManager: ({ children }: { children: ReactNode }) => (
    <>{children}</>
  ),
  ManualPositionsControls: () => null,
  ManualPositionsEditBanner: () => null,
  useManualPositions: () =>
    ({
      drafts: [],
      enterEditMode: vi.fn(),
      editByOriginalId: vi.fn(),
      editByLocalId: vi.fn(),
      deleteByOriginalId: vi.fn(),
      deleteByLocalId: vi.fn(),
      isEntryDeleted: () => false,
      isDraftDirty: () => false,
    }) as unknown as ManualState,
}))
vi.mock("@/components/InvestmentEvolutionTimeline", () => ({
  InvestmentEvolutionTimeline: () => null,
}))
vi.mock("@/components/InvestmentDistributionChart", () => ({
  InvestmentDistributionChart: ({
    data,
    centerContent,
  }: {
    data: { name: string; value: number }[]
    centerContent: { rawValue: number }
  }) => (
    <div data-testid="chart">
      {centerContent.rawValue} |{" "}
      {data.map(slice => `${slice.name}=${slice.value}`).join(" ")}
    </div>
  ),
}))
vi.mock("@/components/ui/PinAssetButton", () => ({
  PinAssetButton: () => null,
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const copy = en.alternatives

const manualHub = {
  id: "manual-hub",
  name: "My club",
  type: EntityType.FINANCIAL_INSTITUTION,
  origin: EntityOrigin.MANUAL,
} as Entity
const platform = {
  id: "platform",
  name: "Platform",
  type: EntityType.FINANCIAL_INSTITUTION,
  origin: EntityOrigin.NATIVE,
} as Entity

const stake = (
  overrides: Partial<AlternativeDetail> = {},
): AlternativeDetail => ({
  id: "stake-1",
  key: "key-1",
  name: "Solar Startup",
  structure: AlternativeStructure.EQUITY,
  category: AlternativeCategory.STARTUP,
  amount: 1000,
  pending_amount: 1000,
  market_value: 2500,
  value_source: AlternativeValueSource.VALUATION,
  value_date: "2026-02-01",
  currency: "EUR",
  start: "2025-01-10",
  state: AlternativeState.ACTIVE,
  valuations: [
    {
      id: "valuation-1",
      entity_id: "manual-hub",
      asset_key: "key-1",
      date: "2026-02-01",
      value: 2500,
      pending_amount: 1000,
      note: "Second round",
    },
  ],
  source: DataSource.MANUAL,
  ...overrides,
})

const loan = (overrides: Partial<AlternativeDetail> = {}): AlternativeDetail =>
  stake({
    id: "loan-1",
    key: "key-2",
    name: "Film Loan",
    structure: AlternativeStructure.LENDING,
    category: AlternativeCategory.AUDIOVISUAL,
    amount: 500,
    pending_amount: 500,
    market_value: 500,
    value_source: AlternativeValueSource.COST,
    value_date: null,
    interest_rate: 0.09,
    maturity: "2027-06-01",
    profitability: 0.15,
    valuations: [],
    ...overrides,
  })

const position = (
  entity: Entity,
  source: DataSource,
  entries: AlternativeDetail[],
) => ({
  id: `position-${entity.id}`,
  entity,
  date: "2026-03-01",
  source,
  products: { [ProductType.ALTERNATIVE]: { entries } } as ProductPositions,
})

const record = (overrides: Partial<AlternativeEntry>): AlternativeEntry =>
  ({
    id: "record-1",
    name: "Old Startup",
    product_type: ProductType.ALTERNATIVE,
    entity: { id: "manual-hub", name: "My club" },
    structure: AlternativeStructure.EQUITY,
    category: AlternativeCategory.STARTUP,
    currency: "EUR",
    invested: 400,
    last_invest_date: "2023-01-10",
    effective_maturity: null,
    related_txs: [],
    source: DataSource.MANUAL,
    ...overrides,
  }) as unknown as AlternativeEntry

const renderPage = () =>
  render(
    <MemoryRouter>
      <AlternativesInvestmentPage />
    </MemoryRouter>,
  )

const card = (name: string) =>
  screen.getByRole("heading", { name }).closest(".border-l-4") as HTMLElement
const expand = (name: string) => {
  fireEvent.click(
    screen
      .getByRole("heading", { name })
      .closest('[role="button"]') as HTMLElement,
  )
  return card(name)
}

// the card behind has buttons with the same names
const confirm = (message: string, name: string) =>
  fireEvent.click(
    within(
      screen.getByText(message).closest(".fixed") as HTMLElement,
    ).getByRole("button", { name }),
  )
const confirmDeletion = () =>
  confirm(copy.deleteValuation.message, en.common.delete)

const showHistory = (entries: AlternativeEntry[]) =>
  api.getHistoric.mockResolvedValue({ entries })

describe("AlternativesInvestmentPage", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    Element.prototype.scrollIntoView = vi.fn()
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        observe() {}
        disconnect() {}
      },
    )
    state.entities = [manualHub, platform]
    state.positionsData = {
      positions: {
        "manual-hub": [
          position(manualHub, DataSource.MANUAL, [stake(), loan()]),
        ],
      },
    }
    showHistory([])
    api.deleteAlternativeValuation.mockResolvedValue(undefined)
    api.unsettleManualInvestment.mockResolvedValue(undefined)
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it("tells stakes from loans and filters by them", () => {
    renderPage()

    expect(
      within(screen.getByTestId("alternative-stakes")).getByText(
        "Solar Startup",
      ),
    ).toBeInTheDocument()
    expect(
      within(screen.getByTestId("alternative-loans")).getByText("Film Loan"),
    ).toBeInTheDocument()
    expect(screen.getByTestId("chart")).toHaveTextContent(
      "3000 | Startups=2500 Film & media=500",
    )

    fireEvent.click(screen.getByRole("button", { name: copy.loans }))

    expect(screen.queryByTestId("alternative-stakes")).not.toBeInTheDocument()
    expect(screen.getByTestId("chart")).toHaveTextContent("500 |")
  })

  it("only tells the state of the ones that are not simply in progress", () => {
    state.positionsData = {
      positions: {
        "manual-hub": [
          position(manualHub, DataSource.MANUAL, [
            stake(),
            loan({ state: AlternativeState.DISPUTE }),
          ]),
        ],
      },
    }
    renderPage()

    expect(screen.queryByText(copy.states.ACTIVE)).not.toBeInTheDocument()
    expect(card("Film Loan")).toHaveTextContent(copy.states.DISPUTE)
  })

  it("shows the categories named by the user", () => {
    state.positionsData = {
      positions: {
        "manual-hub": [
          position(manualHub, DataSource.MANUAL, [
            stake({ category: "Farm land" }),
            loan(),
          ]),
        ],
      },
    }
    renderPage()

    expect(card("Solar Startup")).toHaveTextContent("Farm land")
    expect(card("Solar Startup").style.borderLeftColor).not.toBe(
      card("Film Loan").style.borderLeftColor,
    )
    expect(screen.getByTestId("chart")).toHaveTextContent(
      "3000 | Farm land=2500 Film & media=500",
    )
  })

  it("counts what a loan already paid back", async () => {
    showHistory([
      record({
        id: "ongoing",
        name: "Film Loan",
        structure: AlternativeStructure.LENDING,
        manual_key: "alternative:key-2",
        invested: 500,
        returned: 30,
        interests: 30,
        net_return: 25,
        related_txs: [
          {
            id: "tx-1",
            type: "INTEREST",
            date: "2026-01-15",
            amount: 30,
          },
        ],
      } as unknown as Partial<AlternativeEntry>),
    ])
    renderPage()

    await waitFor(() =>
      expect(card("Film Loan")).toHaveTextContent("€25.00 collected"),
    )
    const details = expand("Film Loan")
    expect(within(details).getByText(copy.payments)).toBeInTheDocument()
    expect(
      within(details).getByRole("button", { name: copy.actions.recordPayment }),
    ).toBeInTheDocument()
    expect(
      within(details).queryByRole("button", {
        name: copy.actions.updateValue,
      }),
    ).not.toBeInTheDocument()

    fireEvent.click(
      within(details).getByRole("button", {
        name: en.management.manualPositions.actions.settle,
      }),
    )
    expect(screen.getByText("Estimated interests: €45.00")).toBeInTheDocument()
  })

  it("lists what was put in when it was more than once", async () => {
    const purchase = (id: string, date: string, amount: number) => ({
      id,
      type: "INVESTMENT",
      currency: "EUR",
      date,
      amount,
    })
    const ongoing = {
      id: "ongoing",
      name: "Film Loan",
      structure: AlternativeStructure.LENDING,
      manual_key: "alternative:key-2",
      invested: 500,
      related_txs: [
        purchase("tx-1", "2026-01-15", 300),
        purchase("tx-2", "2026-02-15", 200),
      ],
    }
    showHistory([record(ongoing as unknown as Partial<AlternativeEntry>)])
    renderPage()

    const details = expand("Film Loan")
    expect(
      await within(details).findByText(copy.contributions),
    ).toBeInTheDocument()
    expect(within(details).getByText("€300.00")).toBeInTheDocument()
    expect(within(details).getByText("€200.00")).toBeInTheDocument()
    expect(
      within(expand("Solar Startup")).queryByText(copy.contributions),
    ).not.toBeInTheDocument()
  })

  it("reads the records again when the positions change", async () => {
    const { rerender } = renderPage()
    await waitFor(() => expect(api.getHistoric).toHaveBeenCalled())
    api.getHistoric.mockClear()
    const changed = [stake({ amount: 1200, pending_amount: 1200 })]

    state.positionsData = {
      positions: {
        "manual-hub": [position(manualHub, DataSource.MANUAL, changed)],
      },
    }
    rerender(
      <MemoryRouter>
        <AlternativesInvestmentPage />
      </MemoryRouter>,
    )

    await waitFor(() => expect(api.getHistoric).toHaveBeenCalledTimes(1))
  })

  it("only lets the value of a synced stake be changed", () => {
    state.positionsData = {
      positions: {
        platform: [
          position(platform, DataSource.REAL, [
            stake({ source: DataSource.REAL, state: AlternativeState.SOLD }),
          ]),
        ],
      },
    }
    renderPage()

    const details = expand("Solar Startup")
    expect(
      within(details).getByRole("button", { name: copy.actions.updateValue }),
    ).toBeInTheDocument()
    expect(
      within(details).queryByRole("button", { name: copy.actions.sell }),
    ).not.toBeInTheDocument()
    expect(
      within(details).queryByRole("button", { name: copy.actions.lose }),
    ).not.toBeInTheDocument()
    expect(details).toHaveTextContent("Platform reports it as sold")
  })

  it("keeps the page when what was paid back cannot be read", async () => {
    api.getHistoric.mockRejectedValue(new Error("offline"))
    renderPage()

    await waitFor(() => expect(console.error).toHaveBeenCalled())
    expect(card("Film Loan")).toHaveTextContent(copy.nothingCollected)
  })

  it("deletes a valuation after asking", async () => {
    renderPage()

    fireEvent.click(
      within(expand("Solar Startup")).getByRole("button", {
        name: copy.deleteValuation.action,
      }),
    )
    expect(api.deleteAlternativeValuation).not.toHaveBeenCalled()
    confirmDeletion()

    await waitFor(() =>
      expect(state.refreshEntity).toHaveBeenCalledWith("manual-hub"),
    )
    expect(api.deleteAlternativeValuation).toHaveBeenCalledWith("valuation-1")
  })

  it("tells when a valuation cannot be deleted", async () => {
    api.deleteAlternativeValuation.mockRejectedValue(new Error("offline"))
    renderPage()

    fireEvent.click(
      within(expand("Solar Startup")).getByRole("button", {
        name: copy.deleteValuation.action,
      }),
    )
    confirmDeletion()

    await waitFor(() =>
      expect(state.showToast).toHaveBeenCalledWith(
        copy.deleteValuation.error,
        "error",
      ),
    )
    expect(state.refreshEntity).not.toHaveBeenCalled()
    expect(screen.getByText(copy.deleteValuation.message)).toBeInTheDocument()
  })

  it("shows how the finished ones ended and undoes one", async () => {
    showHistory([
      record({
        id: "sold",
        state: "COMPLETED",
        effective_maturity: "2025-05-01",
        returned: 1000,
        net_return: 1000,
      }),
      record({
        id: "lost",
        name: "Closed Startup",
        state: "DEFAULTED",
        effective_maturity: "2025-06-01",
      }),
    ])
    renderPage()

    fireEvent.click(
      screen.getByRole("button", {
        name: en.investments.historicSection.showToggle,
      }),
    )
    await screen.findByText("Old Startup")
    expect(card("Old Startup")).toHaveTextContent(copy.states.SOLD)
    expect(card("Closed Startup")).toHaveTextContent(copy.states.FAILED)
    expect(card("Closed Startup")).toHaveTextContent("-€400.00")

    const unsettle = en.management.manualPositions
    fireEvent.click(
      within(expand("Old Startup")).getByRole("button", {
        name: unsettle.actions.unsettle,
      }),
    )
    confirm(unsettle.unsettle.message, unsettle.unsettle.confirm)

    await waitFor(() =>
      expect(state.refreshEntity).toHaveBeenCalledWith("manual-hub"),
    )
    expect(api.unsettleManualInvestment).toHaveBeenCalledWith("sold")
  })

  it("says there is nothing yet", () => {
    state.positionsData = { positions: {} }
    renderPage()

    expect(
      screen.getByText(en.investments.noInvestmentsRegistered),
    ).toBeInTheDocument()
  })
})
