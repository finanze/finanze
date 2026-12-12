import { beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"

import { GoalEditor } from "@/components/goals/GoalEditor"
import en from "@/i18n/locales/en.json"
import { GoalMetric, type Goal } from "@/types/goal"
import { ProductType } from "@/types/position"
import type { GoalProgress } from "@/utils/goalProgress"

const state = vi.hoisted(() => ({
  progress: undefined as unknown,
  displayMode: "NONE",
  saveGoal: vi.fn(),
  removeGoal: vi.fn(),
}))

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ settings: { general: { defaultCurrency: "EUR" } } }),
}))

vi.mock("@/context/GoalsContext", () => ({
  useGoals: () => ({
    getProgress: () => state.progress,
    getCategoryValue: () => 31000,
    getAssetValue: () => ({ value: 8200, name: "World fund" }),
    saveGoal: state.saveGoal,
    removeGoal: state.removeGoal,
  }),
}))

vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: state.displayMode }),
}))

vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

vi.mock("@/components/goals/GoalBar", () => ({ GoalBar: () => null }))

vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    value,
    onChange,
    placeholder,
  }: {
    value: string
    onChange: (value: string) => void
    placeholder: string
  }) => (
    <input
      aria-label={placeholder}
      value={value}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))

const goal = (overrides: Partial<Goal> = {}): Goal => ({
  id: "goal-id",
  product_type: ProductType.FUND,
  asset_key: null,
  asset_name: null,
  metric: GoalMetric.VALUE,
  target_amount: 50000,
  currency: "USD",
  start_date: null,
  target_date: "2030-12-31",
  created_at: null,
  contributed: null,
  ...overrides,
})

const progressFor = (value: Goal): GoalProgress => ({
  goal: value,
  current: 31000,
  ratio: 0.62,
  remaining: 19000,
  reached: false,
  held: true,
  daysLeft: null,
  monthlyNeeded: null,
  overdue: false,
})

const onDone = vi.fn()

function renderEditor(props: Partial<Parameters<typeof GoalEditor>[0]> = {}) {
  return render(
    <GoalEditor
      productType={ProductType.FUND}
      label="Funds"
      onDone={onDone}
      {...props}
    />,
  )
}

const amountInput = () => screen.getByTestId("goal-amount-input")
const save = () => fireEvent.click(screen.getByTestId("goal-save"))

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  state.progress = undefined
  state.displayMode = "NONE"
  state.saveGoal.mockResolvedValue(undefined)
  state.removeGoal.mockResolvedValue(undefined)
})

describe("GoalEditor", () => {
  it("creates a category value goal in the default currency", async () => {
    renderEditor()
    expect(screen.queryByTestId("goal-delete")).not.toBeInTheDocument()
    expect(screen.queryByTestId("goal-editor-summary")).not.toBeInTheDocument()

    fireEvent.change(amountInput(), { target: { value: "50000" } })
    save()

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1))
    expect(state.saveGoal).toHaveBeenCalledWith(
      {
        product_type: ProductType.FUND,
        asset_key: null,
        asset_name: null,
        metric: GoalMetric.VALUE,
        target_amount: 50000,
        currency: "EUR",
        start_date: null,
        target_date: null,
      },
      undefined,
    )
  })

  it("shows the current value for a new value goal", () => {
    renderEditor()
    expect(screen.getByTestId("goal-current-value")).toHaveTextContent(
      "Now €31,000",
    )
  })

  it("hides the suggested milestones in private mode", () => {
    state.displayMode = "PRIVATE"
    renderEditor()
    expect(screen.queryByRole("button", { name: /40K/ })).toBeNull()
  })

  it("fills the amount from a suggested milestone", async () => {
    renderEditor()

    fireEvent.click(screen.getByRole("button", { name: /40K/ }))
    save()

    await waitFor(() => expect(state.saveGoal).toHaveBeenCalled())
    expect(state.saveGoal.mock.calls[0][0].target_amount).toBe(40000)
  })

  it("offers a slider instead of the milestones on touch screens", async () => {
    renderEditor({ touch: true })
    expect(screen.queryByRole("button", { name: /40K/ })).toBeNull()

    const slider = screen.getByRole("slider", { name: en.goals.targetAmount })
    expect(slider).toHaveAttribute("aria-valuemax", "300000")
    fireEvent.keyDown(slider, { key: "End" })
    expect(amountInput()).toHaveValue("300000")
    fireEvent.keyDown(slider, { key: "ArrowLeft" })
    save()

    await waitFor(() => expect(state.saveGoal).toHaveBeenCalled())
    expect(state.saveGoal.mock.calls[0][0].target_amount).toBeLessThan(300000)
  })

  it("keeps the milestones without a slider on pointer screens", () => {
    renderEditor()
    expect(screen.getByRole("button", { name: /40K/ })).toBeInTheDocument()
    expect(screen.queryByRole("slider")).toBeNull()
  })

  it("creates an asset contribution goal with its period", async () => {
    renderEditor({ assetKey: "IE00B4L5Y983", assetName: "World fund" })

    fireEvent.click(screen.getByTestId("goal-metric-CONTRIBUTED"))
    expect(screen.getByLabelText(en.goals.startDate)).toHaveValue(
      `${new Date().getFullYear()}-01-01`,
    )
    expect(screen.queryByRole("button", { name: /10K/ })).toBeNull()
    fireEvent.change(amountInput(), { target: { value: "6000" } })
    fireEvent.change(screen.getByLabelText(en.goals.startDate), {
      target: { value: "2026-01-01" },
    })
    fireEvent.change(screen.getByLabelText(en.goals.targetDate), {
      target: { value: "2026-12-31" },
    })
    save()

    await waitFor(() => expect(state.saveGoal).toHaveBeenCalled())
    expect(state.saveGoal.mock.calls[0][0]).toMatchObject({
      asset_key: "IE00B4L5Y983",
      asset_name: "World fund",
      metric: GoalMetric.CONTRIBUTED,
      target_amount: 6000,
      start_date: "2026-01-01",
      target_date: "2026-12-31",
    })
  })

  it("hides the contribution option where transactions cannot back it", () => {
    renderEditor({ productType: ProductType.DEPOSIT })

    expect(screen.queryByTestId("goal-metric-CONTRIBUTED")).toBeNull()
  })

  it.each(["", "0", "."])("rejects the amount %j", amount => {
    renderEditor()

    fireEvent.change(amountInput(), { target: { value: amount } })
    save()

    expect(screen.getByRole("alert")).toHaveTextContent(
      en.goals.errors.invalidAmount,
    )
    expect(state.saveGoal).not.toHaveBeenCalled()
  })

  it("requires a start date before the deadline for contribution goals", () => {
    renderEditor()
    fireEvent.click(screen.getByTestId("goal-metric-CONTRIBUTED"))
    fireEvent.change(amountInput(), { target: { value: "6000" } })

    fireEvent.change(screen.getByLabelText(en.goals.startDate), {
      target: { value: "" },
    })
    save()
    expect(screen.getByRole("alert")).toHaveTextContent(
      en.goals.errors.startRequired,
    )

    fireEvent.change(screen.getByLabelText(en.goals.startDate), {
      target: { value: "2026-06-01" },
    })
    fireEvent.change(screen.getByLabelText(en.goals.targetDate), {
      target: { value: "2026-06-01" },
    })
    save()
    expect(screen.getByRole("alert")).toHaveTextContent(
      en.goals.errors.dateOrder,
    )
    expect(state.saveGoal).not.toHaveBeenCalled()
  })

  it("edits an existing goal keeping its currency", async () => {
    state.progress = progressFor(goal())
    renderEditor()

    expect(screen.getByTestId("goal-editor-summary")).toBeInTheDocument()
    expect(amountInput()).toHaveValue("50000")
    expect(screen.queryByRole("button", { name: /40K/ })).toBeNull()
    fireEvent.change(amountInput(), { target: { value: "75000.5" } })
    fireEvent.change(screen.getByLabelText(en.goals.targetDate), {
      target: { value: "" },
    })
    save()

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1))
    expect(state.saveGoal).toHaveBeenCalledWith(
      expect.objectContaining({
        target_amount: 75000.5,
        currency: "USD",
        target_date: null,
      }),
      "goal-id",
    )
  })

  it("deletes an existing goal", async () => {
    state.progress = progressFor(goal())
    renderEditor()

    fireEvent.click(screen.getByTestId("goal-delete"))
    expect(state.removeGoal).not.toHaveBeenCalled()
    expect(screen.getByTestId("goal-delete")).toHaveTextContent(
      en.goals.confirmDelete,
    )
    fireEvent.click(screen.getByTestId("goal-delete"))

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1))
    expect(state.removeGoal).toHaveBeenCalledWith("goal-id")
  })

  it.each([
    ["GOAL_ALREADY_EXISTS", en.goals.errors.GOAL_ALREADY_EXISTS],
    ["INVALID_GOAL", en.goals.errors.INVALID_GOAL],
    ["GOAL_NOT_FOUND", en.goals.errors.GOAL_NOT_FOUND],
    ["SERVER_ERROR", en.goals.errors.generic],
  ])("explains a %s save failure and stays open", async (code, message) => {
    state.saveGoal.mockRejectedValue(
      Object.assign(new Error("Request failed"), { status: 409, code }),
    )
    renderEditor()

    fireEvent.change(amountInput(), { target: { value: "50000" } })
    save()

    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    expect(onDone).not.toHaveBeenCalled()
    expect(screen.getByTestId("goal-save")).toBeEnabled()
  })

  it("explains a failed delete and stays open", async () => {
    state.progress = progressFor(goal())
    state.removeGoal.mockRejectedValue(new Error("offline"))
    renderEditor()

    fireEvent.click(screen.getByTestId("goal-delete"))
    fireEvent.click(screen.getByTestId("goal-delete"))

    expect(await screen.findByRole("alert")).toHaveTextContent(
      en.goals.errors.delete,
    )
    expect(onDone).not.toHaveBeenCalled()
  })
})
