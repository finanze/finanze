import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import {
  ChartTooltip,
  useLoanMoney,
  type LoanChartProps,
} from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { Slider } from "@/components/ui/Slider"
import { useI18n } from "@/i18n"
import { formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { AXIS_GAP, AXIS_TEXT, axisWidth } from "@/utils/chartAxis"
import { returnIndex, type returnScale } from "@/utils/loanCalculation"
import { axisTicks } from "@/utils/rentalFinancings"

const GOOD = "hsl(142 71% 40%)"
const BAD = "hsl(0 72% 51%)"
/** What is lost beyond this many times what can be won is left out. */
const MAX_LOSS_TIMES = 1.7

interface WorthViewProps extends LoanChartProps {
  scale: ReturnType<typeof returnScale>
  expectedReturn: number
  onExpectedReturnChange: (value: number) => void
}

/** How much is won or lost by repaying, by what the money would yield instead. */
export function WorthView({
  columns,
  activeId,
  currency,
  scale,
  expectedReturn,
  onExpectedReturnChange,
}: WorthViewProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan.worth
  const { money, tick } = useLoanMoney(currency)

  const { max, step, values } = scale
  const index = returnIndex(scale, expectedReturn)
  const chosen = values[index]
  const percent = (value: number, decimals = 0) =>
    formatNumber(value / 100, locale, {
      style: "percent",
      minimumFractionDigits: decimals,
      maximumFractionDigits: 2,
    })

  // while the ones of other rates arrive there may be fewer
  const data = values.flatMap((value, i) =>
    columns.every(({ result }) => result.advantages[i] !== undefined)
      ? [
          {
            value,
            ...Object.fromEntries(
              columns.map(({ id, result }) => [id, result.advantages[i]]),
            ),
          },
        ]
      : [],
  )
  const advantages = columns.flatMap(({ result }) => result.advantages)
  const highest = Math.max(0, ...advantages)
  const lowest = Math.min(0, ...advantages)
  const floor = highest > 0 ? -MAX_LOSS_TIMES * highest : lowest
  const ticks = axisTicks(Math.max(lowest, floor), highest, true)
  const [bottom, top] = [ticks[0], ticks.at(-1)!]
  const signed = (value: number) =>
    `${value > 0 ? "+" : value < 0 ? "−" : ""}${money(Math.abs(value))}`

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div className="flex items-baseline justify-between gap-3 text-sm">
          <span id="loan-expected-return">{texts.expectedReturn}</span>
          <span className="shrink-0 text-base font-semibold tabular-nums">
            {percent(chosen, 1)}
          </span>
        </div>
        <Slider
          value={chosen}
          onValueChange={onExpectedReturnChange}
          min={0}
          max={max}
          step={step}
          showValue={false}
          aria-labelledby="loan-expected-return"
        />
      </div>

      <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
        {columns.map(({ id, label, color, result }) => {
          const advantage = result.advantages[index] ?? 0
          return (
            <li
              key={id}
              className="flex items-start gap-2 text-sm leading-tight"
            >
              <span
                className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: color }}
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate">
                  <Sensitive>{label}</Sensitive>
                </span>
                <span className="text-xs text-muted-foreground">
                  {advantage >= 0 ? texts.betterToRepay : texts.betterToInvest}
                </span>
              </span>
              <span
                className={cn(
                  "shrink-0 font-semibold tabular-nums",
                  advantage >= 0
                    ? "text-green-600 dark:text-green-400"
                    : "text-red-600 dark:text-red-400",
                )}
              >
                <Sensitive>{signed(advantage)}</Sensitive>
              </span>
            </li>
          )
        })}
      </ul>

      <div className="h-64 sm:h-72" role="img" aria-label={texts.title}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={data}
            margin={{ top: 8, right: 12, left: 0, bottom: 0 }}
          >
            {top > 0 && (
              <ReferenceArea
                y1={0}
                y2={top}
                fill={GOOD}
                fillOpacity={0.07}
                label={{
                  value: texts.repay,
                  position: "insideTopRight",
                  fontSize: 12,
                  fill: "hsl(var(--foreground))",
                }}
              />
            )}
            {bottom < 0 && (
              <ReferenceArea
                y1={bottom}
                y2={0}
                fill={BAD}
                fillOpacity={0.06}
                label={{
                  value: texts.invest,
                  position: "insideBottomLeft",
                  fontSize: 12,
                  fill: "hsl(var(--foreground))",
                }}
              />
            )}
            <CartesianGrid vertical={false} stroke="hsl(var(--border))" />
            <XAxis
              dataKey="value"
              type="number"
              domain={[0, max]}
              ticks={axisTicks(0, max)}
              tickFormatter={value => percent(value)}
              tick={AXIS_TEXT}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              tick={AXIS_TEXT}
              tickLine={false}
              axisLine={false}
              width={axisWidth(ticks.map(tick))}
              tickSize={0}
              tickMargin={AXIS_GAP}
              tickFormatter={tick}
              ticks={ticks}
              domain={[bottom, top]}
              allowDataOverflow
            />
            <ReferenceLine y={0} stroke="hsl(var(--muted-foreground))" />
            <ReferenceLine x={chosen} stroke="hsl(var(--foreground))" />
            <Tooltip
              cursor={{
                stroke: "hsl(var(--muted-foreground))",
                strokeDasharray: "3 3",
              }}
              content={({ active, label }) => {
                const i = returnIndex(scale, Number(label))
                return active ? (
                  <ChartTooltip
                    title={texts.ifYields.replace(
                      "{rate}",
                      percent(values[i], 1),
                    )}
                    rows={columns.map(column => ({
                      label: column.label,
                      value: signed(column.result.advantages[i] ?? 0),
                      color: column.color,
                    }))}
                    className="max-w-[17rem]"
                  />
                ) : null
              }}
            />
            {columns.map(({ id, color }) => (
              <Line
                key={id}
                dataKey={id}
                type="linear"
                stroke={color}
                strokeWidth={id === activeId ? 2.5 : 2}
                dot={false}
                activeDot={{
                  r: 4,
                  fill: color,
                  stroke: "hsl(var(--card))",
                  strokeWidth: 2,
                }}
                isAnimationActive={false}
              />
            ))}
            {columns.flatMap(({ id, color, result }) => {
              const advantage = result.advantages[index]
              return advantage !== undefined && advantage >= bottom
                ? [
                    <ReferenceDot
                      key={id}
                      x={chosen}
                      y={advantage}
                      r={4.5}
                      fill={color}
                      stroke="hsl(var(--card))"
                      strokeWidth={2}
                    />,
                  ]
                : []
            })}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="text-xs text-muted-foreground">{texts.withoutDeductions}</p>
    </div>
  )
}
