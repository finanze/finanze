import {
  slotColor,
  useFinancingTexts,
  type FinancingFigure,
  type FinancingRow,
  type Metric,
} from "@/components/calculations/rental/financings"
import { fade } from "@/components/calculations/rental/ScenarioComparison"
import { YearChart } from "@/components/calculations/rental/YearChart"
import type { RentalFigures } from "@/hooks/useRentalAnalysis"
import { useI18n } from "@/i18n"
import { formatCompactCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalProjection } from "@/types/rental"

const MONTHS_PER_YEAR = 12
/** Selling at once loses so much that nothing else could be seen. */
const LOWEST_RATE = -0.2

export type YearMetric = Exclude<Metric, "debtRatio">

const YEARLY: Record<
  YearMetric,
  (projection: RentalProjection) => (number | null)[]
> = {
  cashflow: ({ periods }) =>
    periods.map(period => period.net_cashflow / MONTHS_PER_YEAR),
  profit: ({ periods }) => periods.map(period => period.profit),
  irr: ({ yearly_returns }) => (yearly_returns ?? []).map(year => year.irr),
  coc: ({ yearly_returns }) => (yearly_returns ?? []).map(year => year.coc),
}

interface FinancingEvolutionProps {
  withoutLoan: FinancingRow
  chosen: (FinancingRow | null)[]
  evolution: Record<string, RentalFigures>
  metric: YearMetric
  figure: FinancingFigure
  currency: string
  className?: string
}

/** The chosen options year by year, next to buying without a loan. */
export function FinancingEvolution({
  withoutLoan,
  chosen,
  evolution,
  metric,
  figure,
  currency,
  className,
}: FinancingEvolutionProps) {
  const { t, locale } = useI18n()
  const { describe, short, tick } = useFinancingTexts(currency)

  const line = (row: FinancingRow, label: string, color: string) => {
    const projection = evolution[row.key]?.analysis?.projection
    return projection
      ? [{ id: row.key, label, color, values: YEARLY[metric](projection) }]
      : []
  }
  const lines = [
    ...line(
      withoutLoan,
      t.calculations.rental.financings.withoutLoan,
      "hsl(var(--foreground))",
    ).map(baseline => ({ ...baseline, isDashed: true })),
    ...chosen.flatMap((row, slot) => {
      if (!row) return []
      const { option, extra } = describe(row)
      return line(row, `${option} ${extra}`.trim(), slotColor(slot))
    }),
  ]
  const isUpdating = Object.values(evolution).some(e => e.isUpdating)

  if (lines.length === 0) {
    return (
      <div
        className={cn(
          "flex h-64 items-center justify-center text-sm text-muted-foreground",
          className,
        )}
      >
        {!isUpdating && t.common.notAvailable}
      </div>
    )
  }
  return (
    <div className={fade({ isUpdating })} aria-busy={isUpdating}>
      <YearChart
        title={figure.label}
        lines={lines}
        formatValue={value => short(figure, value)}
        formatTick={value =>
          figure.format === "percent"
            ? tick(figure, value)
            : formatCompactCurrency(value, locale, currency)
        }
        floor={figure.format === "percent" ? LOWEST_RATE : undefined}
        className={className}
      />
    </div>
  )
}
