import { useId, useState } from "react"
import { ChevronDown } from "lucide-react"
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import {
  ScenarioDot,
  type ScenarioColumn,
} from "@/components/calculations/rental/ScenarioComparison"
import { Collapse } from "@/components/ui/Collapse"
import { Sensitive } from "@/components/ui/Sensitive"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useI18n } from "@/i18n"
import { formatCompactCurrency, formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import type { RentalPeriod } from "@/types/rental"
import { scenarioColor } from "@/utils/rentalScenario"

const TICK_CHARACTER_WIDTH = 7
const BASELINE = "baseline"

interface SaleProjectionProps {
  columns: ScenarioColumn[]
  activeId: string
  currency: string
}

/** What selling each year would leave, as a line per option and as a table. */
export function SaleProjection({
  columns,
  activeId,
  currency,
}: SaleProjectionProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental
  const { mode } = useDataDisplayMode()
  const tableId = useId()
  const [showTable, setShowTable] = useState(false)

  const lines = columns.flatMap(({ scenario, label, analysis }) =>
    analysis?.projection
      ? [{ scenario, label, periods: analysis.projection.periods }]
      : [],
  )
  const active = lines.find(line => line.scenario.id === activeId)
  if (lines.length === 0) return null

  const years = Math.max(...lines.map(line => line.periods.length))
  const data = Array.from({ length: years }, (_, index) => ({
    year: index + 1,
    [BASELINE]: 0,
    ...Object.fromEntries(
      lines.map(({ scenario, periods }) => [
        scenario.id,
        periods[index]?.profit,
      ]),
    ),
  }))
  const formatTick = (value: number) =>
    mode === DataDisplayMode.PRIVATE
      ? "••••"
      : formatCompactCurrency(value, locale, currency)
  // some languages do not shorten the thousands, and a cut label would be read
  // as another amount; the axis goes a bit further than the values
  const profits = lines.flatMap(line => line.periods.map(p => p.profit))
  const longestTick = Math.max(
    ...[Math.min(...profits), Math.max(...profits)].map(
      profit => formatTick(profit * 1.3).length,
    ),
  )
  const tick = { fontSize: 12, fill: "hsl(var(--muted-foreground))" }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-sm font-medium">{texts.chart.title}</h3>
        <p className="text-xs text-muted-foreground">
          {texts.chart.description}
        </p>
      </div>

      <div className="h-64" role="img" aria-label={texts.chart.title}>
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
              tickFormatter={formatTick}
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
              content={({ active: shown, payload, label }) =>
                shown && payload?.length ? (
                  <div className="space-y-1 rounded-lg border bg-popover p-3 text-sm text-popover-foreground shadow-lg">
                    <p className="text-xs text-muted-foreground">
                      {texts.yearly.year} {label}
                    </p>
                    {payload
                      .filter(point => point.dataKey !== BASELINE)
                      .map(point => (
                        <p
                          key={String(point.dataKey)}
                          className="flex items-center gap-2"
                        >
                          <span
                            className="h-0.5 w-3 shrink-0 rounded-full"
                            style={{ backgroundColor: point.color }}
                          />
                          <span className="font-medium tabular-nums">
                            <Sensitive>
                              {formatCurrency(
                                Number(point.value),
                                locale,
                                currency,
                              )}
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
            {lines.map(({ scenario, label, periods }) => {
              const dot = {
                r: 4,
                fill: scenarioColor(scenario),
                stroke: "hsl(var(--card))",
                strokeWidth: 2,
              }
              return (
                <Line
                  key={scenario.id}
                  dataKey={scenario.id}
                  name={label}
                  type="linear"
                  stroke={scenarioColor(scenario)}
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  dot={periods.length === 1 && dot}
                  activeDot={dot}
                  isAnimationActive={false}
                />
              )
            })}
          </LineChart>
        </ResponsiveContainer>
      </div>

      {lines.length > 1 && (
        <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {lines.map(({ scenario, label }) => (
            <li key={scenario.id} className="flex items-center gap-1.5">
              <span
                className="h-0.5 w-4 rounded-full"
                style={{ backgroundColor: scenarioColor(scenario) }}
              />
              {label}
            </li>
          ))}
        </ul>
      )}

      {active && (
        <div className="border-t pt-3">
          <button
            type="button"
            onClick={() => setShowTable(shown => !shown)}
            aria-expanded={showTable}
            aria-controls={tableId}
            className="flex w-full items-center gap-2 text-sm font-medium"
          >
            {texts.yearly.title}
            {columns.length > 1 && (
              <span className="flex min-w-0 items-center gap-1.5 font-normal text-muted-foreground">
                <ScenarioDot scenario={active.scenario} />
                <span className="truncate">{active.label}</span>
              </span>
            )}
            <ChevronDown
              className={cn(
                "ml-auto h-4 w-4 shrink-0 text-muted-foreground transition-transform",
                showTable && "rotate-180",
              )}
            />
          </button>
          <Collapse open={showTable} id={tableId}>
            <YearTable periods={active.periods} currency={currency} />
          </Collapse>
        </div>
      )}
    </div>
  )
}

type YearColumn = Exclude<keyof RentalPeriod, "end" | "interests">

function YearTable({
  periods,
  currency,
}: {
  periods: RentalPeriod[]
  currency: string
}) {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental.yearly
  const columns: [YearColumn, string][] = [
    ["income", texts.income],
    ["costs", texts.costs],
    ["loan_payments", texts.loan],
    ["tax", texts.tax],
    ["net_cashflow", texts.cashflow],
    ["market_value", texts.value],
    ["debt", texts.debt],
    ["profit", texts.profit],
  ]
  const shown = columns.filter(([key]) =>
    periods.some(period => period[key] !== null),
  )

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-right text-xs tabular-nums sm:text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th
              scope="col"
              className="sticky left-0 bg-card py-2 pr-3 text-left font-normal"
            >
              {texts.year}
            </th>
            {shown.map(([key, label]) => (
              <th
                key={key}
                scope="col"
                className="whitespace-nowrap px-2 py-2 font-normal last:pr-0"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {periods.map((period, index) => (
            <tr key={period.end} className="border-t border-border/60">
              <th
                scope="row"
                className="sticky left-0 bg-card py-2 pr-3 text-left font-normal"
              >
                {index + 1}
              </th>
              {shown.map(([key]) => (
                <td
                  key={key}
                  className={cn(
                    "whitespace-nowrap px-2 py-2 last:pr-0",
                    (period[key] ?? 0) < 0 && "text-red-600 dark:text-red-400",
                  )}
                >
                  <Sensitive>
                    {formatCurrency(
                      period[key] ?? 0,
                      locale,
                      currency,
                      undefined,
                      { minimumFractionDigits: 0, maximumFractionDigits: 0 },
                    )}
                  </Sensitive>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
