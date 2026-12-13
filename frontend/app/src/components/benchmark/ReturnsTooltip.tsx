import {
  BenchmarkSwatch,
  PortfolioSwatch,
  SignedPercent,
  SignedPoints,
} from "@/components/benchmark/BenchmarkSummary"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency, formatDate } from "@/lib/formatters"
import type { BenchmarkId, ReturnsChartRow } from "@/types/benchmark"

export function ReturnsTooltip({
  date,
  row,
  benchmarkId,
  currency,
}: {
  date: string
  row: ReturnsChartRow
  benchmarkId: BenchmarkId | null
  currency: string
}) {
  const { t, locale } = useI18n()
  const name = benchmarkId ? t.benchmarks.names[benchmarkId] : ""
  const hasBenchmark = benchmarkId != null && row.benchmarkPct != null

  return (
    <div
      className="min-w-[13rem] rounded-md border bg-background px-3 py-2 text-xs shadow-md"
      data-testid="returns-tooltip"
    >
      <p className="mb-1 font-semibold">{formatDate(date, locale)}</p>
      <p className="flex items-center justify-between gap-4">
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <PortfolioSwatch />
          {t.benchmarks.yourInvestments}
        </span>
        <SignedPercent value={row.portfolioPct} fractionDigits={2} />
      </p>
      {hasBenchmark && (
        <>
          <p className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <BenchmarkSwatch />
              {name}
            </span>
            <SignedPercent value={row.benchmarkPct!} fractionDigits={2} />
          </p>
          <p className="flex items-center justify-between gap-4">
            <span className="text-muted-foreground">
              {t.benchmarks.difference}
            </span>
            <SignedPoints
              value={(row.portfolioPct - row.benchmarkPct!) * 100}
              fractionDigits={2}
            />
          </p>
        </>
      )}
      <div className="my-1.5 border-t border-border" />
      <p className="flex items-center justify-between gap-4">
        <span className="text-muted-foreground">{t.benchmarks.yourValue}</span>
        <Sensitive className="font-medium">
          {formatCurrency(row.portfolioValue, locale, currency)}
        </Sensitive>
      </p>
      {hasBenchmark && row.whatIfValue != null && (
        <p className="flex items-center justify-between gap-4">
          <span className="text-muted-foreground">
            {t.benchmarks.sameMoneyIn.replace("{benchmark}", name)}
          </span>
          <Sensitive className="font-medium">
            {formatCurrency(row.whatIfValue, locale, currency)}
          </Sensitive>
        </p>
      )}
    </div>
  )
}
