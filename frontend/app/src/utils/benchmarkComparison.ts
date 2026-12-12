import type {
  BenchmarkComparison,
  BenchmarkComparisonRow,
  BenchmarkCurrency,
  ComparisonEnd,
  ComparisonEndReason,
  BenchmarkPoint,
  ComparisonWindow,
  PortfolioReturnRow,
  PortfolioReturns,
} from "@/types/benchmark"
import { BENCHMARK_CURRENCIES } from "@/types/benchmark"
import type { GainsTimelinePoint } from "@/types/gainsTimeline"

type IndexedPoint = GainsTimelinePoint & { index: number }

export function isBenchmarkCurrency(
  currency: string | null | undefined,
): currency is BenchmarkCurrency {
  return BENCHMARK_CURRENCIES.includes(currency as BenchmarkCurrency)
}

export function hasIndexValues(points: GainsTimelinePoint[] | null): boolean {
  return Boolean(points?.some(point => point.index != null))
}

function indexedPointsInWindow(
  points: GainsTimelinePoint[] | null | undefined,
  window?: ComparisonWindow,
): IndexedPoint[] {
  if (!points?.length) return []
  return points.filter(
    (point): point is IndexedPoint =>
      point.index != null &&
      Number.isFinite(point.index) &&
      (!window?.from || point.date >= window.from) &&
      (!window?.to || point.date <= window.to),
  )
}

/**
 * Time-weighted return of the portfolio rebased to the first point of the window.
 */
export function buildPortfolioReturns(
  points: GainsTimelinePoint[] | null | undefined,
  window?: ComparisonWindow,
): PortfolioReturns | null {
  const series = indexedPointsInWindow(points, window)
  const startPosition = series.findIndex(point => point.index > 0)
  if (startPosition === -1) return null

  const startIndex = series[startPosition].index
  const rows: PortfolioReturnRow[] = series.slice(startPosition).map(point => ({
    date: point.date,
    portfolioPct: point.index / startIndex - 1,
    portfolioValue: point.value,
  }))
  const last = rows[rows.length - 1]

  return {
    startDate: rows[0].date,
    rows,
    summary: {
      portfolioReturn: last.portfolioPct,
      portfolioValue: last.portfolioValue,
      startDate: rows[0].date,
      endDate: last.date,
    },
  }
}

/**
 * Money in and out of the portfolio as its own return counts it. Holdings first
 * recorded without trades enter it at market value, so replaying their cost
 * into the benchmark would hand the portfolio their earlier gain on day one.
 */
function returnFlows(point: GainsTimelinePoint): number {
  return point.net_return_flows ?? point.net_contributions
}

function isValidBenchmarkValue(value: number | null | undefined): boolean {
  return value != null && Number.isFinite(value) && value > 0
}

/**
 * Compares the portfolio time-weighted return against a benchmark over the
 * window, both rebased at the first date where both have data. It ends at the
 * benchmark's last close, so a portfolio day the benchmark has not published
 * yet is never compared against a stale value, or earlier at `observedUntil`,
 * past which the portfolio only carries forward its last synced values. The what-if
 * value replays the portfolio's own contributions and withdrawals, as its return
 * counts them, into the benchmark: W_t = W_{t-1} * B_t / B_{t-1} + (flows_t - flows_{t-1}).
 */
export function buildBenchmarkComparison(
  points: GainsTimelinePoint[] | null | undefined,
  benchmark: BenchmarkPoint[] | null | undefined,
  window?: ComparisonWindow,
  observedUntil?: string | null,
): BenchmarkComparison | null {
  const series = indexedPointsInWindow(points, window)
  if (series.length === 0 || !benchmark?.length) return null

  let lastBenchmarkDate: string | null = null
  for (let i = benchmark.length - 1; i >= 0; i--) {
    if (isValidBenchmarkValue(benchmark[i].value)) {
      lastBenchmarkDate = benchmark[i].date
      break
    }
  }
  if (lastBenchmarkDate === null) return null
  const endReason: ComparisonEndReason =
    observedUntil && observedUntil < lastBenchmarkDate
      ? "PORTFOLIO_DATA"
      : "BENCHMARK"
  const endDate =
    endReason === "PORTFOLIO_DATA" && observedUntil
      ? observedUntil
      : lastBenchmarkDate

  let cursor = -1
  // both series are ascending, so a single forward pass aligns them
  const benchmarkValueAt = (date: string): number | null => {
    while (
      cursor + 1 < benchmark.length &&
      benchmark[cursor + 1].date <= date
    ) {
      cursor++
    }
    const value = cursor >= 0 ? benchmark[cursor].value : null
    return isValidBenchmarkValue(value) ? value : null
  }

  const rows: BenchmarkComparisonRow[] = []
  let startIndex = 0
  let startBenchmark = 0
  let previousBenchmark = 0
  let previousFlows = 0
  let whatIf = 0

  for (const point of series) {
    if (point.date > endDate) break
    const benchmarkValue = benchmarkValueAt(point.date)

    if (rows.length === 0) {
      if (benchmarkValue == null || !(point.index > 0)) continue
      startIndex = point.index
      startBenchmark = benchmarkValue
      whatIf = Math.max(0, point.value)
    } else {
      const current = benchmarkValue ?? previousBenchmark
      whatIf = Math.max(
        0,
        (whatIf * current) / previousBenchmark +
          (returnFlows(point) - previousFlows),
      )
    }

    const current = benchmarkValue ?? previousBenchmark
    rows.push({
      date: point.date,
      portfolioPct: point.index / startIndex - 1,
      benchmarkPct: current / startBenchmark - 1,
      portfolioValue: point.value,
      whatIfValue: whatIf,
    })
    previousBenchmark = current
    previousFlows = returnFlows(point)
  }

  // a single observed day is no comparison, only the carried-forward tail
  if (rows.length === 0 || (endReason === "PORTFOLIO_DATA" && rows.length < 2))
    return null

  const last = rows[rows.length - 1]
  return {
    startDate: rows[0].date,
    endReason,
    rows,
    summary: {
      portfolioReturn: last.portfolioPct,
      benchmarkReturn: last.benchmarkPct,
      differencePp: (last.portfolioPct - last.benchmarkPct) * 100,
      portfolioValue: last.portfolioValue,
      whatIfValue: last.whatIfValue,
      startDate: rows[0].date,
      endDate: last.date,
    },
  }
}

/**
 * The comparison starts later than the user's own series when the benchmark
 * has no data yet for the first dates of the window.
 */
export function getDelayedStartDate(
  comparison: BenchmarkComparison | null,
  portfolioStartDate: string | null | undefined,
): string | null {
  if (!comparison || !portfolioStartDate) return null
  return comparison.startDate > portfolioStartDate ? comparison.startDate : null
}

/**
 * The comparison ends earlier than the user's own series when the benchmark
 * has not published the latest closes yet or the portfolio has not been
 * synced since.
 */
export function getEarlyEnd(
  comparison: BenchmarkComparison | null,
  portfolioEndDate: string | null | undefined,
): ComparisonEnd | null {
  if (!comparison || !portfolioEndDate) return null
  return comparison.summary.endDate < portfolioEndDate
    ? { date: comparison.summary.endDate, reason: comparison.endReason }
    : null
}

/**
 * The window cannot be compared because the portfolio was last observed
 * before it, so all it holds are carried-forward values.
 */
export function getUnobservedSince(
  points: GainsTimelinePoint[] | null | undefined,
  window: ComparisonWindow | undefined,
  observedUntil: string | null | undefined,
): string | null {
  if (!observedUntil) return null
  const series = indexedPointsInWindow(points, window)
  if (series.length === 0 || series[series.length - 1].date <= observedUntil)
    return null
  const observed = series.filter(point => point.date <= observedUntil).length
  return observed < 2 ? observedUntil : null
}
