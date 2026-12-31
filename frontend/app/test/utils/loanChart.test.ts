import { describe, expect, it } from "vitest"

import type { LoanPeriod } from "@/types/loanSimulation"
import {
  axisMarks,
  barScale,
  formatDuration,
  formatShortDuration,
  groupPeriods,
  stepsPath,
} from "@/utils/loanChart"

/** Monthly installments of 100, half of them interests. */
const periods = (from: string, count: number): LoanPeriod[] => {
  const [year, month] = from.split("-").map(Number)
  return Array.from({ length: count }, (_, i) => ({
    date: new Date(Date.UTC(year, month - 1 + i, 1)).toISOString().slice(0, 10),
    interests: 50,
    principal: 50,
    repaid: 0,
    fee: 0,
    outstanding: (count - i - 1) * 50,
  }))
}

describe("groupPeriods", () => {
  it("leaves an installment in each place", () => {
    const bars = groupPeriods(periods("2027-11", 3), "installment", 2027)
    expect(bars.map(({ slot }) => slot)).toEqual([0, 1, 2])
  })

  it("adds the ones of each calendar year", () => {
    const rows = periods("2027-11", 14)
    rows[2] = { ...rows[2], repaid: 1000, fee: 10 }

    expect(groupPeriods(rows, "year", 2027)).toEqual([
      {
        slot: 0,
        date: "2027-11-01",
        interests: 100,
        principal: 100,
        repaid: 0,
        fee: 0,
        outstanding: 600,
      },
      {
        slot: 1,
        date: "2028-01-01",
        interests: 600,
        principal: 600,
        repaid: 1000,
        fee: 10,
        outstanding: 0,
      },
    ])
  })
})

describe("barScale", () => {
  const loan = groupPeriods(periods("2027-01", 3), "installment", 2027)
  const repaying = (repaid: number) =>
    loan.map(bar => (bar.slot === 1 ? { ...bar, repaid } : bar))

  it("fits what is paid and a small repayment", () => {
    expect(barScale(loan, [])).toBe(100)
    expect(barScale(loan, [repaying(20)])).toBe(120)
  })

  it("does not let a big repayment crush the installments", () => {
    expect(barScale(loan, [repaying(50000)])).toBeCloseTo(160)
  })

  it("does not let the principal paid at the end crush the interests", () => {
    const interestOnly = loan.map((bar, index) => ({
      ...bar,
      principal: index === 2 ? 100000 : 0,
    }))
    const { interests } = interestOnly[0]

    expect(barScale(interestOnly, [], true)).toBeCloseTo(interests * 1.6)
    const free = interestOnly.map(bar => ({ ...bar, interests: 0 }))
    expect(barScale(free, [], true)).toBe(100000)
  })
})

describe("axisMarks", () => {
  const marks = (from: string, count: number, max: number) =>
    axisMarks(
      groupPeriods(periods(from, count), "installment", 0),
      "installment",
      max,
    )

  it("marks round years of a long loan where they begin", () => {
    expect(marks("2027-01", 300, 6)).toEqual(
      [2030, 2035, 2040, 2045, 2050].map(year => ({
        slot: (year - 2027) * 12,
        date: `${year}-01-01`,
        hasMonth: false,
      })),
    )
  })

  it("marks months of a short one", () => {
    expect(marks("2027-06", 12, 6).map(({ date }) => date)).toEqual([
      "2027-06-01",
      "2027-08-01",
      "2027-10-01",
      "2027-12-01",
      "2028-02-01",
      "2028-04-01",
    ])
  })
})

describe("stepsPath", () => {
  it("joins the bars that are together and leaves out the empty ones", () => {
    const path = stepsPath(
      [
        { slot: 0, from: 0, to: 2 },
        { slot: 1, from: 0, to: 1 },
        { slot: 2, from: 1, to: 1 },
        { slot: 3, from: 0, to: 1 },
      ],
      slot => slot * 10,
      value => 100 - value,
    )

    expect(path.match(/Z/g)).toHaveLength(2)
    expect(path).toContain(
      "M0.00 98.00L10.00 98.00L10.00 99.00L20.00 99.00L20.00 100.00",
    )
  })
})

describe("durations", () => {
  it("are written with years and months at most", () => {
    expect(formatDuration("2048-10-01", "2051-12-01", "en-US")).toBe(
      "3 years and 2 months",
    )
    expect(formatDuration("2050-12-01", "2051-12-01", "en-US")).toBe("1 year")
    expect(formatDuration("2051-11-10", "2051-12-01", "en-US")).toBe("21 days")
  })

  it("use a single unit in a small place", () => {
    expect(formatShortDuration("2048-10-01", "2051-12-01", "en-US")).toBe(
      "3.2 years",
    )
    expect(formatShortDuration("2050-10-01", "2051-12-01", "en-US")).toBe(
      "14 months",
    )
  })
})
