export type BenchmarkId = "SP500" | "MSCI_WORLD" | "GOLD"

export const BENCHMARK_IDS: BenchmarkId[] = ["SP500", "MSCI_WORLD", "GOLD"]

export type BenchmarkCurrency = "EUR" | "USD"

export const BENCHMARK_CURRENCIES: BenchmarkCurrency[] = ["EUR", "USD"]

export interface BenchmarkPoint {
  date: string
  value: number
}

// an accumulating exchange-traded fund (ISIN) or a futures listing (ticker)
export type BenchmarkProxyKind = "FUND" | "FUTURES"

export interface BenchmarkProxy {
  kind?: BenchmarkProxyKind
  name: string
  isin?: string | null
  ticker?: string | null
}

export interface BenchmarkHistory {
  id: BenchmarkId
  currency: BenchmarkCurrency
  source: string
  updated_at: string | null
  stale: boolean
  last_date: string
  proxy: BenchmarkProxy | null
  points: BenchmarkPoint[]
}

export interface ComparisonWindow {
  from?: string
  to?: string
}

// Returns are fractions (0.124 is +12.4%), differences are percentage points.
export interface PortfolioReturnRow {
  date: string
  portfolioPct: number
  portfolioValue: number
}

export interface PortfolioReturns {
  startDate: string
  rows: PortfolioReturnRow[]
  summary: {
    portfolioReturn: number
    portfolioValue: number
    startDate: string
    endDate: string
  }
}

export interface BenchmarkComparisonRow extends PortfolioReturnRow {
  benchmarkPct: number
  whatIfValue: number
}

// The comparison stops at whichever ends first: the benchmark's last close
// or the last day most of the portfolio was actually observed.
export type ComparisonEndReason = "BENCHMARK" | "PORTFOLIO_DATA"

export interface ComparisonEnd {
  date: string
  reason: ComparisonEndReason
}

export interface BenchmarkComparison {
  startDate: string
  endReason: ComparisonEndReason
  rows: BenchmarkComparisonRow[]
  summary: {
    portfolioReturn: number
    benchmarkReturn: number
    differencePp: number
    portfolioValue: number
    whatIfValue: number
    startDate: string
    endDate: string
  }
}

export type ReturnsChartRow = PortfolioReturnRow &
  Partial<Pick<BenchmarkComparisonRow, "benchmarkPct" | "whatIfValue">>
