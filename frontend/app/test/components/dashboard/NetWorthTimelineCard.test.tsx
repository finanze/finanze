import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import NetWorthTimelineCard from "@/components/dashboard/NetWorthTimelineCard"
import { clearBenchmarkHistoryCache } from "@/hooks/useBenchmarkHistory"
import { BENCHMARK_PREFERENCE_KEY } from "@/hooks/useBenchmarkPreference"
import { clearInvestmentReturnsCache } from "@/hooks/useInvestmentReturnsTimeline"
import { I18nProvider } from "@/i18n"
import type { BenchmarkHistory } from "@/types/benchmark"
import type { GainsTimeline } from "@/types/gainsTimeline"
import { ProductType } from "@/types/position"

const api = vi.hoisted(() => ({
  getNetworthTimeline: vi.fn(),
  getGainsTimeline: vi.fn(),
  getBenchmarkHistory: vi.fn(),
}))

const financialData = vi.hoisted(() => ({
  positionsData: null as unknown,
}))

vi.mock("@/services/api", () => api)

vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({ positionsData: financialData.positionsData }),
}))

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ settings: { general: { defaultCurrency: "EUR" } } }),
}))

vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: "NONE" }),
}))

vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))

vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: () => null,
}))

vi.mock("recharts", () => ({
  Area: () => null,
  CartesianGrid: () => null,
  ComposedChart: ({
    children,
    data,
  }: {
    children?: ReactNode
    data?: unknown[]
  }) => (
    <div data-testid="recharts-chart" data-values={JSON.stringify(data)}>
      {children}
    </div>
  ),
  Line: () => null,
  ReferenceArea: () => null,
  ReferenceLine: () => null,
  ResponsiveContainer: ({ children }: { children?: ReactNode }) => (
    <div>{children}</div>
  ),
  Tooltip: () => null,
  XAxis: () => null,
  YAxis: () => null,
}))

const PREFS_KEY = "finanze.networth-timeline-opts"

function isoDaysAgo(days: number): string {
  const date = new Date()
  date.setDate(date.getDate() - days)
  return date.toISOString().split("T")[0]
}

function positions(productType: ProductType) {
  return {
    positions: {
      entity: [
        {
          id: "position",
          entity: { id: "entity", name: "Broker", origin: "MANUAL" },
          date: isoDaysAgo(0),
          source: "MANUAL",
          products: { [productType]: { entries: [{ id: "entry" }] } },
        },
      ],
    },
  }
}

function gainsTimeline(): GainsTimeline {
  return {
    currency: "EUR",
    method: "HYBRID_VALUE",
    basis: "NET_CONTRIBUTIONS",
    quality: "COMPLETE",
    basis_status: "COMPLETE",
    xirr: null,
    annualized_xirr: null,
    opening_value: null,
    warnings: [],
    not_applicable_reasons: [],
    points: [
      [600, 80, 800],
      [100, 100, 1000],
      [50, 110, 1100],
    ].map(([days, index, value]) => ({
      date: isoDaysAgo(days),
      value,
      cost_basis: 1000,
      net_contributions: 1000,
      gain: value - 1000,
      period_return: null,
      index,
      breakdown: {},
    })),
  }
}

function benchmarkHistory(): BenchmarkHistory {
  return {
    id: "SP500",
    currency: "EUR",
    source: "justetf",
    updated_at: null,
    stale: false,
    proxy: { isin: "IE00B5BMR087", name: "iShares Core S&P 500" },
    points: [
      { date: isoDaysAgo(601), value: 40 },
      { date: isoDaysAgo(101), value: 50 },
      { date: isoDaysAgo(51), value: 52.5 },
    ],
  }
}

function renderCard() {
  return render(
    <I18nProvider>
      <NetWorthTimelineCard />
    </I18nProvider>,
  )
}

function chartValues(): string {
  return screen.getByTestId("recharts-chart").getAttribute("data-values") ?? ""
}

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  localStorage.clear()
  clearBenchmarkHistoryCache()
  clearInvestmentReturnsCache()
  financialData.positionsData = positions(ProductType.STOCK_ETF)
  api.getNetworthTimeline.mockResolvedValue({ currency: "EUR", points: [] })
  api.getGainsTimeline.mockResolvedValue(gainsTimeline())
  api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())
})

describe("NetWorthTimelineCard returns view", () => {
  it("hides the view toggle without stocks or funds", async () => {
    financialData.positionsData = positions(ProductType.ACCOUNT)

    renderCard()

    await waitFor(() => expect(api.getNetworthTimeline).toHaveBeenCalled())
    expect(screen.queryByTestId("networth-view-toggle")).toBeNull()
  })

  it("loads the returns history only when the view is opened", async () => {
    renderCard()

    await waitFor(() => expect(api.getNetworthTimeline).toHaveBeenCalled())
    expect(api.getGainsTimeline).not.toHaveBeenCalled()

    fireEvent.click(screen.getAllByTestId("networth-view-returns")[0])

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(api.getGainsTimeline).toHaveBeenCalledWith({
      assets: [
        { product_type: ProductType.STOCK_ETF },
        { product_type: ProductType.FUND },
      ],
      base_currency: "EUR",
      calculation_mode: "HYBRID",
    })
    // the default 1Y range rebases at the first point inside the window
    await waitFor(() => expect(chartValues()).toContain('"portfolioPct":0'))
    expect(chartValues()).not.toContain('"portfolioValue":800')
    expect(
      screen.getAllByTestId("benchmark-summary-portfolio")[0],
    ).toHaveTextContent("+10.0%")
    expect(screen.queryByTestId("evolution-timeline-warnings")).toBeNull()
    expect(api.getBenchmarkHistory).not.toHaveBeenCalled()
    expect(JSON.parse(localStorage.getItem(PREFS_KEY) ?? "{}").view).toBe(
      "returns",
    )
  })

  it("compares against the stored benchmark over the full history", async () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ view: "returns" }))
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")

    renderCard()

    await waitFor(() =>
      expect(api.getBenchmarkHistory).toHaveBeenCalledWith(
        "SP500",
        "EUR",
        undefined,
        undefined,
      ),
    )
    expect(api.getNetworthTimeline).not.toHaveBeenCalled()
    expect(
      await screen.findByTestId("benchmark-summary-benchmark"),
    ).toHaveTextContent("S&P 500+5.0%")
    expect(screen.getByTestId("benchmark-what-if")).toHaveTextContent(
      /Same money in S&P 500: €1,050\.00 vs your €1,100\.00/,
    )

    fireEvent.click(screen.getAllByRole("button", { name: "All" })[0])

    await waitFor(() =>
      expect(
        screen.getByTestId("benchmark-summary-benchmark"),
      ).toHaveTextContent("S&P 500+31.3%"),
    )
    expect(api.getBenchmarkHistory).toHaveBeenCalledTimes(1)
    expect(api.getGainsTimeline).toHaveBeenCalledTimes(1)
    expect(api.getNetworthTimeline).not.toHaveBeenCalled()

    fireEvent.click(screen.getAllByTestId("networth-view-networth")[0])

    await waitFor(() => expect(api.getNetworthTimeline).toHaveBeenCalled())
    expect(screen.queryByTestId("benchmark-summary")).toBeNull()
  })

  it("offers a retry when the returns history fails", async () => {
    localStorage.setItem(PREFS_KEY, JSON.stringify({ view: "returns" }))
    api.getGainsTimeline
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(gainsTimeline())

    renderCard()

    expect(
      await screen.findByTestId("networth-returns-error"),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Retry" }))

    expect(
      await screen.findByTestId("networth-returns-chart"),
    ).toBeInTheDocument()
    expect(api.getGainsTimeline).toHaveBeenCalledTimes(2)
  })
})
