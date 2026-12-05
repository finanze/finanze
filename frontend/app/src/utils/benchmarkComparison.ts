import type {
  BenchmarkComparison,
  BenchmarkComparisonRow,
  BenchmarkCurrency,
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

function isValidBenchmarkValue(value: number | null | undefined): boolean {
  return value != null && Number.isFinite(value) && value > 0
}

/**
 * Compares the portfolio time-weighted return against a benchmark over the
 * window, both rebased at the first date where both have data and ending at
 * the benchmark's last close, so a portfolio day the benchmark has not
 * published yet is never compared against a stale value. The what-if
 * value replays the portfolio's own contributions and withdrawals into the
 * benchmark: W_t = W_{t-1} * B_t / B_{t-1} + (contributions_t - contributions_{t-1}).
 */
export function buildBenchmarkComparison(
  points: GainsTimelinePoint[] | null | undefined,
  benchmark: BenchmarkPoint[] | null | undefined,
  window?: ComparisonWindow,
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
  let previousContributions = 0
  let whatIf = 0

  for (const point of series) {
    if (point.date > lastBenchmarkDate) break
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
          (point.net_contributions - previousContributions),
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
    previousContributions = point.net_contributions
  }

  if (rows.length === 0) return null

  const last = rows[rows.length - 1]
  return {
    startDate: rows[0].date,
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
 * has not published the latest closes yet.
 */
export function getEarlyEndDate(
  comparison: BenchmarkComparison | null,
  portfolioEndDate: string | null | undefined,
): string | null {
  if (!comparison || !portfolioEndDate) return null
  return comparison.summary.endDate < portfolioEndDate
    ? comparison.summary.endDate
    : null
}
