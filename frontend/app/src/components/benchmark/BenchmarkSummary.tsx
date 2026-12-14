import { Fragment, type ReactNode } from "react"
import { Info, TriangleAlert } from "lucide-react"

import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import {
  formatCurrency,
  formatDate,
  formatSignedNumber,
  formatSignedPercent,
} from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { BenchmarkHistoryState } from "@/hooks/useBenchmarkHistory"
import type {
  BenchmarkComparison,
  BenchmarkHistory,
  BenchmarkId,
  ComparisonEnd,
} from "@/types/benchmark"

export function renderTemplate(
  template: string,
  values: Record<string, ReactNode>,
): ReactNode[] {
  return template.split(/(\{[a-zA-Z]+\})/g).map((part, index) => {
    const key = part.match(/^\{([a-zA-Z]+)\}$/)?.[1]
    return (
      <Fragment key={index}>
        {key && key in values ? values[key] : part}
      </Fragment>
    )
  })
}

function signClassName(value: number): string {
  if (value > 0) return "text-green-600 dark:text-green-400"
  if (value < 0) return "text-red-600 dark:text-red-400"
  return "text-muted-foreground"
}

export function SignedPercent({
  value,
  fractionDigits = 1,
  className,
}: {
  value: number
  fractionDigits?: number
  className?: string
}) {
  const { locale } = useI18n()
  return (
    <span
      className={cn(
        "font-medium tabular-nums",
        signClassName(value),
        className,
      )}
    >
      {formatSignedPercent(value, locale, fractionDigits)}
    </span>
  )
}

export function SignedPoints({
  value,
  fractionDigits = 1,
  className,
}: {
  value: number
  fractionDigits?: number
  className?: string
}) {
  const { t, locale } = useI18n()
  return (
    <span
      className={cn(
        "font-medium tabular-nums",
        signClassName(value),
        className,
      )}
    >
      {t.benchmarks.percentagePoints.replace(
        "{value}",
        formatSignedNumber(value, locale, fractionDigits),
      )}
    </span>
  )
}

export function PortfolioSwatch() {
  return (
    <span
      className="h-2 w-2 shrink-0 rounded-full bg-[hsl(var(--chart-1))]"
      aria-hidden="true"
    />
  )
}

export function BenchmarkSwatch() {
  return (
    <span
      className="w-3 shrink-0 border-t-2 border-dashed border-[hsl(var(--chart-3))]"
      aria-hidden="true"
    />
  )
}

function Chip({
  children,
  title,
  testId,
}: {
  children: ReactNode
  title?: string
  testId: string
}) {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-muted/40 px-2 py-0.5"
      title={title}
      data-testid={testId}
    >
      {children}
    </span>
  )
}

function staleDate(history: BenchmarkHistory): string | null {
  return (
    history.last_date ??
    history.updated_at ??
    history.points.at(-1)?.date ??
    null
  )
}

export interface SummaryAbout {
  title: string
  content: ReactNode
}

function BenchmarkInfo({
  benchmarkId,
  history,
  currency,
  delayedStartDate,
  earlyEnd,
  fxWarning,
  about,
  contentClassName,
}: {
  benchmarkId: BenchmarkId | null
  history: BenchmarkHistory | null
  currency: string
  delayedStartDate: string | null
  earlyEnd: ComparisonEnd | null
  fxWarning: boolean
  about?: SummaryAbout
  contentClassName?: string
}) {
  const { t } = useI18n()
  const showsBenchmark = benchmarkId !== null && history !== null
  if (!showsBenchmark && !about) return null

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex shrink-0 items-center text-muted-foreground transition-colors hover:text-foreground"
          aria-label={showsBenchmark ? t.benchmarks.info.title : about?.title}
          data-testid="benchmark-info"
        >
          <Info className="h-3.5 w-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent className={cn("w-80", contentClassName)}>
        <div className="space-y-3">
          {about && (
            <div className="space-y-2" data-testid="benchmark-info-about">
              <h4 className="text-sm font-medium">{about.title}</h4>
              <div className="text-xs text-muted-foreground">
                {about.content}
              </div>
            </div>
          )}
          {showsBenchmark && (
            <BenchmarkDetails
              benchmarkId={benchmarkId}
              history={history}
              currency={currency}
              delayedStartDate={delayedStartDate}
              earlyEnd={earlyEnd}
              fxWarning={fxWarning}
              className={cn(about && "border-t border-border pt-3")}
            />
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}

function BenchmarkDetails({
  benchmarkId,
  history,
  currency,
  delayedStartDate,
  earlyEnd,
  fxWarning,
  className,
}: {
  benchmarkId: BenchmarkId
  history: BenchmarkHistory
  currency: string
  delayedStartDate: string | null
  earlyEnd: ComparisonEnd | null
  fxWarning: boolean
  className?: string
}) {
  const { t, locale } = useI18n()
  const name = t.benchmarks.names[benchmarkId]
  const asOf = history.stale ? staleDate(history) : null

  return (
    <div className={cn("space-y-2", className)}>
      <h4 className="text-sm font-medium">{t.benchmarks.info.title}</h4>
      <ul className="space-y-1.5 text-xs text-muted-foreground">
        {history.proxy && (
          <li data-testid="benchmark-info-proxy">
            {history.proxy.kind === "FUTURES"
              ? t.benchmarks.info.proxyGold.replace(
                  "{ticker}",
                  history.proxy.ticker ? ` (${history.proxy.ticker})` : "",
                )
              : t.benchmarks.info.proxy
                  .replace("{benchmark}", name)
                  .replace("{proxy}", history.proxy.name)
                  .replace(
                    "{isin}",
                    history.proxy.isin ? ` (${history.proxy.isin})` : "",
                  )}
          </li>
        )}
        <li>{t.benchmarks.info.currency.replace("{currency}", currency)}</li>
        <li>{t.benchmarks.info.lag}</li>
        <li>{t.benchmarks.info.method}</li>
        {delayedStartDate && (
          <li>
            {t.benchmarks.info.start.replace(
              "{date}",
              formatDate(delayedStartDate, locale),
            )}
          </li>
        )}
        {earlyEnd?.reason === "BENCHMARK" && (
          <li>
            {t.benchmarks.info.end
              .replace("{date}", formatDate(earlyEnd.date, locale))
              .replace("{benchmark}", name)}
          </li>
        )}
        {earlyEnd?.reason === "PORTFOLIO_DATA" && (
          <li className="text-amber-600 dark:text-amber-400">
            {t.benchmarks.info.endData.replace(
              "{date}",
              formatDate(earlyEnd.date, locale),
            )}
          </li>
        )}
        {asOf && (
          <li className="text-amber-600 dark:text-amber-400">
            {t.benchmarks.info.stale.replace(
              "{date}",
              formatDate(asOf, locale),
            )}
          </li>
        )}
        {fxWarning && (
          <li className="text-amber-600 dark:text-amber-400">
            {t.evolutionChart.warnings.FX_AT_CURRENT_RATES}
          </li>
        )}
      </ul>
    </div>
  )
}

interface BenchmarkSummaryProps {
  benchmarkId: BenchmarkId | null
  benchmark: BenchmarkHistoryState
  comparison: BenchmarkComparison | null
  portfolioReturn: number | null
  currency: string
  delayedStartDate: string | null
  earlyEnd?: ComparisonEnd | null
  unobservedSince?: string | null
  compact?: boolean
  showWhatIf?: boolean
  fxWarning?: boolean
  // what the portfolio figure covers, shown first in the info popover
  about?: SummaryAbout
  contentClassName?: string
  className?: string
}

export function BenchmarkSummary({
  benchmarkId,
  benchmark,
  comparison,
  portfolioReturn,
  currency,
  delayedStartDate,
  earlyEnd = null,
  unobservedSince = null,
  compact = false,
  showWhatIf = false,
  fxWarning = false,
  about,
  contentClassName,
  className,
}: BenchmarkSummaryProps) {
  const { t, locale } = useI18n()
  const name = benchmarkId ? t.benchmarks.names[benchmarkId] : ""
  const history = benchmark.data
  const asOf = history?.stale ? staleDate(history) : null
  const errorMessage =
    benchmark.error === "BENCHMARK_UNAVAILABLE"
      ? t.benchmarks.unavailable
      : t.benchmarks.error

  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-2 gap-y-1.5 text-xs",
        className,
      )}
      data-testid="benchmark-summary"
    >
      {portfolioReturn != null && (
        <Chip testId="benchmark-summary-portfolio">
          <PortfolioSwatch />
          <span className="text-muted-foreground">
            {compact ? t.benchmarks.you : t.benchmarks.yourInvestments}
          </span>
          <SignedPercent value={portfolioReturn} />
        </Chip>
      )}
      {benchmarkId && comparison && (
        <>
          <Chip testId="benchmark-summary-benchmark">
            <BenchmarkSwatch />
            <span className="text-muted-foreground">{name}</span>
            <SignedPercent value={comparison.summary.benchmarkReturn} />
          </Chip>
          <Chip
            testId="benchmark-summary-difference"
            title={t.benchmarks.difference}
          >
            {!compact && (
              <span className="text-muted-foreground">
                {t.benchmarks.difference}
              </span>
            )}
            <SignedPoints value={comparison.summary.differencePp} />
          </Chip>
        </>
      )}
      {benchmarkId && !comparison && benchmark.isLoading && (
        <span
          className="inline-flex items-center gap-1.5 text-muted-foreground"
          data-testid="benchmark-loading"
        >
          <LoadingSpinner size="sm" className="h-3 w-3" />
          {t.benchmarks.loading.replace("{benchmark}", name)}
        </span>
      )}
      {benchmarkId && benchmark.error && (
        <span
          className="inline-flex flex-wrap items-center gap-1.5 text-red-600 dark:text-red-400"
          role="alert"
          data-testid="benchmark-error"
        >
          <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
          {errorMessage.replace("{benchmark}", name)}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 px-1.5 text-xs"
            onClick={benchmark.retry}
            data-testid="benchmark-retry"
          >
            {t.benchmarks.retry}
          </Button>
        </span>
      )}
      {benchmarkId && !comparison && history && unobservedSince && (
        <span
          className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400"
          data-testid="benchmark-unobserved"
        >
          <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
          {t.benchmarks.unobserved.replace(
            "{date}",
            formatDate(unobservedSince, locale),
          )}
        </span>
      )}
      {benchmarkId && !comparison && history && !unobservedSince && (
        <span
          className="text-muted-foreground"
          data-testid="benchmark-no-overlap"
        >
          {t.benchmarks.noOverlap.replace("{benchmark}", name)}
        </span>
      )}
      {benchmarkId && delayedStartDate && (
        <span className="text-muted-foreground" data-testid="benchmark-start">
          {t.benchmarks.since.replace(
            "{date}",
            formatDate(delayedStartDate, locale),
          )}
        </span>
      )}
      {benchmarkId && comparison && earlyEnd && (
        <span
          className={cn(
            "inline-flex items-center gap-1",
            earlyEnd.reason === "PORTFOLIO_DATA"
              ? "text-amber-600 dark:text-amber-400"
              : "text-muted-foreground",
          )}
          title={
            earlyEnd.reason === "PORTFOLIO_DATA"
              ? t.benchmarks.info.endData.replace(
                  "{date}",
                  formatDate(earlyEnd.date, locale),
                )
              : undefined
          }
          data-testid="benchmark-end"
          data-reason={earlyEnd.reason}
        >
          {earlyEnd.reason === "PORTFOLIO_DATA" && (
            <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
          )}
          {t.benchmarks.until.replace(
            "{date}",
            formatDate(earlyEnd.date, locale),
          )}
        </span>
      )}
      {benchmarkId && asOf && (
        <span
          className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400"
          title={t.benchmarks.info.stale.replace(
            "{date}",
            formatDate(asOf, locale),
          )}
          data-testid="benchmark-stale"
        >
          <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
          {t.benchmarks.staleShort.replace("{date}", formatDate(asOf, locale))}
        </span>
      )}
      <BenchmarkInfo
        benchmarkId={benchmarkId}
        history={history ?? null}
        currency={currency}
        delayedStartDate={delayedStartDate}
        earlyEnd={comparison ? earlyEnd : null}
        fxWarning={fxWarning}
        about={about}
        contentClassName={contentClassName}
      />
      {showWhatIf && benchmarkId && comparison && (
        <p
          className="basis-full text-muted-foreground"
          data-testid="benchmark-what-if"
        >
          {renderTemplate(t.benchmarks.whatIf, {
            benchmark: name,
            whatIf: (
              <Sensitive className="font-medium text-foreground">
                <span className="font-medium text-foreground">
                  {formatCurrency(
                    comparison.summary.whatIfValue,
                    locale,
                    currency,
                  )}
                </span>
              </Sensitive>
            ),
            value: (
              <Sensitive className="font-medium text-foreground">
                <span className="font-medium text-foreground">
                  {formatCurrency(
                    comparison.summary.portfolioValue,
                    locale,
                    currency,
                  )}
                </span>
              </Sensitive>
            ),
          })}
        </p>
      )}
    </div>
  )
}
