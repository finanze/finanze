import { describe, expect, it } from "vitest"

import { DataSource, EntityOrigin } from "@/types"
import { GoalMetric, type Goal } from "@/types/goal"
import {
  ProductType,
  type EntitiesPosition,
  type ProductPositions,
} from "@/types/position"
import {
  computeGoalProgress,
  createGoalValues,
  goalAmountSliderRange,
  goalScopeKey,
  percentFromRatio,
  suggestGoalAmounts,
  type GoalValues,
} from "@/utils/goalProgress"

const RATES = { EUR: { USD: 1.25 } }
const TODAY = new Date(2026, 0, 1)

const goal = (overrides: Partial<Goal> = {}): Goal => ({
  id: "goal-id",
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

const values = (overrides: Partial<GoalValues> = {}): GoalValues => ({
  category: () => 2500,
  asset: () => null,
  ...overrides,
})

const position = (id: string, products: object) => ({
  id: `${id}-position`,
  entity: { id, name: id, origin: EntityOrigin.MANUAL },
  date: "2026-01-01",
  source: DataSource.MANUAL,
  products: products as ProductPositions,
})

const fund = (overrides: object) => ({
  id: "fund-id",
  name: "World fund",
  isin: "IE00B4L5Y983",
  shares: 10,
  market_value: 1000,
  initial_investment: 800,
  average_buy_price: 80,
  currency: "EUR",
  source: DataSource.MANUAL,
  ...overrides,
})

const POSITIONS = {
  positions: {
    broker: [
      position("broker", {
        [ProductType.FUND]: {
          entries: [fund({}), fund({ id: "other", isin: "", name: "Bonds" })],
        },
        [ProductType.STOCK_ETF]: {
          entries: [
            {
              id: "stock-id",
              name: "Apple",
              ticker: "AAPL",
              isin: "US0378331005",
              shares: 2,
              market_value: 400,
              initial_investment: 300,
              average_buy_price: 150,
              currency: "EUR",
              type: "STOCK",
              source: DataSource.MANUAL,
            },
          ],
        },
        [ProductType.ACCOUNT]: {
          entries: [{ id: "account", total: 3000, currency: "EUR" }],
        },
        [ProductType.DERIVATIVE]: {
          entries: [
            {
              id: "knock-out",
              symbol: "AAPL KO",
              underlying_asset: ProductType.STOCK_ETF,
              market_value: 500,
              currency: "EUR",
            },
          ],
        },
      }),
    ],
    other: [
      position("other", {
        [ProductType.FUND]: {
          entries: [fund({ id: "usd", market_value: 250, currency: "USD" })],
        },
      }),
    ],
  },
} as unknown as EntitiesPosition

describe("goalScopeKey", () => {
  it("ignores case and whitespace in the asset key", () => {
    expect(goalScopeKey("FUND", " ie00b4l5y983 ")).toBe("FUND:IE00B4L5Y983")
    expect(goalScopeKey("FUND")).toBe("FUND:")
    expect(goalScopeKey("FUND", null)).toBe(goalScopeKey("FUND", ""))
  })
})

describe("createGoalValues", () => {
  const goalValues = createGoalValues(POSITIONS, "en-US", "EUR", RATES, "g")

  it("totals each category in the default currency", () => {
    expect(goalValues.category(ProductType.FUND)).toBe(2200)
    expect(goalValues.category(ProductType.STOCK_ETF)).toBe(400)
    expect(goalValues.category(ProductType.ACCOUNT)).toBe(3000)
    expect(goalValues.category(ProductType.DEPOSIT)).toBe(0)
  })

  it("leaves derivatives out, like the total of each asset page", () => {
    expect(goalValues.category(ProductType.STOCK_ETF)).toBe(400)
  })

  it("adds up the same asset held in several entities", () => {
    expect(goalValues.asset(ProductType.FUND, "ie00b4l5y983")).toEqual({
      value: 1200,
      name: "World fund",
    })
  })

  it("falls back to the same keys as the asset pages", () => {
    expect(goalValues.asset(ProductType.FUND, "Bonds")?.value).toBe(1000)
    expect(goalValues.asset(ProductType.STOCK_ETF, "US0378331005")?.value).toBe(
      400,
    )
    expect(goalValues.asset(ProductType.STOCK_ETF, "IE00B4L5Y983")).toBeNull()
    expect(goalValues.asset(ProductType.FUND, "missing")).toBeNull()
  })

  it("handles missing positions", () => {
    const empty = createGoalValues(null, "en-US", "EUR", null, "g")

    expect(empty.category(ProductType.FUND)).toBe(0)
    expect(empty.asset(ProductType.CRYPTO, "BTC")).toBeNull()
    expect(empty.asset(ProductType.COMMODITY, "GOLD")).toBeNull()
  })
})

describe("computeGoalProgress", () => {
  it("measures a category goal against its current value", () => {
    const progress = computeGoalProgress(goal(), values(), "EUR", RATES, TODAY)

    expect(progress).toMatchObject({
      current: 2500,
      ratio: 0.25,
      remaining: 7500,
      reached: false,
      held: true,
      daysLeft: null,
      monthlyNeeded: null,
      overdue: false,
    })
  })

  it("converts the current value into the goal currency", () => {
    const progress = computeGoalProgress(
      goal({ currency: "USD" }),
      values({ category: () => 4000 }),
      "EUR",
      RATES,
      TODAY,
    )

    expect(progress.current).toBe(5000)
    expect(progress.ratio).toBe(0.5)
  })

  it("leaves progress unknown when the conversion is missing", () => {
    const progress = computeGoalProgress(
      goal({ currency: "JPY" }),
      values(),
      "EUR",
      RATES,
      TODAY,
    )

    expect(progress).toMatchObject({
      current: null,
      ratio: null,
      remaining: null,
      reached: false,
    })
  })

  it("marks goals as reached and never reports negative remaining", () => {
    const progress = computeGoalProgress(
      goal({ target_amount: 2000 }),
      values(),
      "EUR",
      RATES,
      TODAY,
    )

    expect(progress).toMatchObject({ ratio: 1.25, remaining: 0, reached: true })
  })

  it("flags asset goals whose asset is no longer held", () => {
    const assetGoal = goal({ asset_key: "IE00B4L5Y983" })

    expect(
      computeGoalProgress(assetGoal, values(), "EUR", RATES, TODAY),
    ).toMatchObject({ held: false, current: 0, ratio: 0 })
    expect(
      computeGoalProgress(
        assetGoal,
        values({ asset: () => ({ value: 5000, name: "World fund" }) }),
        "EUR",
        RATES,
        TODAY,
      ),
    ).toMatchObject({ held: true, current: 5000, ratio: 0.5 })
  })

  it("uses the backend figure for contribution goals", () => {
    const contributed = goal({
      metric: GoalMetric.CONTRIBUTED,
      start_date: "2026-01-01",
      contributed: 1200,
      target_amount: 6000,
    })

    expect(
      computeGoalProgress(contributed, values(), "EUR", RATES, TODAY),
    ).toMatchObject({ current: 1200, ratio: 0.2, remaining: 4800 })
    expect(
      computeGoalProgress(
        { ...contributed, contributed: null },
        values(),
        "EUR",
        RATES,
        TODAY,
      ),
    ).toMatchObject({ current: null, ratio: null })
    expect(
      computeGoalProgress(
        { ...contributed, contributed: -500 },
        values(),
        "EUR",
        RATES,
        TODAY,
      ),
    ).toMatchObject({ current: -500, ratio: 0, remaining: 6500 })
  })

  it("derives the pace needed to meet a deadline", () => {
    const progress = computeGoalProgress(
      goal({ target_date: "2027-01-01" }),
      values(),
      "EUR",
      RATES,
      TODAY,
    )

    expect(progress.daysLeft).toBe(365)
    expect(progress.monthlyNeeded).toBeCloseTo(625.43, 1)
    expect(progress.overdue).toBe(false)
  })

  it("skips the monthly pace for close or reached deadlines", () => {
    expect(
      computeGoalProgress(
        goal({ target_date: "2026-01-20" }),
        values(),
        "EUR",
        RATES,
        TODAY,
      ),
    ).toMatchObject({ daysLeft: 19, monthlyNeeded: null, overdue: false })
    expect(
      computeGoalProgress(
        goal({ target_date: "2027-01-01", target_amount: 100 }),
        values(),
        "EUR",
        RATES,
        TODAY,
      ),
    ).toMatchObject({ reached: true, monthlyNeeded: null })
  })

  it("flags missed deadlines unless the goal was reached", () => {
    const past = { target_date: "2025-12-31" }

    expect(
      computeGoalProgress(goal(past), values(), "EUR", RATES, TODAY),
    ).toMatchObject({ daysLeft: -1, overdue: true, monthlyNeeded: null })
    expect(
      computeGoalProgress(
        goal({ ...past, target_amount: 100 }),
        values(),
        "EUR",
        RATES,
        TODAY,
      ).overdue,
    ).toBe(false)
  })
})

describe("suggestGoalAmounts", () => {
  it("offers the next round milestones above the current value", () => {
    expect(suggestGoalAmounts(31000)).toEqual([40000, 50000, 75000])
    expect(suggestGoalAmounts(8200)).toEqual([10000, 15000, 20000])
    expect(suggestGoalAmounts(99000)).toEqual([150000, 200000, 250000])
  })

  it("starts from fixed amounts when next to nothing is held", () => {
    expect(suggestGoalAmounts(0.12)).toEqual([1000, 5000, 10000])
    expect(suggestGoalAmounts(9)).toEqual([1000, 5000, 10000])
    expect(suggestGoalAmounts(10)).toEqual([15, 20, 25])
    expect(suggestGoalAmounts(0)).toEqual([1000, 5000, 10000])
    expect(suggestGoalAmounts(-50)).toEqual([1000, 5000, 10000])
    expect(suggestGoalAmounts(Number.NaN)).toEqual([1000, 5000, 10000])
  })
})

describe("percentFromRatio", () => {
  it("does not lose a point to floating point", () => {
    expect(percentFromRatio(2900 / 10000)).toBe(29)
    expect(percentFromRatio(5700 / 10000)).toBe(57)
    expect(percentFromRatio(8700 / 15000)).toBe(58)
    expect(percentFromRatio(0.629)).toBe(62)
    expect(percentFromRatio(0.9999)).toBe(99)
  })
})

describe("goalAmountSliderRange", () => {
  it("reaches four times the last milestone in round steps", () => {
    expect(goalAmountSliderRange([1500, 2000, 2500])).toEqual({
      min: 100,
      max: 10000,
      step: 100,
    })
    expect(goalAmountSliderRange([40000, 50000, 75000])).toEqual({
      min: 1000,
      max: 300000,
      step: 1000,
    })
  })
})
