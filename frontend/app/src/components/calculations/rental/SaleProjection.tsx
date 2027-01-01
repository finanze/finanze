import { useId, useState } from "react"
import { ChevronDown } from "lucide-react"

import {
  ScenarioDot,
  type ScenarioColumn,
} from "@/components/calculations/rental/ScenarioComparison"
import {
  LineSample,
  YearChart,
} from "@/components/calculations/rental/YearChart"
import { Collapse } from "@/components/ui/Collapse"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalPeriod } from "@/types/rental"
import { formatShortAmount } from "@/utils/chartAxis"
import { scenarioColor } from "@/utils/rentalScenario"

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
  const tableId = useId()
  const [showTable, setShowTable] = useState(false)

  const lines = columns.flatMap(({ scenario, label, analysis }) =>
    analysis?.projection
      ? [{ scenario, label, periods: analysis.projection.periods }]
      : [],
  )
  const active = lines.find(line => line.scenario.id === activeId)
  if (lines.length === 0) return null

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-sm font-medium">{texts.chart.title}</h3>
        <p className="text-xs text-muted-foreground">
          {texts.chart.description}
        </p>
      </div>

      <YearChart
        title={texts.chart.title}
        lines={lines.map(({ scenario, label, periods }) => ({
          id: scenario.id,
          label,
          color: scenarioColor(scenario),
          values: periods.map(period => period.profit),
        }))}
        formatValue={value => formatCurrency(value, locale, currency)}
        formatTick={value => formatShortAmount(value, locale)}
      />

      {lines.length > 1 && (
        <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {lines.map(({ scenario, label }) => (
            <li key={scenario.id} className="flex items-center gap-1.5">
              <LineSample color={scenarioColor(scenario)} />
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
