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

import type { useManualPositions } from "@/components/manual/ManualPositionsManager"
import en from "@/i18n/locales/en.json"
import AlternativesInvestmentPage from "@/pages/AlternativesInvestmentPage"
import FactoringInvestmentPage from "@/pages/FactoringInvestmentPage"
import RealEstateCFInvestmentPage from "@/pages/RealEstateCFInvestmentPage"
import { DataSource, EntityOrigin, EntityType, type Entity } from "@/types"
import { ProductType, type EntitiesPosition } from "@/types/position"

const state = vi.hoisted(() => ({
  positionsData: null as EntitiesPosition | null,
  entities: [] as Entity[],
  settings: { general: { defaultCurrency: "EUR", editMode: "STANDARD" } },
  exchangeRates: {},
  showToast: vi.fn(),
  refreshEntity: vi.fn(),
}))
const api = vi.hoisted(() => ({ getHistoric: vi.fn() }))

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
    }) as unknown as ReturnType<typeof useManualPositions>,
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

const platform = {
  id: "platform",
  name: "Platform",
  type: EntityType.FINANCIAL_INSTITUTION,
  origin: EntityOrigin.NATIVE,
} as Entity

const holding = (productType: ProductType) =>
  ({
    positions: {
      platform: [
        {
          id: "position",
          entity: platform,
          date: "2026-03-01",
          source: DataSource.REAL,
          products: {
            [productType]: {
              entries: [
                {
                  id: "held",
                  key: "held",
                  name: "Held project",
                  amount: 1000,
                  pending_amount: 1000,
                  market_value: 1000,
                  currency: "EUR",
                  interest_rate: 0.1,
                  profitability: 0.1,
                  start: "2025-01-10",
                  last_invest_date: "2025-01-10",
                  maturity: "2027-01-10",
                  type: "LENDING",
                  state: "ACTIVE",
                  structure: "LENDING",
                  category: "OTHER",
                  valuations: [],
                  source: DataSource.REAL,
                },
              ],
            },
          },
        },
      ],
    },
  }) as unknown as EntitiesPosition

const NOTHING_HELD = { positions: {} } as EntitiesPosition

const record = (productType: ProductType, ended: string | null) => ({
  id: "record",
  name: "Old project",
  product_type: productType,
  entity: platform,
  structure: "LENDING",
  category: "OTHER",
  state: "COMPLETED",
  currency: "EUR",
  invested: 400,
  returned: 440,
  net_return: 440,
  interest_rate: 0.1,
  last_invest_date: "2023-01-10",
  last_tx_date: "2024-01-10",
  maturity: "2024-01-10",
  effective_maturity: ended,
  related_txs: [],
  source: DataSource.REAL,
})

const toggle = () => screen.queryByTestId("toggle-completed")
const asked = () => waitFor(() => expect(api.getHistoric).toHaveBeenCalled())

describe.each([
  [ProductType.FACTORING, FactoringInvestmentPage],
  [ProductType.REAL_ESTATE_CF, RealEstateCFInvestmentPage],
  [ProductType.ALTERNATIVE, AlternativesInvestmentPage],
])("completed investments of %s", (productType, Page) => {
  const page = () => (
    <MemoryRouter>
      <Page />
    </MemoryRouter>
  )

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
    state.entities = [platform]
    state.positionsData = NOTHING_HELD
    api.getHistoric.mockResolvedValue({ entries: [] })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it("has no button when there is nothing at all", async () => {
    render(page())
    await asked()

    expect(
      screen.getAllByText(en.investments.noInvestmentsRegistered),
    ).not.toHaveLength(0)
    expect(toggle()).toBeNull()
  })

  it("does not take one without an end for a completed one", async () => {
    api.getHistoric.mockResolvedValue({ entries: [record(productType, null)] })
    render(page())
    await asked()

    expect(toggle()).toBeNull()
  })

  it("has the button while something is active", () => {
    state.positionsData = holding(productType)
    render(page())

    expect(toggle()).toBeInTheDocument()
  })

  it("shows the completed ones when nothing is active", async () => {
    api.getHistoric.mockResolvedValue({
      entries: [record(productType, "2024-01-10")],
    })
    render(page())

    fireEvent.click(await screen.findByTestId("toggle-completed"))

    expect(await screen.findByText("Old project")).toBeInTheDocument()
  })

  it("finds out when the last active one ends", async () => {
    state.positionsData = holding(productType)
    const { rerender } = render(page())

    api.getHistoric.mockResolvedValue({
      entries: [record(productType, "2026-03-02")],
    })
    state.positionsData = NOTHING_HELD
    rerender(page())

    expect(await screen.findByTestId("toggle-completed")).toBeInTheDocument()
  })

  it("lets the user retry when they cannot be read", async () => {
    api.getHistoric.mockRejectedValue(new Error("offline"))
    render(page())

    fireEvent.click(await screen.findByTestId("toggle-completed"))

    expect(await screen.findByText("offline")).toBeInTheDocument()
  })
})
