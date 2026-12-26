import type { ReactNode } from "react"

import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n, type Translations } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalAnalysis } from "@/types/rental"
import { pickRentalReturns } from "@/utils/rental"
import { scenarioColor, type RentalScenario } from "@/utils/rentalScenario"

export interface ScenarioColumn {
  scenario: RentalScenario
  label: string
  analysis: RentalAnalysis | null
  isUpdating: boolean
}

type RentalTexts = Translations["calculations"]["rental"]
type FigureKey = keyof RentalTexts["figures"]
type Format = "monthly" | "total" | "percent" | "times" | "year"

interface Figure {
  key: string
  label: string
  hint?: string
  format: Format
  signed?: boolean
  value: (analysis: RentalAnalysis) => number | null | undefined
}

const returnsOf = (analysis: RentalAnalysis) =>
  pickRentalReturns(analysis, true)!

const firstYearWithProfit = ({ projection }: RentalAnalysis) => {
  const index = projection?.periods.findIndex(period => period.profit >= 0)
  return index === undefined || index < 0 ? null : index + 1
}

const hasLoan = (analysis: RentalAnalysis) => analysis.loan_payments > 0
const hasTax = (analysis: RentalAnalysis) => returnsOf(analysis).tax !== null
const hasSale = (analysis: RentalAnalysis) => analysis.projection !== null

const FIGURES: (Omit<Figure, "label" | "hint" | "key"> & {
  key: FigureKey
  /** Left out when it means nothing for any of the options. */
  applies?: (analysis: RentalAnalysis) => boolean
})[] = [
  {
    key: "cashflow",
    format: "monthly",
    signed: true,
    value: a => returnsOf(a).cashflow,
  },
  { key: "ownCapital", format: "total", value: a => a.own_capital },
  {
    key: "installment",
    format: "monthly",
    value: a => a.loan_payments,
    applies: hasLoan,
  },
  { key: "grossYield", format: "percent", value: a => a.gross_yield },
  { key: "netYield", format: "percent", value: a => returnsOf(a).roi },
  { key: "coc", format: "percent", value: a => returnsOf(a).coc },
  {
    key: "debtCoverage",
    format: "times",
    value: a => returnsOf(a).debt_coverage,
    applies: hasLoan,
  },
  {
    key: "tax",
    format: "monthly",
    value: a => returnsOf(a).tax,
    applies: hasTax,
  },
  {
    key: "netCashflow",
    format: "monthly",
    signed: true,
    value: a => returnsOf(a).net_cashflow,
    applies: hasTax,
  },
  {
    key: "netCoc",
    format: "percent",
    value: a => returnsOf(a).net_coc,
    applies: hasTax,
  },
  {
    key: "irr",
    format: "percent",
    value: a => a.projection?.irr,
    applies: hasSale,
  },
  {
    key: "profit",
    format: "total",
    signed: true,
    value: a => a.projection?.profit,
    applies: hasSale,
  },
  {
    key: "breakEven",
    format: "year",
    value: firstYearWithProfit,
    applies: hasSale,
  },
]

interface ScenarioComparisonProps {
  columns: ScenarioColumn[]
  activeId: string
  onSelect: (id: string) => void
  currency: string
  target: string
  onTargetChange: (target: string) => void
}

export function ScenarioComparison({
  columns,
  activeId,
  onSelect,
  currency,
  target,
  onTargetChange,
}: ScenarioComparisonProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental
  const hints: Partial<Record<FigureKey, string>> = texts.hints

  const figures: Figure[] = FIGURES.filter(
    ({ applies }) =>
      !applies || columns.some(({ analysis }) => analysis && applies(analysis)),
  ).map(figure => ({
    ...figure,
    label: texts.figures[figure.key],
    hint: hints[figure.key],
  }))
  const targets: Figure[] = [
    {
      key: "maxPrice",
      label: texts.target.maxPrice,
      format: "total",
      value: a => a.targets?.max_purchase_price,
    },
    {
      key: "minRent",
      label: texts.target.minRent,
      format: "monthly",
      value: a => a.targets?.min_rent,
    },
  ]
  const targetInput = (
    <div className="flex items-center gap-2">
      <Label htmlFor="rental-target" className="text-sm font-medium">
        {texts.target.label}
      </Label>
      <div className="w-24">
        <DecimalInput
          id="rental-target"
          value={target}
          onStringChange={onTargetChange}
          suffix="%"
          className="h-9"
        />
      </div>
    </div>
  )

  if (columns.length === 1) {
    const [column] = columns
    return (
      <div className="space-y-5" aria-busy={column.isUpdating}>
        <FigureGrid figures={figures} column={column} currency={currency} />
        <div className="space-y-4 border-t pt-4">
          {targetInput}
          <FigureGrid figures={targets} column={column} currency={currency} />
        </div>
      </div>
    )
  }

  const row = (figure: Figure) => (
    <tr key={figure.key} className="border-t border-border/60">
      <th
        scope="row"
        className="sticky left-0 z-10 min-w-32 bg-card py-2 pl-4 pr-3 text-left font-normal sm:pl-5"
      >
        {figure.label}
        {figure.hint && (
          <span className="hidden text-xs text-muted-foreground sm:block">
            {figure.hint}
          </span>
        )}
      </th>
      {columns.map(column => (
        <td
          key={column.scenario.id}
          className={cn(
            "whitespace-nowrap px-3 py-2 text-right font-medium tabular-nums last:pr-4 sm:last:pr-5",
            column.scenario.id === activeId && "bg-muted/40",
            fade(column),
          )}
        >
          <FigureValue figure={figure} column={column} currency={currency} />
        </td>
      ))}
    </tr>
  )

  return (
    <div className="-mx-4 overflow-x-auto sm:-mx-5">
      <table
        className="w-full text-sm"
        aria-busy={columns.some(c => c.isUpdating)}
      >
        <thead>
          <tr>
            <td className="sticky left-0 z-10 bg-card" />
            {columns.map(({ scenario, label }) => (
              <th
                key={scenario.id}
                scope="col"
                className={cn(
                  "rounded-t-md px-3 py-2 text-right last:pr-4 sm:last:pr-5",
                  scenario.id === activeId && "bg-muted/40",
                )}
              >
                <button
                  type="button"
                  onClick={() => onSelect(scenario.id)}
                  className="inline-flex max-w-32 items-center gap-1.5 font-medium"
                >
                  <ScenarioDot scenario={scenario} />
                  <span className="truncate">{label}</span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{figures.map(row)}</tbody>
        <tbody>
          <tr className="border-t">
            <td colSpan={columns.length + 1} />
          </tr>
          <tr>
            <th
              colSpan={columns.length + 1}
              className="px-4 pb-2 pt-3 text-left sm:px-5"
            >
              <div className="sticky left-4 inline-block sm:left-5">
                {targetInput}
              </div>
            </th>
          </tr>
          {targets.map(row)}
        </tbody>
      </table>
    </div>
  )
}

export function ScenarioDot({ scenario }: { scenario: RentalScenario }) {
  return (
    <span
      className="h-2.5 w-2.5 shrink-0 rounded-full"
      style={{ backgroundColor: scenarioColor(scenario) }}
    />
  )
}

/** The two figures to watch while typing. */
export function ScenarioSummary({ column, currency }: FigureProps) {
  const { t } = useI18n()
  if (!column.analysis) return null

  const [cashflow, coc] = (["cashflow", "coc"] as const).map(key => ({
    ...FIGURES.find(figure => figure.key === key)!,
    label: t.calculations.rental.figures[key],
  }))
  return (
    <div className={cn("text-right leading-tight", fade(column))}>
      <p className="text-sm font-semibold" title={cashflow.label}>
        <FigureValue figure={cashflow} column={column} currency={currency} />
      </p>
      <p className="text-xs text-muted-foreground">
        {coc.label}{" "}
        <FigureValue figure={coc} column={column} currency={currency} />
      </p>
    </div>
  )
}

// only fades when the answer takes long, so typing does not flicker
const fade = ({ isUpdating }: ScenarioColumn) =>
  cn("transition-opacity", isUpdating && "opacity-60 delay-500")

interface FigureProps {
  column: ScenarioColumn
  currency: string
}

function FigureGrid({
  figures,
  column,
  currency,
}: FigureProps & { figures: Figure[] }) {
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-3",
        fade(column),
      )}
    >
      {figures.map(figure => (
        <div key={figure.key} className="flex min-w-0 flex-col">
          <dt className="text-xs text-muted-foreground">{figure.label}</dt>
          <dd className="text-lg font-semibold">
            <FigureValue figure={figure} column={column} currency={currency} />
          </dd>
          {figure.hint && (
            <dd className="text-xs text-muted-foreground/80">{figure.hint}</dd>
          )}
        </div>
      ))}
    </dl>
  )
}

function FigureValue({
  figure,
  column,
  currency,
}: FigureProps & { figure: Figure }): ReactNode {
  const { t, locale } = useI18n()
  const value = column.analysis && figure.value(column.analysis)

  if (value == null) {
    return (
      <span className="text-muted-foreground">{t.common.notAvailable}</span>
    )
  }

  const money = (decimals: number) =>
    formatCurrency(value, locale, currency, undefined, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
  const number = (options?: Intl.NumberFormatOptions) =>
    new Intl.NumberFormat(locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
      ...options,
    }).format(value)
  const texts: Record<Format, () => string> = {
    monthly: () => money(2),
    total: () => money(0),
    percent: () => number({ style: "percent" }),
    times: () => `${number()}×`,
    year: () => `${t.calculations.rental.yearly.year} ${value}`,
  }
  const color =
    figure.signed &&
    (value < 0
      ? "text-red-600 dark:text-red-400"
      : "text-green-600 dark:text-green-400")

  return (
    <span className={cn(color)}>
      <Sensitive className={cn(color)}>{texts[figure.format]()}</Sensitive>
    </span>
  )
}
