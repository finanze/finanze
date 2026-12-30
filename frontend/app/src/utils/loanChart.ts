import {
  differenceInCalendarDays,
  differenceInMonths,
  parseISO,
} from "date-fns"

import { formatNumber } from "@/lib/formatters"
import type { LoanPeriod } from "@/types/loanSimulation"

export type LoanGrouping = "installment" | "year"

/** An installment, or all the ones of a calendar year. */
export interface LoanBar {
  /** Its place among the ones of the loan as it was. */
  slot: number
  date: string
  interests: number
  principal: number
  repaid: number
  fee: number
  outstanding: number
}

/** Bars of a schedule. A year keeps its place even if it starts later. */
export function groupPeriods(
  periods: LoanPeriod[],
  grouping: LoanGrouping,
  firstYear: number,
): LoanBar[] {
  if (grouping === "installment") {
    return periods.map((period, slot) => ({ ...period, slot }))
  }
  const bars = new Map<number, LoanBar>()
  periods.forEach(period => {
    const slot = Math.max(Number(period.date.slice(0, 4)) - firstYear, 0)
    const bar = bars.get(slot)
    bars.set(slot, {
      slot,
      date: bar?.date ?? period.date,
      interests: (bar?.interests ?? 0) + period.interests,
      principal: (bar?.principal ?? 0) + period.principal,
      repaid: (bar?.repaid ?? 0) + period.repaid,
      fee: (bar?.fee ?? 0) + period.fee,
      outstanding: period.outstanding,
    })
  })
  return [...bars.values()]
}

export const paidIn = (bar: LoanBar | undefined) =>
  bar ? bar.interests + bar.principal : 0

/** How much taller than the installments a repayment may be drawn. */
const MAX_REPAID_HEIGHT = 1.6

/** The same scale for every chart, without letting a big repayment crush it. */
export function barScale(loan: LoanBar[], scenarios: LoanBar[][]) {
  const paid = Math.max(...[loan, ...scenarios].flat().map(paidIn))
  const highest = Math.max(
    paid,
    ...scenarios.flat().map(bar => paidIn(bar) + bar.repaid),
  )
  return Math.min(highest, paid * MAX_REPAID_HEIGHT)
}

interface AxisMark {
  slot: number
  date: string
  hasMonth: boolean
}

const YEAR_STEPS = [1, 2, 5, 10, 20]
const MONTH_STEPS = [1, 2, 3, 4, 6, 12]

/** The first installment of some years, or some months in a short loan. */
export function axisMarks(
  bars: LoanBar[],
  grouping: LoanGrouping,
  maxMarks: number,
): AxisMark[] {
  const firsts = bars.filter(
    ({ date }, index) =>
      index === 0 || date.slice(0, 4) !== bars[index - 1].date.slice(0, 4),
  )
  const months = bars.filter(
    ({ date }, index) =>
      index === 0 || date.slice(0, 7) !== bars[index - 1].date.slice(0, 7),
  )
  if (grouping === "installment" && firsts.length <= 3) {
    const step =
      MONTH_STEPS.find(size => months.length / size <= maxMarks) ??
      Math.ceil(months.length / maxMarks)
    return months
      .filter((_, index) => index % step === 0)
      .map(({ slot, date }) => ({ slot, date, hasMonth: true }))
  }
  const step =
    YEAR_STEPS.find(size => firsts.length / size <= maxMarks) ??
    Math.ceil(firsts.length / maxMarks)
  return firsts
    .filter(
      ({ date }, index) =>
        Number(date.slice(0, 4)) % step === 0 &&
        // the first year may have started long before its first installment
        (grouping === "year" || index > 0 || date.slice(5, 7) === "01"),
    )
    .map(({ slot, date }) => ({ slot, date, hasMonth: false }))
}

export interface BarLayer {
  slot: number
  from: number
  to: number
}

/** The outline of many bars side by side, as a single shape without gaps. */
export function stepsPath(
  layers: BarLayer[],
  x: (slot: number) => number,
  y: (value: number) => number,
) {
  const runs: BarLayer[][] = []
  layers
    .filter(({ from, to }) => to > from)
    .forEach(layer => {
      const run = runs.at(-1)
      if (run && run.at(-1)!.slot === layer.slot - 1) run.push(layer)
      else runs.push([layer])
    })
  const point = (px: number, py: number) => `${px.toFixed(2)} ${py.toFixed(2)}`
  return runs
    .map(run => {
      const top = run.flatMap(({ slot, to }) => [
        point(x(slot), y(to)),
        point(x(slot + 1), y(to)),
      ])
      const bottom = [...run]
        .reverse()
        .flatMap(({ slot, from }) => [
          point(x(slot + 1), y(from)),
          point(x(slot), y(from)),
        ])
      return `M${[...top, ...bottom].join("L")}Z`
    })
    .join("")
}

/** An amount in thousands or millions, as short as an axis needs it. */
export function formatShortAmount(value: number, locale: string) {
  const size = Math.abs(value)
  const [unit, times] =
    size >= 1e6 ? ["M", 1e6] : size >= 1e3 ? ["K", 1e3] : ["", 1]
  return `${formatNumber(value / times, locale, { maximumFractionDigits: 2 })}${unit}`
}

/** The time between two dates in words, with years and months at most. */
export function formatDuration(from: string, to: string, locale: string) {
  const [start, end] = [parseISO(from), parseISO(to)]
  const total = differenceInMonths(end, start)
  const parts: [number, string][] =
    total > 0
      ? [
          [Math.floor(total / 12), "year"],
          [total % 12, "month"],
        ]
      : [[differenceInCalendarDays(end, start), "day"]]
  return new Intl.ListFormat(locale, { type: "conjunction" }).format(
    parts
      .filter(([amount]) => amount !== 0)
      .map(([amount, unit]) =>
        new Intl.NumberFormat(locale, {
          style: "unit",
          unit,
          unitDisplay: "long",
        }).format(amount),
      ),
  )
}

/** The same in a single unit, to fit in a small place. */
export function formatShortDuration(from: string, to: string, locale: string) {
  const months = differenceInMonths(parseISO(to), parseISO(from))
  const inYears = months >= 24
  return new Intl.NumberFormat(locale, {
    style: "unit",
    unit: inYears ? "year" : "month",
    unitDisplay: "long",
    maximumFractionDigits: 1,
  }).format(inYears ? months / 12 : months)
}
