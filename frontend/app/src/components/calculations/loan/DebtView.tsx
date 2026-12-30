import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import {
  AXIS_GAP,
  axisWidth,
  ChartTooltip,
  LOAN_COLORS,
  useLoanMoney,
  type LoanChartProps,
} from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { useElementWidth } from "@/hooks/useElementWidth"
import { useI18n } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { LoanSchedule } from "@/types/loanSimulation"
import { axisMarks, formatDuration, groupPeriods } from "@/utils/loanChart"
import { axisTicks } from "@/utils/rentalFinancings"

const RIGHT = 8
const MAX_DOTS = 6
const LOAN_ID = "loan"

interface Series {
  id: string
  label: string
  color: string
  schedule: LoanSchedule
}

/** What is owed over time and, on the same axis, how long each one lasts. */
export function DebtView({
  simulation,
  columns,
  activeId,
  currency,
}: LoanChartProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan
  const { money, tick } = useLoanMoney(currency)
  const [containerRef, width] = useElementWidth<HTMLDivElement>()

  const { loan } = simulation
  const periods = loan.periods ?? []
  const principal = periods[0]
    ? periods[0].outstanding + periods[0].principal
    : 0
  const count = periods.length
  const active = columns.find(column => column.id === activeId)
  const all: Series[] = [
    {
      id: LOAN_ID,
      label: texts.withoutRepayments,
      color: LOAN_COLORS.loan,
      schedule: loan,
    },
    ...columns.map(({ result, ...column }) => ({
      ...column,
      schedule: result,
    })),
  ]
  // the active one is drawn over the rest
  const lines = [...all].sort(
    (a, b) => Number(a.id === activeId) - Number(b.id === activeId),
  )
  const debtAt = ({ schedule }: Series, slot: number) =>
    slot === 0 ? principal : (schedule.periods?.[slot - 1]?.outstanding ?? 0)

  const data = Array.from({ length: count + 1 }, (_, slot) => {
    const debts = Object.fromEntries(
      all.map(series => [
        series.id,
        // once it is paid there is nothing else to draw
        slot > (series.schedule.periods?.length ?? 0)
          ? undefined
          : debtAt(series, slot),
      ]),
    )
    return {
      slot,
      ...debts,
      ...(active && {
        difference: [debts[active.id] ?? 0, debtAt(all[0], slot)],
      }),
    }
  })

  const ticks = axisTicks(0, principal, true)
  const left = axisWidth(ticks.map(tick))
  const marks = axisMarks(
    groupPeriods(periods, "installment", 0),
    "installment",
    Math.max(Math.floor((width - left) / 56), 2),
  )
  const axisText = { fontSize: 11, fill: "hsl(var(--muted-foreground))" }
  const repaidSlots = ({ schedule }: Series) => {
    const slots = (schedule.periods ?? []).flatMap(({ repaid }, index) =>
      repaid > 0 ? [index + 1] : [],
    )
    return slots.length <= MAX_DOTS ? slots : []
  }

  return (
    <div ref={containerRef} className="space-y-4">
      <div className="h-64 sm:h-72" role="img" aria-label={texts.views.debt}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={data}
            margin={{ top: 8, right: RIGHT, left: 0, bottom: 0 }}
          >
            <CartesianGrid vertical={false} stroke="hsl(var(--border))" />
            <XAxis
              dataKey="slot"
              type="number"
              domain={[0, count]}
              ticks={marks.map(mark => mark.slot + 1)}
              tickFormatter={slot => {
                const mark = marks.find(m => m.slot === slot - 1)
                if (!mark) return ""
                return mark.hasMonth
                  ? formatDate(mark.date, locale, {
                      month: "short",
                      year: "2-digit",
                    })
                  : mark.date.slice(0, 4)
              }}
              tick={axisText}
              tickLine={false}
              axisLine={{ stroke: "hsl(var(--muted-foreground))" }}
              interval={0}
            />
            <YAxis
              tick={axisText}
              tickLine={false}
              axisLine={false}
              width={left}
              tickSize={0}
              tickMargin={AXIS_GAP}
              tickFormatter={tick}
              ticks={ticks}
              domain={[0, ticks.at(-1)!]}
            />
            <Tooltip
              cursor={{ stroke: "hsl(var(--muted-foreground))" }}
              content={({ active: isActive, label }) => {
                const slot = Number(label)
                const date =
                  slot === 0 ? simulation.start : periods[slot - 1]?.date
                return isActive && date ? (
                  <ChartTooltip
                    title={`${formatDate(date, locale)} · ${texts.chart.outstanding}`}
                    rows={all.map(series => ({
                      label: series.label,
                      value: money(debtAt(series, slot)),
                      color: series.color,
                    }))}
                    className="max-w-[17rem]"
                  />
                ) : null
              }}
            />
            {active && (
              <Area
                dataKey="difference"
                stroke="none"
                fill={active.color}
                fillOpacity={0.12}
                activeDot={false}
                isAnimationActive={false}
              />
            )}
            {lines.map(series => (
              <Line
                key={series.id}
                dataKey={series.id}
                type="linear"
                stroke={series.color}
                strokeWidth={series.id === activeId ? 2.5 : 2}
                strokeDasharray={
                  series.id === LOAN_ID && columns.length > 0
                    ? "6 4"
                    : undefined
                }
                dot={false}
                activeDot={{
                  r: 4,
                  fill: series.color,
                  stroke: "hsl(var(--card))",
                  strokeWidth: 2,
                }}
                isAnimationActive={false}
              />
            ))}
            {lines.flatMap(series =>
              repaidSlots(series).map(slot => (
                <ReferenceDot
                  key={`${series.id}-${slot}`}
                  x={slot}
                  y={debtAt(series, slot)}
                  r={4.5}
                  fill={series.color}
                  stroke="hsl(var(--card))"
                  strokeWidth={2}
                />
              )),
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {columns.length > 0 && (
        <ul
          className="space-y-3 text-xs sm:text-sm"
          style={{ paddingLeft: left, paddingRight: RIGHT }}
        >
          {all.map(series => {
            const { id, label, color, schedule } = series
            const isSooner = schedule.end < loan.end
            const share = (slots: number) => `${(slots * 100) / count}%`
            return (
              <li key={id}>
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span
                    className={cn(
                      "min-w-0 truncate",
                      id === activeId ? "font-medium" : "text-muted-foreground",
                    )}
                  >
                    <Sensitive>{label}</Sensitive>
                  </span>
                  <span className="whitespace-nowrap">
                    {formatDate(schedule.end, locale, {
                      month: "short",
                      year: "numeric",
                    })}
                    {isSooner && (
                      <span className="text-muted-foreground">
                        {" · "}
                        {texts.sooner.replace(
                          "{time}",
                          formatDuration(schedule.end, loan.end, locale),
                        )}
                      </span>
                    )}
                  </span>
                </div>
                <div className="relative mt-1.5 h-1 rounded-full bg-muted">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: share(schedule.periods?.length ?? 0),
                      backgroundColor: color,
                    }}
                  />
                  {repaidSlots(series).map(slot => (
                    <span
                      key={slot}
                      className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card"
                      style={{ left: share(slot), backgroundColor: color }}
                    />
                  ))}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
