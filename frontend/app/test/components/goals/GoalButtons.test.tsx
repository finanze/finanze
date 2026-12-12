import { beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"

import {
  AssetGoalButton,
  CategoryGoalButton,
} from "@/components/goals/CategoryGoalButton"
import { CategoryGoalPercent } from "@/components/goals/CategoryGoal"
import { GoalSummary } from "@/components/goals/GoalSummary"
import {
  goalDetails,
  goalPercent,
  goalTimeLeft,
} from "@/components/goals/goalText"
import en from "@/i18n/locales/en.json"
import { GoalMetric, type Goal } from "@/types/goal"
import { ProductType } from "@/types/position"
import type { GoalProgress } from "@/utils/goalProgress"

const state = vi.hoisted(() => ({
  progress: undefined as unknown,
  assetProgress: [] as unknown[],
  removeGoal: vi.fn(),
  displayMode: "NONE",
}))

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    showToast: vi.fn(),
    settings: { general: { defaultCurrency: "EUR" } },
  }),
}))

vi.mock("@/context/GoalsContext", () => ({
  useGoals: () => ({
    getProgress: () => state.progress,
    getAssetProgress: () => state.assetProgress,
    getCategoryValue: () => 0,
    getAssetValue: () => null,
    saveGoal: vi.fn(),
    removeGoal: state.removeGoal,
  }),
}))

vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: state.displayMode }),
}))

vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: vi.fn(),
}))

vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => (
    <span data-sensitive>{children}</span>
  ),
}))

vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    placeholder,
    contentClassName,
  }: {
    placeholder: string
    contentClassName?: string
  }) => <input aria-label={placeholder} data-layer={contentClassName} />,
}))

const goal = (overrides: Partial<Goal> = {}): Goal => ({
  id: "goal-id",
  product_type: ProductType.COMMODITY,
  asset_key: null,
  asset_name: null,
  metric: GoalMetric.VALUE,
  target_amount: 3000,
  currency: "EUR",
  start_date: null,
  target_date: null,
  created_at: null,
  contributed: null,
  ...overrides,
})

const progress = (overrides: Partial<GoalProgress> = {}): GoalProgress => ({
  goal: goal(),
  current: 1860,
  ratio: 0.62,
  remaining: 1140,
  reached: false,
  held: true,
  daysLeft: null,
  monthlyNeeded: null,
  overdue: false,
  ...overrides,
})

const renderCategory = (
  props: Partial<Parameters<typeof CategoryGoalButton>[0]> = {},
) =>
  render(
    <CategoryGoalButton
      productType={ProductType.STOCK_ETF}
      label="Stocks"
      {...props}
    />,
  )

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  state.progress = undefined
  state.assetProgress = []
  state.displayMode = "NONE"
})

describe("goalPercent", () => {
  it("floors the ratio", () => {
    expect(goalPercent(progress({ ratio: 0.629 }))).toBe("62%")
    expect(goalPercent(progress({ ratio: 12.31 }))).toBe("1231%")
  })

  it("caps the shown value at 9999%", () => {
    expect(goalPercent(progress({ ratio: 99.99 }))).toBe("9999%")
    expect(goalPercent(progress({ ratio: 100 }))).toBe(">9999%")
    expect(goalPercent(progress({ ratio: 1e9 }))).toBe(">9999%")
  })

  it("returns null without a ratio", () => {
    expect(goalPercent(progress({ ratio: null }))).toBeNull()
  })
})

describe("goalTimeLeft", () => {
  const timeLeft = (daysLeft: number) =>
    goalTimeLeft(progress({ daysLeft }), en)

  it("counts days until the months round to two", () => {
    expect(timeLeft(0)).toBe(en.goals.dueToday)
    expect(timeLeft(1)).toBe(en.goals.dayLeft)
    expect(timeLeft(44)).toBe("44 days left")
    expect(timeLeft(45)).toBe("45 days left")
    expect(timeLeft(46)).toBe("2 months left")
    expect(timeLeft(365)).toBe("12 months left")
  })

  it("says nothing once reached and flags a missed deadline", () => {
    expect(
      goalTimeLeft(progress({ daysLeft: 10, reached: true }), en),
    ).toBeNull()
    expect(goalTimeLeft(progress({ daysLeft: -3, overdue: true }), en)).toBe(
      en.goals.overdue,
    )
  })
})

describe("goalDetails", () => {
  it("shows the start day as picked, whatever the time zone", () => {
    const timeZone = process.env.TZ
    process.env.TZ = "America/New_York"
    try {
      const details = goalDetails(
        progress({
          goal: goal({
            metric: GoalMetric.CONTRIBUTED,
            start_date: "2026-01-01",
          }),
        }),
        en,
        "en-US",
      )

      expect(details.at(-1)?.text).toContain("Jan 1, 2026")
    } finally {
      process.env.TZ = timeZone
    }
  })
})

describe("CategoryGoalButton", () => {
  it("shows the target icon, named only on wide screens, until a goal exists", () => {
    renderCategory()

    const button = screen.getByTestId("category-goal-button")
    expect(button).toHaveAttribute("data-active", "false")
    expect(button).toHaveAccessibleName(`${en.goals.setGoal}: Stocks`)
    expect(button).toHaveTextContent(en.goals.goal)
    expect(screen.getByText(en.goals.goal)).toHaveClass("hidden", "md:inline")
  })

  it("names the bare target only on hover in small spots", () => {
    renderCategory({ nameOnHover: true })

    const word = screen.getByText(en.goals.goal)
    expect(word).not.toHaveClass("md:inline")
    expect(word).toHaveClass(
      "md:group-hover/goal:inline",
      "md:group-data-[state=open]/goal:inline",
    )
  })

  it("names the bare target after the goals it holds", () => {
    state.assetProgress = [
      progress({ goal: goal({ id: "asset", asset_key: "GOLD" }) }),
    ]
    renderCategory()

    expect(screen.getByTestId("category-goal-button")).toHaveTextContent(
      en.goals.goals,
    )
  })

  it("shows the progress of the category goal", () => {
    state.progress = progress()
    renderCategory()

    const button = screen.getByTestId("category-goal-button")
    expect(button).toHaveAttribute("data-active", "true")
    expect(button).toHaveTextContent("62%")
    expect(button).toHaveAccessibleName(`${en.goals.goals}: Stocks, 62%`)
  })

  it("keeps the progress out of the name in private mode", () => {
    state.progress = progress()
    state.displayMode = "PRIVATE"
    renderCategory()

    expect(screen.getByTestId("category-goal-button")).toHaveAccessibleName(
      `${en.goals.goals}: Stocks`,
    )
  })

  it("draws a progress ring except in private mode", () => {
    state.progress = progress()
    renderCategory()
    expect(screen.getByTestId("goal-ring")).toBeInTheDocument()

    cleanup()
    state.displayMode = "PRIVATE"
    renderCategory()
    expect(screen.queryByTestId("goal-ring")).toBeNull()
  })

  it("marks a goal whose progress is unknown as set", () => {
    state.progress = progress({ current: null, ratio: null })
    renderCategory()

    expect(screen.getByTestId("category-goal-button")).toHaveTextContent("–")
  })

  it("renders nothing in fallback mode until a goal exists", () => {
    renderCategory({ onlyIfSet: true })
    expect(screen.queryByTestId("category-goal-button")).toBeNull()

    cleanup()
    state.assetProgress = [
      progress({ goal: goal({ id: "asset", asset_key: "GOLD" }) }),
    ]
    renderCategory({ onlyIfSet: true })
    expect(screen.getByTestId("category-goal-button")).toBeInTheDocument()
  })

  it("explains that filters don't apply to the goal", async () => {
    state.progress = progress()
    renderCategory({ filtered: true })

    fireEvent.click(screen.getByTestId("category-goal-button"))

    expect(await screen.findByTestId("goal-editor-note")).toHaveTextContent(
      en.goals.filtersIgnored,
    )
  })

  it("layers its date pickers above the goal popover", async () => {
    state.progress = progress()
    renderCategory()

    fireEvent.click(screen.getByTestId("category-goal-button"))
    await screen.findByTestId("goal-editor")

    const popover = screen.getByRole("dialog")
    const popoverLayer = Number(popover.className.match(/z-\[(\d+)\]/)?.[1])
    const deadline = screen.getByLabelText(en.goals.targetDate)
    const pickerLayer = Number(
      deadline.getAttribute("data-layer")?.match(/z-\[(\d+)\]/)?.[1],
    )
    expect(pickerLayer).toBeGreaterThan(popoverLayer)
  })

  it("lets clicks inside the editor reach the document", async () => {
    // Nested pickers close on a document click when used with touch
    state.progress = progress()
    renderCategory()
    fireEvent.click(screen.getByTestId("category-goal-button"))
    const editor = await screen.findByTestId("goal-editor")

    const documentClick = vi.fn()
    document.addEventListener("click", documentClick)
    fireEvent.click(editor)
    document.removeEventListener("click", documentClick)

    expect(documentClick).toHaveBeenCalledTimes(1)
  })

  it("names a metal goal in the current language, not the saved one", async () => {
    state.assetProgress = [
      progress({
        goal: goal({ id: "gold", asset_key: "GOLD", asset_name: "Oro" }),
      }),
    ]
    renderCategory({ productType: ProductType.COMMODITY })

    fireEvent.click(screen.getByTestId("category-goal-button"))

    const row = await screen.findByTestId("goal-asset-row")
    expect(row).toHaveTextContent(en.enums.commodityType.GOLD)
    expect(row).not.toHaveTextContent("Oro")
  })

  it("deletes an asset goal only after confirming", async () => {
    state.progress = progress()
    state.assetProgress = [
      progress({
        goal: goal({ id: "gold", asset_key: "GOLD", asset_name: "Gold" }),
      }),
    ]
    state.removeGoal.mockResolvedValue(undefined)
    renderCategory()

    fireEvent.click(screen.getByTestId("category-goal-button"))
    const remove = await screen.findByRole("button", {
      name: `${en.common.delete}: Gold`,
    })

    fireEvent.click(remove)
    expect(state.removeGoal).not.toHaveBeenCalled()
    expect(remove).toHaveAttribute("data-armed", "true")
    expect(remove).toHaveTextContent(en.goals.confirmDelete)

    fireEvent.click(remove)
    await waitFor(() => expect(state.removeGoal).toHaveBeenCalledWith("gold"))
  })
})

describe("AssetGoalButton", () => {
  it("renders nothing for an asset without a goal", () => {
    render(
      <AssetGoalButton
        productType={ProductType.COMMODITY}
        assetKey="GOLD"
        label="Gold"
      />,
    )

    expect(screen.queryByTestId("asset-goal-button")).toBeNull()
  })

  it("offers a new goal where the heading is the asset itself", async () => {
    render(
      <AssetGoalButton
        productType={ProductType.COMMODITY}
        assetKey="GOLD"
        label="Gold"
        onlyIfSet={false}
      />,
    )

    const button = screen.getByTestId("asset-goal-button")
    expect(button).toHaveAttribute("data-active", "false")
    expect(button).toHaveAccessibleName(`${en.goals.setGoal}: Gold`)

    fireEvent.click(button)
    expect(
      await screen.findByLabelText(en.goals.targetAmount),
    ).toBeInTheDocument()
  })

  it("reflects an existing asset goal", () => {
    state.progress = progress({
      goal: goal({ asset_key: "GOLD", asset_name: "Gold" }),
    })
    render(
      <AssetGoalButton
        productType={ProductType.COMMODITY}
        assetKey="GOLD"
        label="Gold"
      />,
    )

    const button = screen.getByTestId("asset-goal-button")
    expect(button).toHaveTextContent("62%")
    expect(button).toHaveAccessibleName(`${en.goals.goal}: Gold, 62%`)
  })

  it("keeps only the ring on narrow screens when compact", () => {
    state.progress = progress({
      goal: goal({ asset_key: "GOLD", asset_name: "Gold" }),
    })
    render(
      <AssetGoalButton
        productType={ProductType.COMMODITY}
        assetKey="GOLD"
        label="Gold"
        compact
      />,
    )

    const button = screen.getByTestId("asset-goal-button")
    expect(screen.getByTestId("goal-ring")).toBeInTheDocument()
    expect(
      screen.getByText("62%").closest("span.max-md\\:hidden"),
    ).not.toBeNull()
    expect(button).toHaveClass("max-md:px-0")
  })
})

describe("GoalSummary", () => {
  const renderSummary = () =>
    render(
      <GoalSummary
        progress={progress({ daysLeft: 400, monthlyNeeded: 95 })}
        label="Gold"
        title="Goal"
      />,
    )

  it("keeps each detail on one line", () => {
    renderSummary()

    const perMonth = screen.getByText("≈ €95/month")
    expect(perMonth.closest("span.whitespace-nowrap")).not.toBeNull()
    expect(screen.getByText("€1,140 to go").parentElement).toHaveTextContent(
      "€1,140 to go ·",
    )
  })

  it("only masks the amounts", () => {
    renderSummary()

    expect(screen.getByText("€1,140 to go")).toHaveAttribute("data-sensitive")
    expect(screen.getByText("≈ €95/month")).toHaveAttribute("data-sensitive")
    expect(
      screen.getByText(content => content.startsWith("13 months left")),
    ).not.toHaveAttribute("data-sensitive")
  })

  it("shows its title", () => {
    renderSummary()
    expect(screen.getByText("Goal")).toBeInTheDocument()
  })
})

describe("CategoryGoalPercent", () => {
  it("draws the same progress ring as the goal button", () => {
    state.progress = progress()
    render(<CategoryGoalPercent productType={ProductType.FUND} label="Funds" />)

    const percent = screen.getByTestId("category-goal-percent")
    expect(percent).toHaveTextContent("62%")
    expect(screen.getByTestId("goal-ring")).toBeInTheDocument()
  })

  it("falls back to the icon in private mode", () => {
    state.progress = progress()
    state.displayMode = "PRIVATE"
    render(<CategoryGoalPercent productType={ProductType.FUND} label="Funds" />)

    expect(screen.queryByTestId("goal-ring")).toBeNull()
  })
})
