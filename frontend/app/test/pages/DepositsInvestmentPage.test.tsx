import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import DepositsInvestmentPage from "@/pages/DepositsInvestmentPage"
import en from "@/i18n/locales/en.json"
import { DataSource, EntityOrigin, EntityType, type Entity } from "@/types"
import {
  ProductType,
  type Deposit,
  type EntitiesPosition,
  type ProductPositions,
} from "@/types/position"
import type { useManualPositions } from "@/components/manual/ManualPositionsManager"
import { localDay } from "@/components/manual/depositDates"

type ManualState = ReturnType<typeof useManualPositions>

const state = vi.hoisted(() => ({
  positionsData: null as EntitiesPosition | null,
  entities: [] as Entity[],
  manual: null as ManualState | null,
  settings: { general: { defaultCurrency: "EUR", editMode: "STANDARD" } },
  exchangeRates: {},
  showToast: vi.fn(),
  refreshEntity: vi.fn(),
}))

const api = vi.hoisted(() => ({
  getManualDepositTransactions: vi.fn(),
  settleManualDeposit: vi.fn(),
  saveManualPositions: vi.fn(),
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
vi.mock("@/context/GoalsContext", () => ({
  useGoals: () => ({
    goals: [],
    loaded: true,
    ensureLoaded: vi.fn(),
    saveGoal: vi.fn(),
    removeGoal: vi.fn(),
    getProgress: () => undefined,
    getAssetProgress: () => [],
    getCategoryValue: () => 0,
    getAssetValue: () => null,
  }),
}))
vi.mock("@/components/manual/ManualPositionsManager", () => ({
  ManualPositionsManager: ({ children }: { children: ReactNode }) => (
    <>{children}</>
  ),
  ManualPositionsControls: () => null,
  ManualPositionsEditBanner: () => null,
  useManualPositions: () => state.manual,
}))
vi.mock("@/components/InvestmentEvolutionTimeline", () => ({
  InvestmentEvolutionTimeline: () => null,
}))
vi.mock("@/components/InvestmentDistributionChart", () => ({
  InvestmentDistributionChart: () => null,
}))
vi.mock("@/components/ui/PinAssetButton", () => ({
  PinAssetButton: () => null,
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const manualState = (overrides: Partial<ManualState> = {}): ManualState =>
  ({
    asset: "deposits",
    drafts: [],
    isEditMode: false,
    isQuickMode: false,
    hasLocalChanges: false,
    isSaving: false,
    manualEntities: state.entities,
    translate: (path: string) => path,
    beginCreate: vi.fn(),
    editByOriginalId: vi.fn(),
    editByLocalId: vi.fn(),
    deleteByOriginalId: vi.fn(),
    deleteByLocalId: vi.fn(),
    removeByOriginalId: vi.fn(),
    enterEditMode: vi.fn(),
    isEntryDeleted: () => false,
    isDraftDirty: () => false,
    ...overrides,
  }) as unknown as ManualState

const deposit = (overrides: Partial<Deposit>): Deposit => ({
  id: "deposit",
  name: "Deposit",
  amount: 5000,
  currency: "EUR",
  expected_interests: 24.66,
  interest_rate: 0.02,
  creation: "2025-01-01T00:00:00",
  maturity: "2025-04-01",
  source: DataSource.MANUAL,
  ...overrides,
})

const nextYear = () => {
  const date = new Date()
  date.setFullYear(date.getFullYear() + 1)
  return localDay(date)
}

const position = (entity: Entity, source: DataSource, entries: Deposit[]) => ({
  id: `position-${entity.id}`,
  entity,
  date: "2026-01-01",
  source,
  products: { [ProductType.DEPOSIT]: { entries } } as ProductPositions,
})

const card = (name: string) =>
  screen.getByRole("heading", { name }).closest(".border-l-4") as HTMLElement

const header = (name: string) =>
  screen
    .getByRole("heading", { name })
    .closest('[role="button"]') as HTMLElement

const expand = (name: string) => {
  const header = screen
    .getByRole("heading", { name })
    .closest('[role="button"]') as HTMLElement
  fireEvent.click(header)
  return card(name)
}

describe("DepositsInvestmentPage manual deposits", () => {
  beforeEach(() => {
    const manualEntity = {
      id: "manual-bank",
      name: "My bank",
      type: EntityType.FINANCIAL_INSTITUTION,
      origin: EntityOrigin.MANUAL,
    } as Entity
    const realEntity = {
      id: "real-bank",
      name: "Connected bank",
      type: EntityType.FINANCIAL_INSTITUTION,
      origin: EntityOrigin.NATIVE,
    } as Entity
    state.entities = [manualEntity, realEntity]
    state.positionsData = {
      positions: {
        [manualEntity.id]: [
          position(manualEntity, DataSource.MANUAL, [
            deposit({ id: "matured-1", name: "Matured deposit" }),
            deposit({
              id: "running-1",
              name: "Running deposit",
              maturity: nextYear(),
            }),
          ]),
        ],
        [realEntity.id]: [
          position(realEntity, DataSource.REAL, [
            deposit({
              id: "real-1",
              name: "Reported deposit",
              source: DataSource.REAL,
            }),
          ]),
        ],
      },
    }
    state.manual = manualState()
    api.getManualDepositTransactions.mockResolvedValue({
      transactions: [{ id: "tx-1", type: "INVESTMENT" }],
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  const renderPage = () =>
    render(
      <MemoryRouter>
        <DepositsInvestmentPage />
      </MemoryRouter>,
    )

  it("marks a matured deposit and settles it in one tap", async () => {
    renderPage()

    const matured = card("Matured deposit")
    expect(
      within(matured).getByTestId("deposit-matured-badge"),
    ).toHaveTextContent(en.management.manualPositions.deposits.matured)
    fireEvent.click(within(matured).getByTestId("deposit-settle-matured"))

    expect(
      await screen.findByTestId("settle-deposit-dialog"),
    ).toBeInTheDocument()
    expect(api.getManualDepositTransactions).toHaveBeenCalledWith(
      "manual-bank",
      "matured-1",
    )
    expect(header("Matured deposit")).toHaveAttribute("aria-expanded", "false")
  })

  it("does not expand the card when a press on Settle ends off the button", () => {
    renderPage()

    const settleButton = within(card("Matured deposit")).getByTestId(
      "deposit-settle-matured",
    )
    fireEvent.pointerDown(settleButton)
    // the card moved under the pointer, so the click lands on the header
    fireEvent.click(header("Matured deposit"))

    expect(header("Matured deposit")).toHaveAttribute("aria-expanded", "false")
    fireEvent.click(header("Matured deposit"))
    expect(header("Matured deposit")).toHaveAttribute("aria-expanded", "true")
  })

  it("keeps the settle action quiet before maturity", () => {
    renderPage()

    const running = card("Running deposit")
    expect(within(running).queryByTestId("deposit-matured-badge")).toBeNull()
    expect(within(running).queryByTestId("deposit-settle-matured")).toBeNull()
    expect(
      within(expand("Running deposit")).getByTestId("deposit-settle"),
    ).toBeEnabled()
  })

  it("offers nothing to settle on reported deposits", () => {
    renderPage()

    const reported = expand("Reported deposit")
    expect(within(reported).queryByTestId("deposit-matured-badge")).toBeNull()
    expect(within(reported).queryByTestId("deposit-settle")).toBeNull()
  })

  it("removes a deposit added by mistake with its transactions", async () => {
    renderPage()

    const running = expand("Running deposit")
    fireEvent.click(
      within(running).getByRole("button", { name: en.common.delete }),
    )
    fireEvent.click(await screen.findByTestId("delete-deposit-mistake"))
    await screen.findByTestId("delete-deposit-transactions")
    fireEvent.click(screen.getByTestId("delete-deposit-confirm"))

    expect(state.manual?.removeByOriginalId).toHaveBeenCalledWith("running-1", {
      discardTransactions: true,
      addedByMistake: true,
    })
  })

  it("routes a matured deletion to the settlement", async () => {
    renderPage()

    const running = expand("Running deposit")
    fireEvent.click(
      within(running).getByRole("button", { name: en.common.delete }),
    )
    fireEvent.click(await screen.findByTestId("delete-deposit-matured"))

    expect(
      await screen.findByTestId("settle-deposit-dialog"),
    ).toBeInTheDocument()
    expect(state.manual?.removeByOriginalId).not.toHaveBeenCalled()
  })

  it("asks to save pending edits before settling", () => {
    state.manual = manualState({ isEditMode: true, hasLocalChanges: true })
    renderPage()

    expect(
      within(card("Matured deposit")).getByTestId("deposit-settle-matured"),
    ).toBeDisabled()
  })
})
