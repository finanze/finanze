import { beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, render, screen, waitFor } from "@testing-library/react"

import { GoalsProvider, useGoals } from "@/context/GoalsContext"
import { GoalMetric, type Goal, type GoalRequest } from "@/types/goal"
import { ProductType, type EntitiesPosition } from "@/types/position"

const mocks = vi.hoisted(() => ({
  getGoals: vi.fn(),
  createGoal: vi.fn(),
  updateGoal: vi.fn(),
  deleteGoal: vi.fn(),
  positionsData: { positions: {} } as unknown,
}))

vi.mock("@/services/api", () => ({
  getGoals: mocks.getGoals,
  createGoal: mocks.createGoal,
  updateGoal: mocks.updateGoal,
  deleteGoal: mocks.deleteGoal,
}))

vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({ positionsData: mocks.positionsData }),
}))

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: {
      general: { defaultCurrency: "EUR", defaultCommodityWeightUnit: "g" },
    },
    exchangeRates: {},
  }),
}))

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: {}, locale: "en-US" }),
}))

const goal = (overrides: Partial<Goal> = {}): Goal => ({
  id: "category",
  product_type: ProductType.FUND,
  asset_key: null,
  asset_name: null,
  metric: GoalMetric.VALUE,
  target_amount: 10000,
  currency: "EUR",
  start_date: null,
  target_date: null,
  created_at: null,
  contributed: null,
  ...overrides,
})

const request = (overrides: Partial<GoalRequest> = {}): GoalRequest => ({
  product_type: ProductType.CRYPTO,
  metric: GoalMetric.VALUE,
  target_amount: 500,
  currency: "EUR",
  ...overrides,
})

let api: ReturnType<typeof useGoals>

function Consumer() {
  api = useGoals()
  const assets = api.getAssetProgress(ProductType.FUND)
  return (
    <>
      <output data-testid="loaded">{String(api.loaded)}</output>
      <output data-testid="ids">
        {api.goals.map(item => item.id).join(",")}
      </output>
      <output data-testid="category">
        {api.getProgress(ProductType.FUND)?.goal.id ?? "none"}
      </output>
      <output data-testid="assets">
        {assets.map(item => `${item.goal.id}:${item.held}`).join(",")}
      </output>
    </>
  )
}

const renderConsumer = () =>
  render(
    <GoalsProvider>
      <Consumer />
    </GoalsProvider>,
  )

const loaded = () =>
  waitFor(() => expect(screen.getByTestId("loaded")).toHaveTextContent("true"))

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  mocks.positionsData = { positions: {} } as EntitiesPosition
  mocks.getGoals.mockResolvedValue([
    goal(),
    goal({ id: "asset", asset_key: "ie00b4l5y983", asset_name: "World fund" }),
  ])
  mocks.updateGoal.mockResolvedValue(undefined)
  mocks.deleteGoal.mockResolvedValue(undefined)
})

describe("GoalsContext", () => {
  it("does not request goals until something uses them", async () => {
    const { rerender } = render(
      <GoalsProvider>
        <span>Idle</span>
      </GoalsProvider>,
    )
    expect(mocks.getGoals).not.toHaveBeenCalled()

    rerender(
      <GoalsProvider>
        <Consumer />
      </GoalsProvider>,
    )
    await loaded()

    expect(mocks.getGoals).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId("category")).toHaveTextContent("category")
    expect(screen.getByTestId("assets")).toHaveTextContent("asset:false")
    expect(api.getProgress(ProductType.FUND, " IE00B4L5Y983 ")?.goal.id).toBe(
      "asset",
    )
    expect(api.getProgress(ProductType.CRYPTO)).toBeUndefined()
    expect(api.getAssetProgress(ProductType.CRYPTO)).toEqual([])
  })

  it("stays empty when goals cannot be loaded", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {})
    mocks.getGoals.mockRejectedValue(new Error("offline"))

    renderConsumer()
    await waitFor(() => expect(mocks.getGoals).toHaveBeenCalledTimes(1))

    expect(screen.getByTestId("loaded")).toHaveTextContent("false")
    expect(screen.getByTestId("category")).toHaveTextContent("none")
    error.mockRestore()
  })

  it("adds a created value goal without reloading", async () => {
    mocks.createGoal.mockResolvedValue(
      goal({ id: "created", product_type: ProductType.CRYPTO }),
    )
    renderConsumer()
    await loaded()

    await act(() => api.saveGoal(request()))

    expect(mocks.createGoal).toHaveBeenCalledWith(request())
    expect(screen.getByTestId("ids")).toHaveTextContent(
      "category,asset,created",
    )
    expect(mocks.getGoals).toHaveBeenCalledTimes(1)
  })

  it("reloads after creating a contribution goal to get its progress", async () => {
    const contributed = request({
      metric: GoalMetric.CONTRIBUTED,
      start_date: "2026-01-01",
    })
    mocks.createGoal.mockResolvedValue(
      goal({ id: "created", metric: GoalMetric.CONTRIBUTED }),
    )
    renderConsumer()
    await loaded()

    await act(() => api.saveGoal(contributed))

    expect(mocks.getGoals).toHaveBeenCalledTimes(2)
  })

  it("reloads after updating a goal", async () => {
    renderConsumer()
    await loaded()
    mocks.getGoals.mockResolvedValue([goal({ target_amount: 20000 })])

    await act(() => api.saveGoal(request(), "category"))

    expect(mocks.updateGoal).toHaveBeenCalledWith("category", request())
    expect(mocks.createGoal).not.toHaveBeenCalled()
    expect(api.getProgress(ProductType.FUND)?.goal.target_amount).toBe(20000)
    expect(screen.getByTestId("ids")).toHaveTextContent("category")
  })

  it("removes a deleted goal", async () => {
    renderConsumer()
    await loaded()

    await act(() => api.removeGoal("category"))

    expect(mocks.deleteGoal).toHaveBeenCalledWith("category")
    expect(screen.getByTestId("ids")).toHaveTextContent("asset")
    expect(screen.getByTestId("category")).toHaveTextContent("none")
  })

  it("keeps its goals when a change is rejected", async () => {
    mocks.createGoal.mockRejectedValue(new Error("conflict"))
    mocks.deleteGoal.mockRejectedValue(new Error("missing"))
    renderConsumer()
    await loaded()

    await expect(api.saveGoal(request())).rejects.toThrow("conflict")
    await expect(api.removeGoal("category")).rejects.toThrow("missing")

    expect(screen.getByTestId("ids")).toHaveTextContent("category,asset")
  })

  it("refreshes contribution goals when positions are refreshed", async () => {
    mocks.getGoals.mockResolvedValue([
      goal({ metric: GoalMetric.CONTRIBUTED, start_date: "2026-01-01" }),
    ])
    const { rerender } = renderConsumer()
    await loaded()
    expect(mocks.getGoals).toHaveBeenCalledTimes(1)

    mocks.positionsData = { positions: {} } as EntitiesPosition
    rerender(
      <GoalsProvider>
        <Consumer />
      </GoalsProvider>,
    )

    await waitFor(() => expect(mocks.getGoals).toHaveBeenCalledTimes(2))
  })

  it("does not refetch value goals when positions are refreshed", async () => {
    const { rerender } = renderConsumer()
    await loaded()

    mocks.positionsData = { positions: {} } as EntitiesPosition
    rerender(
      <GoalsProvider>
        <Consumer />
      </GoalsProvider>,
    )
    await act(async () => {})

    expect(mocks.getGoals).toHaveBeenCalledTimes(1)
  })
})
