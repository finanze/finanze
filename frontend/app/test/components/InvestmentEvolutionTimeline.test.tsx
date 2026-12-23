import type { HTMLAttributes, ReactNode } from "react"
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import {
  getReturnPercentage,
  InvestmentEvolutionTimeline,
} from "@/components/InvestmentEvolutionTimeline"
import { clearBenchmarkHistoryCache } from "@/hooks/useBenchmarkHistory"
import { BENCHMARK_PREFERENCE_KEY } from "@/hooks/useBenchmarkPreference"
import { ProductType } from "@/types/position"
import type { BenchmarkHistory } from "@/types/benchmark"
import type { GainsTimeline, GainsTimelineQuery } from "@/types/gainsTimeline"

const api = vi.hoisted(() => ({
  getGainsTimeline: vi.fn(),
  getBenchmarkHistory: vi.fn(),
}))

vi.mock("@/services/api", () => api)

vi.mock("@/i18n", () => ({
  useI18n: () => ({
    locale: "en-US",
    t: {
      evolutionChart: {
        title: "Evolution",
        value: "Value",
        gain: "Gain",
        twr: "TWR",
        beta: "Beta feature",
        betaNotice: "Value evolution and gains are still in beta.",
        show: "Show evolution",
        hide: "Hide evolution",
        loading: "Loading evolution",
        fullRangeHint: "The full history can take a while the first time",
        noData: "No evolution history available yet",
        error: "Could not load evolution history",
        retry: "Retry",
        period: "Period",
        dateRange: "Date range",
        from: "From",
        to: "To",
        clear: "Clear",
        ranges: {
          "4Y": "4Y",
          "1Y": "1Y",
          YTD: "YTD",
          "1M": "1M",
        },
        warningsTitle: "Accuracy notes",
        warnings: {
          UNRECONCILED_FLOWS: "Some movements could not be valued.",
          REPLAYED_POSITIONS: "Some positions were rebuilt from transactions.",
          INFERRED_FLOWS: "Some movements were deduced.",
          ORPHAN_SELLS: "Some sales have no matching purchase.",
          PARTIAL_COST_BASIS: "Some positions have no recorded cost.",
          FX_AT_CURRENT_RATES:
            "Some positions were converted at today's exchange rate.",
        },
      },
      benchmarks: {
        names: { SP500: "S&P 500", MSCI_WORLD: "MSCI World", GOLD: "Gold" },
        compare: "Compare",
        compareWith: "Compare with",
        versus: "vs {benchmark}",
        none: "None",
        you: "You",
        yourInvestments: "Your investments",
        difference: "Difference",
        percentagePoints: "{value} pp",
        yourValue: "Your value",
        sameMoneyIn: "Same money in {benchmark}",
        whatIf: "Same money in {benchmark}: {whatIf} vs your {value}",
        since: "from {date}",
        until: "until {date}",
        loading: "Loading {benchmark}",
        error: "Could not load {benchmark} data",
        unavailable: "{benchmark} data is not available right now.",
        noOverlap: "No {benchmark} data for this period",
        unobserved: "Your investments haven't been updated since {date}",
        retry: "Retry benchmark",
        staleShort: "Data as of {date}",
        info: {
          title: "About this comparison",
          proxy: "{benchmark} is tracked through {proxy}{isin}.",
          proxyGold: "Gold follows the COMEX gold futures price{ticker}.",
          currency: "Both returns are expressed in {currency}.",
          lag: "Market data may lag by one day.",
          method: "Your return is time-weighted.",
          start: "The comparison starts on {date}.",
          end: "The comparison ends on {date}, the last day with {benchmark} data.",
          endData:
            "The comparison ends on {date}: most of your investments haven't been updated since.",
          stale: "The benchmark shows data as of {date}.",
        },
      },
    },
  }),
}))

vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: vi.fn(),
}))
vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: "NONE" }),
}))

// the real one is a calendar popover; a plain input keeps the test on the wiring
vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    value,
    onChange,
    placeholder,
  }: {
    value?: string
    onChange?: (value: string) => void
    placeholder?: string
  }) => (
    <input
      placeholder={placeholder}
      value={value ?? ""}
      onChange={event => onChange?.(event.target.value)}
    />
  ),
}))

type MotionDivProps = HTMLAttributes<HTMLDivElement> & {
  children?: ReactNode
  initial?: unknown
  animate?: unknown
  exit?: unknown
  transition?: unknown
}

vi.mock("framer-motion", () => ({
  AnimatePresence: ({ children }: { children?: ReactNode }) => <>{children}</>,
  motion: {
    div: ({ children, ...props }: MotionDivProps) => {
      delete props.initial
      delete props.animate
      delete props.exit
      delete props.transition
      return <div {...props}>{children}</div>
    },
  },
  useReducedMotion: () => false,
}))

vi.mock("recharts", () => ({
  CartesianGrid: () => null,
  Line: () => null,
  LineChart: ({
    children,
    data,
  }: {
    children?: ReactNode
    data?: unknown[]
  }) => (
    <div data-testid="recharts-line-chart" data-values={JSON.stringify(data)}>
      {children}
    </div>
  ),
  ReferenceLine: () => null,
  ResponsiveContainer: ({ children }: { children?: ReactNode }) => (
    <div>{children}</div>
  ),
  Tooltip: () => null,
  XAxis: () => null,
  YAxis: () => null,
}))

const query: GainsTimelineQuery = {
  assets: [{ product_type: ProductType.CRYPTO }],
  base_currency: "EUR",
}

function timeline(value = 100): GainsTimeline {
  return {
    currency: "EUR",
    method: "HYBRID_VALUE",
    basis: "NET_CONTRIBUTIONS",
    quality: "COMPLETE",
    basis_status: "NOT_APPLICABLE",
    xirr: null,
    annualized_xirr: null,
    opening_value: null,
    warnings: [],
    not_applicable_reasons: [],
    points: [
      {
        date: "2025-01-01",
        value,
        cost_basis: value - 10,
        net_contributions: value - 10,
        gain: 10,
        period_return: 0.1,
        index: 110,
        breakdown: {},
      },
    ],
  }
}

function indexedTimeline(): GainsTimeline {
  return {
    ...timeline(),
    points: [
      {
        date: "2025-01-02",
        value: 1000,
        cost_basis: 1000,
        net_contributions: 1000,
        gain: 0,
        period_return: 0,
        index: 100,
        breakdown: {},
      },
      {
        date: "2025-01-03",
        value: 1100,
        cost_basis: 1000,
        net_contributions: 1000,
        gain: 100,
        period_return: 0.1,
        index: 110,
        breakdown: {},
      },
    ],
  }
}

function benchmarkHistory(
  overrides: Partial<BenchmarkHistory> = {},
): BenchmarkHistory {
  return {
    id: "SP500",
    currency: "EUR",
    source: "justetf",
    updated_at: "2025-01-03T05:30:12+00:00",
    stale: false,
    last_date: "2025-01-03",
    proxy: {
      isin: "IE00B5BMR087",
      name: "iShares Core S&P 500 UCITS ETF (Acc)",
    },
    points: [
      { date: "2025-01-02", value: 500 },
      { date: "2025-01-03", value: 525 },
    ],
    ...overrides,
  }
}

function chartValues(): string {
  return (
    screen.getByTestId("recharts-line-chart").getAttribute("data-values") ?? ""
  )
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((nextResolve, nextReject) => {
    resolve = nextResolve
    reject = nextReject
  })
  return { promise, resolve, reject }
}

let isDesktop = false
let mediaQuery: MediaQueryList
let listeners: Set<(event: MediaQueryListEvent) => void>

function setDesktop(nextIsDesktop: boolean) {
  isDesktop = nextIsDesktop
  Object.defineProperty(mediaQuery, "matches", {
    configurable: true,
    value: isDesktop,
  })
  act(() => {
    for (const listener of listeners) {
      listener({ matches: isDesktop } as MediaQueryListEvent)
    }
  })
}

beforeEach(() => {
  cleanup()
  vi.clearAllMocks()
  localStorage.clear()
  clearBenchmarkHistoryCache()
  isDesktop = false
  listeners = new Set()
  const mockedMediaQuery = {
    matches: isDesktop,
    media: "(min-width: 1024px)",
    onchange: null,
    addEventListener: (
      _type: string,
      listener: (event: MediaQueryListEvent) => void,
    ) => listeners.add(listener),
    removeEventListener: (
      _type: string,
      listener: (event: MediaQueryListEvent) => void,
    ) => listeners.delete(listener),
    addListener: (listener: (event: MediaQueryListEvent) => void) =>
      listeners.add(listener),
    removeListener: (listener: (event: MediaQueryListEvent) => void) =>
      listeners.delete(listener),
    dispatchEvent: () => true,
  }
  mediaQuery = mockedMediaQuery as unknown as MediaQueryList
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: vi.fn(() => mediaQuery),
  })
})

describe("InvestmentEvolutionTimeline", () => {
  it("does not fetch on mobile until expanded", async () => {
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(api.getGainsTimeline).not.toHaveBeenCalled()
    expect(screen.queryByTestId("evolution-timeline-periods")).toBeNull()
    fireEvent.click(screen.getByTestId("evolution-timeline-toggle"))

    await waitFor(() => {
      expect(api.getGainsTimeline).toHaveBeenCalledWith(
        expect.objectContaining({
          assets: [expect.objectContaining(query.assets[0])],
        }),
      )
    })
    expect(screen.getByTestId("evolution-timeline-periods")).toBeVisible()
    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
  })

  it("fetches immediately on desktop", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
  })

  it("defaults to one year and refetches for a selected period", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(screen.getByTestId("evolution-timeline-period-1Y")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
    expect(api.getGainsTimeline.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        from_date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
      }),
    )

    fireEvent.click(screen.getByTestId("evolution-timeline-period-YTD"))

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))
    expect(api.getGainsTimeline.mock.calls[1][0]).toEqual(
      expect.objectContaining({
        from_date: `${new Date().getFullYear()}-01-01`,
      }),
    )
    expect(screen.getByTestId("evolution-timeline-period-YTD")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
  })

  it("opens on the whole history when it offers it", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" allTime />)

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(screen.getByTestId("evolution-timeline-period-ALL")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
    expect(screen.queryByTestId("evolution-timeline-period-4Y")).toBeNull()
    expect(api.getGainsTimeline.mock.calls[0][0].from_date).toBeUndefined()

    fireEvent.click(screen.getByTestId("evolution-timeline-period-1Y"))

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))
    expect(api.getGainsTimeline.mock.calls[1][0].from_date).toMatch(
      /^\d{4}-\d{2}-\d{2}$/,
    )
  })

  it("loads again when what it charts was saved anew", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    const { rerender } = render(
      <InvestmentEvolutionTimeline query={query} currency="EUR" revision="a" />,
    )
    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))

    rerender(
      <InvestmentEvolutionTimeline query={query} currency="EUR" revision="b" />,
    )
    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))
  })

  it("renders only the latest filter response", async () => {
    setDesktop(true)
    const first = deferred<GainsTimeline>()
    const second = deferred<GainsTimeline>()
    api.getGainsTimeline
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)

    const { rerender } = render(
      <InvestmentEvolutionTimeline query={query} currency="EUR" />,
    )
    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))

    rerender(
      <InvestmentEvolutionTimeline
        query={{
          ...query,
          entities: ["00000000-0000-0000-0000-000000000001"],
        }}
        currency="EUR"
      />,
    )
    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))

    await act(async () => first.resolve(timeline(100)))
    expect(screen.queryByTestId("recharts-line-chart")).not.toBeInTheDocument()

    await act(async () => second.resolve(timeline(200)))
    await waitFor(() => {
      expect(screen.getByTestId("recharts-line-chart")).toHaveAttribute(
        "data-values",
        expect.stringContaining('"value":200'),
      )
    })
  })

  it("shows the empty state after a successful empty response", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue({ currency: "EUR", points: [] })

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(
      await screen.findByTestId("evolution-timeline-empty"),
    ).toHaveTextContent("No evolution history available yet")
  })

  it("retries after a request error", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockRejectedValueOnce(new Error("offline"))
    api.getGainsTimeline.mockResolvedValueOnce(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(await screen.findByTestId("evolution-timeline-error")).toBeVisible()
    fireEvent.click(screen.getByRole("button", { name: "Retry" }))

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))
    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
  })

  it("renders gains without any extra request", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(await screen.findByText("Gain")).toBeVisible()
    expect(api.getGainsTimeline).toHaveBeenCalledTimes(1)
  })

  it("never renders the gain outside the tooltip", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(await screen.findByText("Gain")).toBeVisible()
    expect(screen.queryByTestId("evolution-gain-badge")).toBeNull()
    expect(screen.queryByTestId("evolution-return-badge")).toBeNull()
  })

  it("reads the return percentage from the base-100 index", () => {
    // the index is rebased to 100 at the start of the selected range
    expect(getReturnPercentage({ index: 100 })).toBe(0)
    expect(getReturnPercentage({ index: 111.11 })).toBeCloseTo(11.11, 2)
    expect(getReturnPercentage({ index: 75 })).toBeCloseTo(-25, 2)
    expect(getReturnPercentage({ index: null })).toBeNull()
  })

  it("hides the gains for products without a cost basis", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsGains={false}
      />,
    )

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(screen.queryByText("Gain")).toBeNull()
  })

  it("discloses the beta notice from the title", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(screen.queryByText(/still in beta/)).toBeNull()
    fireEvent.click(screen.getByTestId("evolution-timeline-beta"))

    expect(await screen.findByText(/still in beta/)).toBeVisible()
  })

  it("translates warning codes in the accuracy popover", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue({
      ...timeline(),
      warnings: ["REPLAYED_POSITIONS", "ORPHAN_SELLS"],
    })

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    const trigger = await screen.findByTestId("evolution-timeline-warnings")
    fireEvent.click(trigger)

    expect(
      await screen.findByText("Some positions were rebuilt from transactions."),
    ).toBeVisible()
    expect(
      screen.getByText("Some sales have no matching purchase."),
    ).toBeVisible()
  })

  it("hides the accuracy popover when there are no warnings", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
    expect(screen.queryByTestId("evolution-timeline-warnings")).toBeNull()
  })

  it("warns about the slow first load only while 4Y is loading", async () => {
    setDesktop(true)
    let resolveTimeline: (value: GainsTimeline) => void = () => {}
    api.getGainsTimeline.mockReturnValue(
      new Promise<GainsTimeline>(resolve => {
        resolveTimeline = resolve
      }),
    )

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    // defaults to 1Y, so no hint
    expect(
      await screen.findByTestId("evolution-timeline-loading"),
    ).toBeVisible()
    expect(screen.queryByTestId("evolution-timeline-slow-hint")).toBeNull()

    fireEvent.click(screen.getByTestId("evolution-timeline-period-4Y"))

    expect(
      await screen.findByTestId("evolution-timeline-slow-hint"),
    ).toBeVisible()

    await act(async () => {
      resolveTimeline(timeline())
    })

    expect(screen.queryByTestId("evolution-timeline-slow-hint")).toBeNull()
  })

  it("queries the custom date range and clears back to the period", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))

    fireEvent.click(screen.getByTestId("evolution-timeline-date-range"))
    fireEvent.change(await screen.findByPlaceholderText("From"), {
      target: { value: "2025-03-01" },
    })
    fireEvent.change(screen.getByPlaceholderText("To"), {
      target: { value: "2025-09-30" },
    })

    await waitFor(() =>
      expect(api.getGainsTimeline).toHaveBeenLastCalledWith(
        expect.objectContaining({
          from_date: "2025-03-01",
          to_date: "2025-09-30",
        }),
      ),
    )
    // a custom range deselects the period buttons
    expect(screen.getByTestId("evolution-timeline-period-1Y")).toHaveAttribute(
      "aria-pressed",
      "false",
    )

    fireEvent.click(screen.getByTestId("evolution-timeline-date-range-clear"))

    await waitFor(() => {
      const lastCall = api.getGainsTimeline.mock.calls.at(-1)?.[0]
      expect(lastCall?.to_date).toBeUndefined()
      expect(lastCall?.from_date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    })
    expect(screen.getByTestId("evolution-timeline-period-1Y")).toHaveAttribute(
      "aria-pressed",
      "true",
    )
  })

  it("places the title addon inside the title on desktop", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        titleAddon={<span data-testid="addon">Fund</span>}
      />,
    )

    expect(screen.getByTestId("addon").closest("h3")).not.toBeNull()
    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(1))
  })

  it("places the title addon below the title on narrow screens", () => {
    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        titleAddon={<span data-testid="addon">Fund</span>}
      />,
    )

    expect(screen.getAllByTestId("addon")).toHaveLength(1)
    expect(screen.getByTestId("addon").closest("h3")).toBeNull()
  })

  it("renders expanded on narrow screens when controlled", async () => {
    api.getGainsTimeline.mockResolvedValue(timeline())
    const onExpandedChange = vi.fn()

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        expanded
        onExpandedChange={onExpandedChange}
      />,
    )

    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    fireEvent.click(screen.getByTestId("evolution-timeline-toggle"))

    expect(onExpandedChange).toHaveBeenCalledWith(false)
    expect(screen.getByTestId("evolution-timeline-periods")).toBeVisible()
  })

  it("does not offer a benchmark without supportsBenchmark", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    expect(screen.queryByTestId("benchmark-selector")).toBeNull()
    expect(screen.queryByTestId("benchmark-summary")).toBeNull()
    expect(api.getBenchmarkHistory).not.toHaveBeenCalled()
    expect(chartValues()).not.toContain("portfolioPct")
  })

  it("does not offer a benchmark for other base currencies", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())

    render(
      <InvestmentEvolutionTimeline
        query={{ ...query, base_currency: "GBP" }}
        currency="GBP"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    expect(screen.queryByTestId("benchmark-selector")).toBeNull()
  })

  it("does not offer a benchmark without index values", async () => {
    setDesktop(true)
    const withoutIndex = indexedTimeline()
    withoutIndex.points = withoutIndex.points.map(point => ({
      ...point,
      index: null,
    }))
    api.getGainsTimeline.mockResolvedValue(withoutIndex)

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    expect(screen.queryByTestId("benchmark-selector")).toBeNull()
  })

  it("compares returns against the chosen benchmark", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    fireEvent.click(await screen.findByTestId("benchmark-selector"))
    fireEvent.click(await screen.findByTestId("benchmark-option-SP500"))

    await waitFor(() =>
      expect(api.getBenchmarkHistory).toHaveBeenCalledWith(
        "SP500",
        "EUR",
        expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
        undefined,
      ),
    )
    expect(api.getGainsTimeline).toHaveBeenCalledTimes(1)
    expect(localStorage.getItem(BENCHMARK_PREFERENCE_KEY)).toBe("SP500")
    await waitFor(() => expect(chartValues()).toContain('"benchmarkPct":0.05'))
    expect(chartValues()).toContain('"portfolioPct":0.1')
    expect(screen.getByTestId("benchmark-selector")).toHaveTextContent(
      "vs S&P 500",
    )
    expect(screen.getByTestId("benchmark-summary-portfolio")).toHaveTextContent(
      "You+10.0%",
    )
    expect(screen.getByTestId("benchmark-summary-benchmark")).toHaveTextContent(
      "S&P 500+5.0%",
    )
    expect(
      screen.getByTestId("benchmark-summary-difference"),
    ).toHaveTextContent("+5.0 pp")

    fireEvent.click(screen.getByTestId("benchmark-info"))
    expect(await screen.findByTestId("benchmark-info-proxy")).toHaveTextContent(
      "S&P 500 is tracked through iShares Core S&P 500 UCITS ETF (Acc) (IE00B5BMR087).",
    )

    fireEvent.click(screen.getByTestId("benchmark-selector"))
    fireEvent.click(await screen.findByTestId("benchmark-option-NONE"))

    await waitFor(() => expect(chartValues()).not.toContain("portfolioPct"))
    expect(screen.queryByTestId("benchmark-summary")).toBeNull()
    expect(localStorage.getItem(BENCHMARK_PREFERENCE_KEY)).toBeNull()
  })

  it("describes gold as the futures price, not a fund", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(
      benchmarkHistory({
        id: "GOLD",
        source: "yahoo+ecb",
        proxy: {
          kind: "FUTURES",
          name: "COMEX gold futures (front month)",
          isin: null,
          ticker: "GC=F",
        },
      }),
    )

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    fireEvent.click(await screen.findByTestId("benchmark-selector"))
    fireEvent.click(await screen.findByTestId("benchmark-option-GOLD"))
    await waitFor(() => expect(chartValues()).toContain("benchmarkPct"))

    fireEvent.click(screen.getByTestId("benchmark-info"))
    expect(await screen.findByTestId("benchmark-info-proxy")).toHaveTextContent(
      "Gold follows the COMEX gold futures price (GC=F).",
    )
  })

  it("leaves out the parentheses of a proxy without identifier", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(
      benchmarkHistory({ proxy: { name: "Some ETF", isin: null } }),
    )

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    fireEvent.click(await screen.findByTestId("benchmark-selector"))
    fireEvent.click(await screen.findByTestId("benchmark-option-SP500"))
    await waitFor(() => expect(chartValues()).toContain("benchmarkPct"))
    fireEvent.click(screen.getByTestId("benchmark-info"))

    expect(
      (await screen.findByTestId("benchmark-info-proxy")).textContent,
    ).toBe("S&P 500 is tracked through Some ETF.")
  })

  it("places the points on a time scale", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue(timeline())

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    await waitFor(() =>
      expect(chartValues()).toContain(`"ts":${new Date(2025, 0, 1).getTime()}`),
    )
  })

  it("keeps the chart and retries when the benchmark fails", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory
      .mockRejectedValueOnce({ code: "BENCHMARK_UNAVAILABLE" })
      .mockResolvedValueOnce(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("benchmark-error")).toHaveTextContent(
      "S&P 500 data is not available right now.",
    )
    expect(screen.getByTestId("evolution-timeline-chart")).toBeVisible()
    expect(chartValues()).toContain('"portfolioPct":0.1')
    expect(chartValues()).not.toContain("benchmarkPct")

    fireEvent.click(screen.getByRole("button", { name: "Retry benchmark" }))

    await waitFor(() => expect(chartValues()).toContain("benchmarkPct"))
    expect(api.getBenchmarkHistory).toHaveBeenCalledTimes(2)
    expect(api.getGainsTimeline).toHaveBeenCalledTimes(1)
    expect(screen.queryByTestId("benchmark-error")).toBeNull()
  })

  it("ends the comparison at the benchmark's last close", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(
      benchmarkHistory({
        last_date: "2025-01-02",
        points: [
          { date: "2025-01-01", value: 480 },
          { date: "2025-01-02", value: 500 },
        ],
      }),
    )

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("benchmark-end")).toHaveTextContent(
      "until Jan 2, 2025",
    )
    expect(screen.getByTestId("benchmark-summary-portfolio")).toHaveTextContent(
      "You0.0%",
    )
    expect(chartValues()).not.toContain("2025-01-03")

    fireEvent.click(screen.getByTestId("benchmark-info"))
    expect(
      await screen.findByText(
        "The comparison ends on Jan 2, 2025, the last day with S&P 500 data.",
      ),
    ).toBeInTheDocument()
  })

  it("ends the comparison at the last day the portfolio was synced", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    const timeline = indexedTimeline()
    api.getGainsTimeline.mockResolvedValue({
      ...timeline,
      observed_until: "2025-01-03",
      points: [
        ...timeline.points,
        { ...timeline.points[1], date: "2025-01-06" },
      ],
    })
    api.getBenchmarkHistory.mockResolvedValue(
      benchmarkHistory({
        last_date: "2025-01-06",
        points: [
          { date: "2025-01-02", value: 500 },
          { date: "2025-01-03", value: 525 },
          { date: "2025-01-06", value: 550 },
        ],
      }),
    )

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    const end = await screen.findByTestId("benchmark-end")
    expect(end).toHaveTextContent("until Jan 3, 2025")
    expect(end).toHaveAttribute("data-reason", "PORTFOLIO_DATA")
    expect(screen.getByTestId("benchmark-summary-benchmark")).toHaveTextContent(
      "+5.0%",
    )
    expect(chartValues()).not.toContain("2025-01-06")

    fireEvent.click(screen.getByTestId("benchmark-info"))
    expect(
      await screen.findByText(
        "The comparison ends on Jan 3, 2025: most of your investments haven't been updated since.",
      ),
    ).toBeInTheDocument()
  })

  it("explains that a period after the last sync cannot be compared", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue({
      ...indexedTimeline(),
      observed_until: "2025-01-02",
    })
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("benchmark-unobserved")).toHaveTextContent(
      "Your investments haven't been updated since Jan 2, 2025",
    )
    expect(screen.queryByTestId("benchmark-no-overlap")).not.toBeInTheDocument()
  })

  it("flags stale benchmark data with its last close", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(
      benchmarkHistory({
        stale: true,
        updated_at: "2024-11-20T05:30:12+00:00",
        last_date: "2024-11-15",
      }),
    )

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("benchmark-stale")).toHaveTextContent(
      "Data as of Nov 15, 2024",
    )
  })

  it("does not fetch the benchmark on mobile until expanded", async () => {
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(api.getGainsTimeline).not.toHaveBeenCalled()
    expect(api.getBenchmarkHistory).not.toHaveBeenCalled()

    fireEvent.click(screen.getByTestId("evolution-timeline-toggle"))

    await waitFor(() => {
      expect(api.getGainsTimeline).toHaveBeenCalledTimes(1)
      expect(api.getBenchmarkHistory).toHaveBeenCalledTimes(1)
    })
    await waitFor(() => expect(chartValues()).toContain("benchmarkPct"))
  })

  it("describes the comparison without a proxy", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory({ proxy: null }))

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    fireEvent.click(await screen.findByTestId("benchmark-info"))

    expect(
      await screen.findByText("Both returns are expressed in EUR."),
    ).toBeVisible()
    expect(screen.queryByTestId("benchmark-info-proxy")).toBeNull()
  })

  it("stops requesting the benchmark for a timeline without index", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    const withoutIndex = indexedTimeline()
    withoutIndex.points = withoutIndex.points.map(point => ({
      ...point,
      index: null,
    }))
    api.getGainsTimeline.mockResolvedValue(withoutIndex)
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    // the first load cannot know yet, so both start in parallel
    expect(api.getBenchmarkHistory).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByTestId("evolution-timeline-period-YTD"))

    await waitFor(() => expect(api.getGainsTimeline).toHaveBeenCalledTimes(2))
    expect(await screen.findByTestId("evolution-timeline-chart")).toBeVisible()
    expect(api.getBenchmarkHistory).toHaveBeenCalledTimes(1)
  })

  it("keeps the failed benchmark out of the chips and the legend", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockRejectedValue({
      code: "BENCHMARK_UNAVAILABLE",
    })

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(await screen.findByTestId("benchmark-error")).toBeVisible()
    expect(screen.getByTestId("benchmark-summary-portfolio")).toBeVisible()
    expect(screen.getByTestId("evolution-legend")).toBeEmptyDOMElement()
    expect(screen.queryByText("S&P 500")).toBeNull()
  })

  it("names the benchmark once, in the chips, while comparing", async () => {
    setDesktop(true)
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    api.getGainsTimeline.mockResolvedValue(indexedTimeline())
    api.getBenchmarkHistory.mockResolvedValue(benchmarkHistory())

    render(
      <InvestmentEvolutionTimeline
        query={query}
        currency="EUR"
        supportsBenchmark
      />,
    )

    expect(
      await screen.findByTestId("benchmark-summary-benchmark"),
    ).toHaveTextContent("S&P 500")
    expect(screen.getAllByText("S&P 500")).toHaveLength(1)
    expect(screen.queryByText("Your investments")).toBeNull()
    expect(screen.getByTestId("evolution-legend")).toBeEmptyDOMElement()
    expect(screen.getByTestId("benchmark-selector")).toHaveAccessibleName(
      "vs S&P 500",
    )
  })

  it("explains the exchange rate warning", async () => {
    setDesktop(true)
    api.getGainsTimeline.mockResolvedValue({
      ...timeline(),
      warnings: ["FX_AT_CURRENT_RATES"],
    })

    render(<InvestmentEvolutionTimeline query={query} currency="EUR" />)

    fireEvent.click(await screen.findByTestId("evolution-timeline-warnings"))

    expect(
      await screen.findByTestId("evolution-warning-FX_AT_CURRENT_RATES"),
    ).toHaveTextContent(
      "Some positions were converted at today's exchange rate.",
    )
  })
})
