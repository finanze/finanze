import { useEffect, useId, useState, type PointerEvent } from "react"

import {
  ChartTooltip,
  LOAN_COLORS,
  useLoanMoney,
  type TooltipRow,
} from "@/components/calculations/loan/chartParts"
import { useElementWidth } from "@/hooks/useElementWidth"
import { useI18n } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import { AXIS_GAP, axisWidth } from "@/utils/chartAxis"
import {
  axisMarks,
  paidIn,
  stepsPath,
  type BarLayer,
  type LoanBar,
  type LoanGrouping,
} from "@/utils/loanChart"
import { axisTicks } from "@/utils/rentalFinancings"

const CARD = "hsl(var(--card))"
const TOP = 20
const BOTTOM = 24
const RIGHT = 4
/** Under this width the bars are drawn as a single shape. */
const MIN_BAR_WIDTH = 5
const MAX_BAR_WIDTH = 28
const MIN_REPAID_WIDTH = 4
/** With more than these there is no room to write each one. */
const MAX_REPAID_LABELS = 3
const MAX_REPAID_MARKS = 12
/** Closer than this the gaps between years would hide the installments. */
const MIN_YEAR_WIDTH = 8
/** What is not worth drawing, as a share of the height. */
const NEGLIGIBLE = 0.004

interface InstallmentsChartProps {
  title: string
  /** The ones of the loan as it was, which set the width. */
  loan: LoanBar[]
  /** The ones of a scenario, if it is not the loan itself. */
  scenario?: { bars: LoanBar[]; color: string }
  grouping: LoanGrouping
  /** Where the scale ends, the same in every chart. */
  top: number
  currency: string
  height: number
}

/**
 * What is paid in each installment, or each year: interests and principal, with
 * what is repaid on top, and what is no longer paid as a shadow.
 */
export function InstallmentsChart({
  title,
  loan,
  scenario,
  grouping,
  top,
  currency,
  height,
}: InstallmentsChartProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan
  const { money, drawn, tick } = useLoanMoney(currency)
  const [containerRef, width] = useElementWidth<HTMLDivElement>()
  const [pointed, setPointed] = useState<number | null>(null)
  const patternId = `no-longer-paid-${useId().replace(/\W/g, "")}`

  useEffect(() => {
    if (pointed === null) return
    const clear = (event: globalThis.PointerEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setPointed(null)
      }
    }
    document.addEventListener("pointerdown", clear)
    return () => document.removeEventListener("pointerdown", clear)
  }, [pointed === null, containerRef])

  const bars = scenario?.bars ?? loan
  const color = scenario?.color ?? LOAN_COLORS.loan
  const slots = (loan.at(-1)?.slot ?? 0) + 1
  const bySlot = new Map(bars.map(bar => [bar.slot, bar]))
  const loanBySlot = new Map(loan.map(bar => [bar.slot, bar]))

  const ticks = axisTicks(0, top).slice(0, 7)
  const left = axisWidth(ticks.map(tick))
  const plotWidth = Math.max(width - left - RIGHT, 0)
  const band = plotWidth / slots
  const base = height - BOTTOM
  const x = (slot: number) => left + band * slot
  const y = (value: number) =>
    TOP + (base - TOP) * (1 - Math.min(value, top) / top)

  const isSolid = band < MIN_BAR_WIDTH
  const barWidth = Math.min(band - (band >= 8 ? 2 : 1), MAX_BAR_WIDTH)
  const layer = (
    from: (bar: LoanBar) => number,
    to: (bar: LoanBar) => number,
    source = bars,
  ): BarLayer[] =>
    source.map(bar => ({ slot: bar.slot, from: from(bar), to: to(bar) }))

  const repaidBars = bars.filter(bar => bar.repaid > 0)
  // the principal of an interest-only loan, paid with its last installment
  const outgrown = bars.filter(bar => paidIn(bar) > top)
  const areMarks = isSolid && repaidBars.length <= MAX_REPAID_MARKS
  const paid = layer(
    () => 0,
    bar => bar.interests,
  )
  const layers = [
    // the colours let what is behind them through
    { fill: CARD, items: layer(() => 0, paidIn) },
    { fill: LOAN_COLORS.interests, items: paid },
    { fill: LOAN_COLORS.principal, items: layer(bar => bar.interests, paidIn) },
    ...(scenario && !areMarks
      ? [
          {
            fill: scenario.color,
            items: layer(paidIn, bar => paidIn(bar) + bar.repaid),
          },
        ]
      : []),
    ...(scenario
      ? [
          {
            fill: `url(#${patternId})`,
            items: loan.flatMap(bar => {
              const now = bySlot.get(bar.slot)
              const from = paidIn(now) + (areMarks ? 0 : (now?.repaid ?? 0))
              return paidIn(bar) - from > top * NEGLIGIBLE
                ? [{ slot: bar.slot, from, to: paidIn(bar) }]
                : []
            }),
          },
        ]
      : []),
  ]

  const years = loan.flatMap(({ slot, date }, index) =>
    index > 0 && date.slice(0, 4) !== loan[index - 1].date.slice(0, 4)
      ? [slot]
      : [],
  )

  const point = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const slot = Math.floor((event.clientX - box.left - left) / band)
    setPointed(slot >= 0 && slot < slots ? slot : null)
  }

  const describe = (slot: number) => {
    const bar = bySlot.get(slot)
    const before = loanBySlot.get(slot)
    const date = (bar ?? before)?.date
    if (!date) return null
    const rows: TooltipRow[] = [
      ...(bar
        ? [
            {
              label:
                texts.chart[
                  grouping === "year" ? "installments" : "installment"
                ],
              value: money(paidIn(bar), 2),
            },
            {
              label: texts.chart.interests,
              value: money(bar.interests, 2),
              color: LOAN_COLORS.interests,
            },
            {
              label: texts.chart.principal,
              value: money(bar.principal, 2),
              color: LOAN_COLORS.principal,
            },
          ]
        : []),
      ...(bar?.repaid
        ? [{ label: texts.chart.repaid, value: money(bar.repaid, 2), color }]
        : []),
      ...(bar?.fee
        ? [{ label: texts.chart.fee, value: money(bar.fee, 2) }]
        : []),
      ...(scenario
        ? [{ label: texts.chart.before, value: money(paidIn(before), 2) }]
        : []),
      { label: texts.chart.outstanding, value: money(bar?.outstanding ?? 0) },
    ]
    return {
      title:
        grouping === "year"
          ? date.slice(0, 4)
          : `${texts.chart.number.replace("{number}", String(slot + 1))} · ${formatDate(date, locale)}`,
      rows,
    }
  }
  const tooltip = pointed === null ? null : describe(pointed)
  const pointedX = pointed === null ? 0 : x(pointed + 0.5)

  return (
    <div ref={containerRef} className="relative" style={{ height }}>
      {width > 0 && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={title}
          className="block touch-pan-y select-none text-[11px]"
          onPointerDown={point}
          onPointerMove={point}
          onPointerLeave={event => {
            if (event.pointerType === "mouse") setPointed(null)
          }}
        >
          <defs>
            <pattern
              id={patternId}
              width={5}
              height={5}
              patternUnits="userSpaceOnUse"
              patternTransform="rotate(45)"
            >
              <rect
                width={1.2}
                height={5}
                fill="hsl(var(--muted-foreground))"
                opacity={0.6}
              />
            </pattern>
          </defs>
          {ticks.map(value => (
            <g key={value}>
              <line
                x1={left}
                x2={width - RIGHT}
                y1={y(value)}
                y2={y(value)}
                stroke="hsl(var(--border))"
              />
              <text
                x={left - AXIS_GAP}
                y={y(value) + 4}
                textAnchor="end"
                fill="hsl(var(--muted-foreground))"
              >
                {tick(value)}
              </text>
            </g>
          ))}
          {axisMarks(
            loan,
            grouping,
            Math.max(Math.floor(plotWidth / 52), 2),
          ).map(({ slot, date, hasMonth }) => (
            <text
              key={slot}
              x={Math.min(Math.max(x(slot + 0.5), left + 12), width - 16)}
              y={height - 6}
              textAnchor="middle"
              fill="hsl(var(--muted-foreground))"
            >
              {hasMonth
                ? formatDate(date, locale, {
                    month: "short",
                    year: "2-digit",
                  })
                : date.slice(0, 4)}
            </text>
          ))}

          {pointed !== null && (
            <rect
              x={pointedX - Math.max(band, 2) / 2}
              y={TOP}
              width={Math.max(band, 2)}
              height={base - TOP}
              fill="hsl(var(--foreground))"
              opacity={0.1}
            />
          )}

          {layers.map(({ fill, items }) =>
            isSolid ? (
              <path key={fill} d={stepsPath(items, x, y)} fill={fill} />
            ) : (
              <g key={fill} fill={fill}>
                {items
                  .filter(({ from, to }) => to > from)
                  .map(({ slot, from, to }) => (
                    <rect
                      key={slot}
                      x={x(slot) + (band - barWidth) / 2}
                      y={y(to)}
                      width={barWidth}
                      height={Math.max(y(from) - y(to), 0.5)}
                    />
                  ))}
              </g>
            ),
          )}

          {isSolid &&
            band * (slots / years.length) >= MIN_YEAR_WIDTH &&
            years.map(slot => (
              <line
                key={slot}
                x1={x(slot)}
                x2={x(slot)}
                y1={TOP}
                y2={base}
                stroke={CARD}
              />
            ))}

          {scenario &&
            repaidBars.map(bar => {
              const total = paidIn(bar) + bar.repaid
              const markWidth = areMarks ? MIN_REPAID_WIDTH : barWidth
              const middle = x(bar.slot + 0.5)
              return (
                <g key={bar.slot}>
                  {areMarks && (
                    <rect
                      x={middle - markWidth / 2}
                      y={y(total)}
                      width={markWidth}
                      height={y(paidIn(bar)) - y(total)}
                      fill={scenario.color}
                    />
                  )}
                  {total > top && (isSolid ? areMarks : true) && (
                    <BreakMark middle={middle} width={markWidth} />
                  )}
                  {repaidBars.length <= MAX_REPAID_LABELS && (
                    <text
                      x={Math.min(Math.max(middle, left + 26), width - 30)}
                      y={y(total) - 6}
                      textAnchor="middle"
                      fill="hsl(var(--foreground))"
                      className="font-medium"
                    >
                      {drawn(bar.repaid)}
                    </text>
                  )}
                </g>
              )
            })}

          {outgrown.map(bar => {
            const markWidth = isSolid ? MIN_REPAID_WIDTH : barWidth
            const middle = isSolid
              ? x(bar.slot + 1) - markWidth / 2
              : x(bar.slot + 0.5)
            return (
              <g key={bar.slot}>
                {isSolid && (
                  <rect
                    x={middle - markWidth / 2}
                    y={y(top)}
                    width={markWidth}
                    height={y(bar.interests) - y(top)}
                    fill={LOAN_COLORS.loan}
                  />
                )}
                <BreakMark middle={middle} width={markWidth} />
                <text
                  x={width - RIGHT}
                  y={y(top) - 6}
                  textAnchor="end"
                  fill="hsl(var(--foreground))"
                  className="font-medium"
                >
                  {drawn(bar.principal)}
                </text>
              </g>
            )
          })}

          <line
            x1={left}
            x2={width - RIGHT}
            y1={base}
            y2={base}
            stroke="hsl(var(--muted-foreground))"
          />
        </svg>
      )}
      {tooltip && (
        <div
          className="pointer-events-none absolute top-1 z-10 w-max max-w-[15rem]"
          style={
            pointedX > width / 2
              ? { right: width - pointedX + 10 }
              : { left: pointedX + 10 }
          }
        >
          <ChartTooltip {...tooltip} />
        </div>
      )}
    </div>
  )
}

/** Says that a bar is taller than what is drawn. */
function BreakMark({ middle, width }: { middle: number; width: number }) {
  return (
    <path
      d={[8, 12]
        .map(
          gap =>
            `M${middle - width / 2 - 2} ${TOP + gap + 2}L${middle + width / 2 + 2} ${TOP + gap - 2}`,
        )
        .join("")}
      stroke={CARD}
      strokeWidth={1.6}
    />
  )
}
