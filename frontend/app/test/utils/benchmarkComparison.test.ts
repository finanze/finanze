import { describe, expect, it } from "vitest"

import type { BenchmarkPoint } from "@/types/benchmark"
import type { GainsTimelinePoint } from "@/types/gainsTimeline"
import {
  buildBenchmarkComparison,
  buildPortfolioReturns,
  getDelayedStartDate,
  getEarlyEnd,
  getUnobservedSince,
  hasIndexValues,
  isBenchmarkCurrency,
} from "@/utils/benchmarkComparison"

function point(
  date: string,
  index: number | null,
  value: number,
  netContributions: number,
): GainsTimelinePoint {
  return {
    date,
    index,
    value,
    net_contributions: netContributions,
    cost_basis: netContributions,
    gain: value - netContributions,
    period_return: null,
    breakdown: {},
  }
}

function bench(date: string, value: number): BenchmarkPoint {
  return { date, value }
}

describe("buildBenchmarkComparison", () => {
  it("forward-fills the benchmark over weekends and holidays", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-01-02", 100, 1000, 1000),
        point("2026-01-03", 101, 1010, 1000),
        point("2026-01-04", 102, 1020, 1000),
        point("2026-01-05", 104, 1040, 1000),
      ],
      [
        bench("2025-12-31", 40),
        bench("2026-01-02", 50),
        bench("2026-01-05", 55),
      ],
    )

    expect(comparison?.startDate).toBe("2026-01-02")
    expect(comparison?.rows.map(row => row.benchmarkPct)).toEqual([
      0,
      0,
      0,
      expect.closeTo(0.1, 10),
    ])
    expect(comparison?.rows.map(row => row.whatIfValue)).toEqual([
      1000,
      1000,
      1000,
      expect.closeTo(1100, 10),
    ])
  })

  it("prices a weekend start with the last earlier trading day", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-01-09", 100, 900, 900),
        point("2026-01-10", 100, 1000, 1000),
        point("2026-01-12", 110, 1100, 1000),
      ],
      [bench("2026-01-09", 80), bench("2026-01-12", 88)],
      { from: "2026-01-10" },
    )

    expect(comparison?.startDate).toBe("2026-01-10")
    expect(comparison?.rows).toHaveLength(2)
    expect(comparison?.summary.benchmarkReturn).toBeCloseTo(0.1, 10)
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(0.1, 10)
    expect(comparison?.summary.differencePp).toBeCloseTo(0, 10)
  })

  it("starts at the first common date when the benchmark starts later", () => {
    const points = [
      point("2026-01-05", 100, 1000, 1000),
      point("2026-01-06", 105, 1050, 1000),
      point("2026-01-07", 110, 1100, 1000),
      point("2026-01-08", 99, 990, 1000),
    ]
    const comparison = buildBenchmarkComparison(points, [
      bench("2026-01-07", 200),
      bench("2026-01-08", 210),
    ])

    expect(comparison?.startDate).toBe("2026-01-07")
    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-01-07",
      "2026-01-08",
    ])
    expect(comparison?.rows[0].portfolioPct).toBe(0)
    expect(comparison?.rows[0].whatIfValue).toBe(1100)
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(99 / 110 - 1, 10)
    expect(comparison?.summary.benchmarkReturn).toBeCloseTo(0.05, 10)
    expect(comparison?.summary.startDate).toBe("2026-01-07")
    expect(comparison?.summary.endDate).toBe("2026-01-08")

    const portfolio = buildPortfolioReturns(points)
    expect(getDelayedStartDate(comparison, portfolio?.startDate)).toBe(
      "2026-01-07",
    )
  })

  it("slices and rebases both series to the window", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-02-02", 100, 1000, 1000),
        point("2026-02-03", 120, 1200, 1000),
        point("2026-02-04", 132, 1320, 1000),
        point("2026-02-05", 126, 1260, 1000),
        point("2026-02-06", 150, 1500, 1000),
      ],
      [
        bench("2026-02-02", 10),
        bench("2026-02-03", 20),
        bench("2026-02-04", 22),
        bench("2026-02-05", 24),
        bench("2026-02-06", 30),
      ],
      { from: "2026-02-03", to: "2026-02-05" },
    )

    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-02-03",
      "2026-02-04",
      "2026-02-05",
    ])
    expect(comparison?.rows[0]).toMatchObject({
      portfolioPct: 0,
      benchmarkPct: 0,
      portfolioValue: 1200,
      whatIfValue: 1200,
    })
    expect(comparison?.rows[1].portfolioPct).toBeCloseTo(0.1, 10)
    expect(comparison?.rows[1].benchmarkPct).toBeCloseTo(0.1, 10)
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(0.05, 10)
    expect(comparison?.summary.benchmarkReturn).toBeCloseTo(0.2, 10)
    expect(comparison?.summary.differencePp).toBeCloseTo(-15, 10)
    expect(comparison?.summary.whatIfValue).toBeCloseTo(1440, 10)
    expect(comparison?.summary.portfolioValue).toBe(1260)
  })

  it("replays contributions and withdrawals into the benchmark", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-01-05", 100, 1000, 1000),
        point("2026-01-06", 110, 1100, 1000),
        point("2026-01-07", 110, 1600, 1500),
        point("2026-01-08", 110, 1200, 1100),
      ],
      [
        bench("2026-01-05", 50),
        bench("2026-01-06", 55),
        bench("2026-01-07", 60.5),
        bench("2026-01-08", 60.5),
      ],
    )

    const whatIf = comparison?.rows.map(row => row.whatIfValue) ?? []
    expect(whatIf[0]).toBe(1000)
    expect(whatIf[1]).toBeCloseTo(1100, 10)
    expect(whatIf[2]).toBeCloseTo(1710, 10)
    expect(whatIf[3]).toBeCloseTo(1310, 10)
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(0.1, 10)
    expect(comparison?.summary.benchmarkReturn).toBeCloseTo(0.21, 10)
    expect(comparison?.summary.differencePp).toBeCloseTo(-11, 10)
    expect(comparison?.summary.portfolioValue).toBe(1200)
  })

  it("replays the money the portfolio return counts, not its cost", () => {
    // a holding bought long ago for 10000 is first recorded at its 15000 value
    const points = [
      { ...point("2026-01-05", 100, 1000, 1000), net_return_flows: 1000 },
      { ...point("2026-01-06", 100, 16000, 11000), net_return_flows: 16000 },
      { ...point("2026-01-07", 110, 17600, 11000), net_return_flows: 16000 },
    ]

    const comparison = buildBenchmarkComparison(points, [
      bench("2026-01-05", 100),
      bench("2026-01-06", 100),
      bench("2026-01-07", 110),
    ])

    expect(comparison?.rows.map(row => row.whatIfValue)).toEqual([
      1000,
      16000,
      expect.closeTo(17600, 10),
    ])
  })

  it("falls back to net contributions when return flows are missing", () => {
    const points = [
      { ...point("2026-01-05", 100, 1000, 1000), net_return_flows: null },
      { ...point("2026-01-06", 100, 1500, 1500), net_return_flows: null },
    ]

    const comparison = buildBenchmarkComparison(points, [
      bench("2026-01-05", 100),
      bench("2026-01-06", 100),
    ])

    expect(comparison?.rows.map(row => row.whatIfValue)).toEqual([1000, 1500])
  })

  it("never lets the what-if value go negative", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-03-02", 100, 1000, 1000),
        point("2026-03-03", 100, 0, 0),
        point("2026-03-04", 100, 300, 300),
      ],
      [
        bench("2026-03-02", 100),
        bench("2026-03-03", 50),
        bench("2026-03-04", 60),
      ],
    )

    expect(comparison?.rows.map(row => row.whatIfValue)).toEqual([1000, 0, 300])
  })

  it("skips points without an index", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-01-05", null, 1000, 1000),
        point("2026-01-06", 100, 1000, 1000),
        point("2026-01-07", null, 1050, 1000),
        point("2026-01-08", 110, 1100, 1000),
      ],
      [bench("2026-01-05", 10), bench("2026-01-08", 11)],
    )

    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-01-06",
      "2026-01-08",
    ])
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(0.1, 10)
  })

  it("ends at the benchmark's last close instead of reusing it", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-12-02", 100, 1000, 1000),
        point("2026-12-03", 101, 1010, 1000),
        point("2026-12-04", 99, 990, 1000),
      ],
      [bench("2026-12-02", 50), bench("2026-12-03", 51)],
    )

    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-12-02",
      "2026-12-03",
    ])
    expect(comparison?.summary).toEqual(
      expect.objectContaining({
        endDate: "2026-12-03",
        portfolioReturn: expect.closeTo(0.01, 10),
        benchmarkReturn: expect.closeTo(0.02, 10),
        portfolioValue: 1010,
        whatIfValue: expect.closeTo(1020, 10),
      }),
    )
  })

  it("keeps forward-filling gaps before the benchmark's last close", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-12-04", 100, 1000, 1000),
        point("2026-12-05", 100, 1000, 1000),
        point("2026-12-07", 102, 1020, 1000),
      ],
      [
        bench("2026-12-04", 50),
        bench("2026-12-07", 52),
        bench("2026-12-08", 0),
      ],
    )

    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-12-04",
      "2026-12-05",
      "2026-12-07",
    ])
    expect(comparison?.rows[1].benchmarkPct).toBe(0)
  })

  it("returns null when there is nothing to compare", () => {
    const points = [point("2026-01-05", 100, 1000, 1000)]
    const benchmark = [bench("2026-01-05", 10)]

    expect(buildBenchmarkComparison(null, benchmark)).toBeNull()
    expect(buildBenchmarkComparison(undefined, benchmark)).toBeNull()
    expect(buildBenchmarkComparison([], benchmark)).toBeNull()
    expect(buildBenchmarkComparison(points, [])).toBeNull()
    expect(buildBenchmarkComparison(points, null)).toBeNull()
    expect(
      buildBenchmarkComparison(
        [point("2026-01-05", null, 1000, 1000)],
        benchmark,
      ),
    ).toBeNull()
    expect(
      buildBenchmarkComparison(points, [bench("2026-01-06", 10)]),
    ).toBeNull()
    expect(
      buildBenchmarkComparison(points, benchmark, { from: "2026-02-01" }),
    ).toBeNull()
  })
})

describe("buildBenchmarkComparison with observed portfolio data", () => {
  const points = [
    point("2026-11-30", 100, 1000, 1000),
    point("2026-12-01", 102, 1020, 1000),
    point("2026-12-02", 104, 1040, 1000),
    point("2026-12-03", 104, 1040, 1000),
    point("2026-12-04", 104, 1040, 1000),
  ]
  const benchmark = [
    bench("2026-11-30", 10),
    bench("2026-12-01", 10.1),
    bench("2026-12-02", 10.2),
    bench("2026-12-03", 10.5),
    bench("2026-12-04", 11),
  ]

  it("ends at the last observed day instead of comparing carried-forward values", () => {
    const comparison = buildBenchmarkComparison(
      points,
      benchmark,
      undefined,
      "2026-12-02",
    )

    expect(comparison?.endReason).toBe("PORTFOLIO_DATA")
    expect(comparison?.rows.map(row => row.date)).toEqual([
      "2026-11-30",
      "2026-12-01",
      "2026-12-02",
    ])
    expect(comparison?.summary.endDate).toBe("2026-12-02")
    expect(comparison?.summary.portfolioReturn).toBeCloseTo(0.04, 10)
    expect(comparison?.summary.benchmarkReturn).toBeCloseTo(0.02, 10)
  })

  it("keeps the benchmark's last close when the portfolio was observed later", () => {
    const comparison = buildBenchmarkComparison(
      points,
      benchmark.slice(0, 4),
      undefined,
      "2026-12-04",
    )

    expect(comparison?.endReason).toBe("BENCHMARK")
    expect(comparison?.summary.endDate).toBe("2026-12-03")
  })

  it("does not compare a window that starts on or after the last observed day", () => {
    expect(
      buildBenchmarkComparison(
        points,
        benchmark,
        { from: "2026-12-02" },
        "2026-12-02",
      ),
    ).toBeNull()
    expect(
      buildBenchmarkComparison(
        points,
        benchmark,
        { from: "2026-12-03" },
        "2026-12-02",
      ),
    ).toBeNull()
  })
})

describe("buildPortfolioReturns", () => {
  it("rebases the index to the first point of the window", () => {
    const returns = buildPortfolioReturns(
      [
        point("2026-01-05", 100, 1000, 1000),
        point("2026-01-06", 125, 1250, 1000),
        point("2026-01-07", 150, 1500, 1000),
      ],
      { from: "2026-01-06" },
    )

    expect(returns?.startDate).toBe("2026-01-06")
    expect(returns?.rows.map(row => row.portfolioPct)).toEqual([
      0,
      expect.closeTo(0.2, 10),
    ])
    expect(returns?.summary).toEqual({
      portfolioReturn: expect.closeTo(0.2, 10),
      portfolioValue: 1500,
      startDate: "2026-01-06",
      endDate: "2026-01-07",
    })
  })

  it("returns null without index values", () => {
    expect(buildPortfolioReturns(null)).toBeNull()
    expect(buildPortfolioReturns([])).toBeNull()
    expect(
      buildPortfolioReturns([point("2026-01-05", null, 1000, 1000)]),
    ).toBeNull()
  })
})

describe("helpers", () => {
  it("only reports a delayed start when the comparison starts later", () => {
    const comparison = buildBenchmarkComparison(
      [point("2026-01-05", 100, 1000, 1000)],
      [bench("2026-01-05", 10)],
    )

    expect(getDelayedStartDate(comparison, "2026-01-05")).toBeNull()
    expect(getDelayedStartDate(null, "2026-01-05")).toBeNull()
    expect(getDelayedStartDate(comparison, null)).toBeNull()
  })

  it("only reports an early end when the portfolio goes further", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-12-03", 100, 1000, 1000),
        point("2026-12-04", 99, 990, 1000),
      ],
      [bench("2026-12-03", 10)],
    )

    expect(getEarlyEnd(comparison, "2026-12-04")).toEqual({
      date: "2026-12-03",
      reason: "BENCHMARK",
    })
    expect(getEarlyEnd(comparison, "2026-12-03")).toBeNull()
    expect(getEarlyEnd(null, "2026-12-04")).toBeNull()
    expect(getEarlyEnd(comparison, null)).toBeNull()
  })

  it("reports an early end caused by unsynced portfolio data", () => {
    const comparison = buildBenchmarkComparison(
      [
        point("2026-12-01", 100, 1000, 1000),
        point("2026-12-02", 101, 1010, 1000),
        point("2026-12-03", 101, 1010, 1000),
      ],
      [bench("2026-12-01", 10), bench("2026-12-03", 11)],
      undefined,
      "2026-12-02",
    )

    expect(getEarlyEnd(comparison, "2026-12-03")).toEqual({
      date: "2026-12-02",
      reason: "PORTFOLIO_DATA",
    })
  })

  it("only reports an unobserved window when it holds no comparable days", () => {
    const points = [
      point("2026-12-01", 100, 1000, 1000),
      point("2026-12-02", 101, 1010, 1000),
      point("2026-12-03", 101, 1010, 1000),
    ]

    expect(
      getUnobservedSince(points, { from: "2026-12-02" }, "2026-12-02"),
    ).toBe("2026-12-02")
    expect(
      getUnobservedSince(points, { from: "2026-12-03" }, "2026-12-02"),
    ).toBe("2026-12-02")
    expect(getUnobservedSince(points, undefined, "2026-12-02")).toBeNull()
    expect(getUnobservedSince(points, undefined, "2026-12-03")).toBeNull()
    expect(getUnobservedSince(points, undefined, null)).toBeNull()
  })

  it("detects index values and supported currencies", () => {
    expect(hasIndexValues(null)).toBe(false)
    expect(hasIndexValues([point("2026-01-05", null, 1, 1)])).toBe(false)
    expect(hasIndexValues([point("2026-01-05", 100, 1, 1)])).toBe(true)
    expect(isBenchmarkCurrency("EUR")).toBe(true)
    expect(isBenchmarkCurrency("USD")).toBe(true)
    expect(isBenchmarkCurrency("GBP")).toBe(false)
    expect(isBenchmarkCurrency(undefined)).toBe(false)
  })
})
