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
import {
  ManualPositionsManager,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { clearManualDraftsForAsset } from "@/components/manual/manualDraftRegistry"
import {
  DataSource,
  EditMode,
  EntityOrigin,
  EntityType,
  type Entity,
} from "@/types"
import { ProductType, type EntitiesPosition } from "@/types/position"

const entity = {
  id: "manual-bank",
  name: "My bank",
  type: EntityType.FINANCIAL_INSTITUTION,
  origin: EntityOrigin.MANUAL,
} as Entity

const state = vi.hoisted(() => ({ refreshEntity: vi.fn() }))
const api = vi.hoisted(() => ({ saveManualPositions: vi.fn() }))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
const appContext = {
  entities: [entity],
  settings: { general: { defaultCurrency: "EUR", editMode: EditMode.QUICK } },
  exchangeRates: {},
  showToast: vi.fn(),
  fetchEntities: vi.fn(),
}
vi.mock("@/context/AppContext", () => ({ useAppContext: () => appContext }))

const positionsData: EntitiesPosition = {
  positions: {
    [entity.id]: [
      {
        id: "position-1",
        entity,
        date: "2026-01-01",
        source: DataSource.MANUAL,
        products: {
          [ProductType.DEPOSIT]: {
            entries: [
              {
                id: "deposit-1",
                name: "One year",
                amount: 5000,
                currency: "EUR",
                expected_interests: 100,
                interest_rate: 0.02,
                creation: "2025-01-01T00:00:00",
                maturity: "2026-01-01",
                source: DataSource.MANUAL,
              },
            ],
          },
        },
      },
    ],
  },
} as unknown as EntitiesPosition

const financialData = {
  positionsData,
  refreshEntity: state.refreshEntity,
  refreshData: vi.fn(),
}
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => financialData,
}))

function Controls() {
  const { beginCreate, removeByOriginalId } = useManualPositions()
  return (
    <>
      <button onClick={() => beginCreate()}>create</button>
      <button
        onClick={() =>
          removeByOriginalId("deposit-1", {
            discardTransactions: true,
            addedByMistake: true,
          })
        }
      >
        remove
      </button>
    </>
  )
}

const renderManager = () =>
  render(
    <MemoryRouter>
      <ManualPositionsManager asset="deposits">
        <Controls />
      </ManualPositionsManager>
    </MemoryRouter>,
  )

describe("ManualPositionsManager deposits", () => {
  beforeEach(() => {
    clearManualDraftsForAsset("deposits")
    api.saveManualPositions.mockResolvedValue({
      entity_id: entity.id,
      transactions: { created: [], updated: [], deleted: ["tx-1"] },
    })
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("offers to record the investment when adding a deposit", () => {
    renderManager()

    fireEvent.click(screen.getByText("create"))

    const toggle = screen.getByTestId("create-investment-txs-toggle")
    expect(toggle).toHaveAttribute("aria-checked", "true")
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute("aria-checked", "false")
  })

  it("sends a deposit added by mistake with its transactions and reports them", async () => {
    renderManager()

    fireEvent.click(screen.getByText("remove"))

    await waitFor(() => expect(api.saveManualPositions).toHaveBeenCalled())
    const request = api.saveManualPositions.mock.calls[0][0]
    expect(request.entity_id).toBe(entity.id)
    expect(request.products[ProductType.DEPOSIT].entries).toEqual([])
    expect(request.discard_transactions_of).toEqual(["deposit-1"])
    expect(request.entries_added_by_mistake).toEqual(["deposit-1"])
    await waitFor(() => expect(appContext.showToast).toHaveBeenCalled())
    render(appContext.showToast.mock.calls[0][0])
    expect(screen.getByText(/1 transaction deleted/)).toBeInTheDocument()
  })
})
