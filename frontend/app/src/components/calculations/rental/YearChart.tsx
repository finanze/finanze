import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import { Sensitive } from "@/components/ui/Sensitive"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import { axisTicks } from "@/utils/rentalFinancings"

const TICK_CHARACTER_WIDTH = 7
const BASELINE = "baseline"

export interface YearLine {
  id: string
  label: string
  color: string
  isDashed?: boolean
  /** One for each year, from the first one. */
  values: (number | null)[]
}

interface YearChartProps {
  title: string
  lines: YearLine[]
  formatValue: (value: number) => string
  formatTick: (value: number) => string
  /** What is below goes out of the chart, so the rest can be told apart. */
  floor?: number
  className?: string
}

export function YearChart({
  title,
  lines,
  formatValue,
  formatTick,
  floor = -Infinity,
  className,
}: YearChartProps) {
  const { t } = useI18n()
  const { mode } = useDataDisplayMode()

  const years = Math.max(...lines.map(line => line.values.length))
  const data = Array.from({ length: years }, (_, index) => ({
    year: index + 1,
    [BASELINE]: 0,
    ...Object.fromEntries(
      lines.map(({ id, values }) => [id, values[index] ?? undefined]),
    ),
  }))
  const tickText = (value: number) =>
    mode === DataDisplayMode.PRIVATE ? "••••" : formatTick(value)
  const values = lines.flatMap(line =>
    line.values.filter(value => value !== null),
  )
  const lowest = Math.min(...values, 0)
  const ticks = axisTicks(Math.max(lowest, floor), Math.max(...values, 0), true)
  // some languages do not shorten the thousands, and a cut label would be read
  // as another amount
  const longestTick = Math.max(...ticks.map(value => tickText(value).length))
  const tick = { fontSize: 12, fill: "hsl(var(--muted-foreground))" }

  return (
    <div className={cn("h-64", className)} role="img" aria-label={title}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart
          data={data}
          margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
        >
          <CartesianGrid vertical={false} stroke="hsl(var(--border))" />
          <XAxis
            dataKey="year"
            tick={tick}
            tickLine={false}
            axisLine={false}
            minTickGap={16}
          />
          <YAxis
            tick={tick}
            tickLine={false}
            axisLine={false}
            width={longestTick * TICK_CHARACTER_WIDTH + 12}
            tickFormatter={tickText}
            domain={[ticks[0], ticks.at(-1)!]}
            ticks={ticks}
            allowDataOverflow={lowest < floor}
          />
          {/* a reference line would be left out when every value is a loss */}
          <Line
            dataKey={BASELINE}
            stroke="hsl(var(--muted-foreground))"
            strokeWidth={1}
            dot={false}
            activeDot={false}
            isAnimationActive={false}
          />
          <Tooltip
            cursor={{ stroke: "hsl(var(--muted-foreground))" }}
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <div className="space-y-1 rounded-lg border bg-popover p-3 text-sm text-popover-foreground shadow-lg">
                  <p className="text-xs text-muted-foreground">
                    {t.calculations.rental.yearly.year} {label}
                  </p>
                  {payload
                    .filter(point => point.dataKey !== BASELINE)
                    .map(point => (
                      <p
                        key={String(point.dataKey)}
                        className="flex items-center gap-2"
                      >
                        <LineSample
                          color={point.color}
                          isDashed={
                            lines.find(line => line.id === point.dataKey)
                              ?.isDashed
                          }
                        />
                        <span className="font-medium tabular-nums">
                          <Sensitive>
                            {formatValue(Number(point.value))}
                          </Sensitive>
                        </span>
                        {lines.length > 1 && (
                          <span className="text-muted-foreground">
                            {point.name}
                          </span>
                        )}
                      </p>
                    ))}
                </div>
              ) : null
            }
          />
          {lines.map(({ id, label, color, isDashed, values }) => {
            const dot = {
              r: 4,
              fill: color,
              stroke: "hsl(var(--card))",
              strokeWidth: 2,
            }
            return (
              <Line
                key={id}
                dataKey={id}
                name={label}
                type="linear"
                stroke={color}
                strokeWidth={2}
                strokeDasharray={isDashed ? "6 4" : undefined}
                strokeLinecap={isDashed ? "butt" : "round"}
                strokeLinejoin="round"
                dot={values.length === 1 && dot}
                activeDot={dot}
                isAnimationActive={false}
              />
            )
          })}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export function LineSample({
  color,
  isDashed,
}: Pick<Partial<YearLine>, "color" | "isDashed">) {
  return (
    <span
      className={cn(
        "w-4 shrink-0 border-t-2",
        isDashed ? "border-dashed" : "rounded-full",
      )}
      style={{ borderColor: color }}
    />
  )
}
