import type { ReactElement } from "react"

import {
  FIGURES,
  FigureValue,
  type Figure,
} from "@/components/calculations/rental/ScenarioComparison"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useI18n } from "@/i18n"
import { formatCurrency, formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalAnalysis } from "@/types/rental"
import type { FinancingOption } from "@/utils/rentalScenario"

export const MAX_CHOSEN = 3

export interface FinancingRow extends FinancingOption {
  analysis: RentalAnalysis
}

/** The ones where less is better start from the lowest. */
const COLUMNS = [
  { key: "ownCapital", lowFirst: true },
  { key: "installment", lowFirst: true },
  { key: "cashflow" },
  { key: "netCashflow" },
  { key: "cashToAdd", lowFirst: true },
  { key: "debtCoverage" },
  { key: "coc" },
  { key: "netCoc" },
  { key: "irr" },
  { key: "profit" },
  { key: "payback", lowFirst: true },
  { key: "debtRatio", lowFirst: true },
  { key: "cashLeft" },
] as const

export type FinancingFigureKey = (typeof COLUMNS)[number]["key"]

export interface FinancingFigure extends Figure {
  key: FinancingFigureKey
  lowFirst: boolean
}

/** What a chart can show, with or without taxes. */
export const METRICS = {
  cashflow: ["cashflow", "netCashflow"],
  irr: ["irr"],
  profit: ["profit"],
  coc: ["coc", "netCoc"],
  debtRatio: ["debtRatio"],
} as const satisfies Record<string, readonly FinancingFigureKey[]>

export type Metric = keyof typeof METRICS

const DETAILS: FinancingFigureKey[] = [
  "ownCapital",
  "installment",
  ...Object.values(METRICS).flat(),
]

/** What a view of the options needs. */
export interface FinancingViewProps {
  /** Every option with a loan, also the ones left out. */
  rows: FinancingRow[]
  isShown: (row: FinancingRow) => boolean
  figures: FinancingFigure[]
  figure: FinancingFigure
  chosen: (string | null)[]
  onToggle: (key: string) => void
  currency: string
}

export const isWithinLimits = ({ analysis }: FinancingRow) =>
  analysis.affordability?.within_limits !== false

export const slotColor = (slot: number) => `hsl(var(--scenario-${slot + 1}))`

/** The figures that mean something for these options, after taxes if known. */
export function useFinancingFigures(rows: FinancingRow[]): FinancingFigure[] {
  const { t } = useI18n()
  const { figures, financings } = t.calculations.rental
  const names: Partial<Record<FinancingFigureKey, string>> = financings.columns

  const hasTax = rows.some(row => row.analysis.full_occupancy.tax !== null)
  const hidden: FinancingFigureKey[] = hasTax
    ? ["cashflow", "coc"]
    : ["netCashflow", "netCoc"]
  return COLUMNS.filter(({ key }) => !hidden.includes(key)).flatMap(column => {
    const { applies, ...figure } = FIGURES.find(f => f.key === column.key)!
    if (applies && !rows.some(row => applies(row.analysis))) return []
    return {
      ...figure,
      key: column.key,
      lowFirst: "lowFirst" in column,
      label: names[column.key] ?? figures[column.key],
    }
  })
}

export function useFinancingTexts(currency: string) {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental.financings

  const money = (amount: number) =>
    formatCurrency(amount, locale, currency, undefined, {
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    })
  const percent = (text: string) =>
    formatNumber(Number(text) / 100, locale, {
      style: "percent",
      maximumFractionDigits: 2,
    })
  return {
    money,
    describe: ({ inputs }: FinancingRow) => {
      const share = percent(inputs.financed)
      const rate = percent(inputs.interestRate)
      return {
        share,
        rate,
        mortgage: texts.mortgage
          .replace("{financed}", share)
          .replace("{rate}", rate),
        option: texts.option
          .replace("{financed}", share)
          .replace("{rate}", rate)
          .replace("{years}", inputs.loanYears),
        extra: inputs.extraLoans
          .map(loan =>
            texts.extraLoan
              .replace("{amount}", money(Number(loan.amount)))
              .replace("{rate}", percent(loan.interestRate))
              .replace("{years}", loan.years),
          )
          .join(" "),
      }
    },
    /** Without the decimals that would not let compare at a glance. */
    short: ({ format }: Pick<Figure, "format">, value: number) =>
      format === "percent"
        ? formatNumber(value, locale, {
            style: "percent",
            minimumFractionDigits: 1,
            maximumFractionDigits: 1,
          })
        : money(value),
    tick: ({ format }: Pick<Figure, "format">, value: number) =>
      format === "percent"
        ? formatNumber(value, locale, {
            style: "percent",
            maximumFractionDigits: 1,
          })
        : money(value),
  }
}

export function SlotBadge({
  slot,
  className,
}: {
  slot: number
  className?: string
}) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold leading-none text-white",
        className,
      )}
      style={{ backgroundColor: slotColor(slot) }}
    >
      {slot + 1}
    </span>
  )
}

/** The rest of the figures of an option while the pointer is over it. */
export function FinancingDetails({
  row,
  figures,
  currency,
  side,
  children,
}: Pick<FinancingViewProps, "figures" | "currency"> & {
  row: FinancingRow
  side?: "top" | "right"
  children: ReactElement
}) {
  const { t } = useI18n()
  const { option, extra } = useFinancingTexts(currency).describe(row)

  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent
        side={side}
        className="z-[18001] border bg-popover p-3 text-popover-foreground shadow-lg"
      >
        <p className="font-medium">{option}</p>
        {extra && <p className="text-muted-foreground">{extra}</p>}
        {!isWithinLimits(row) && (
          <p className="text-amber-600 dark:text-amber-400">
            {t.calculations.rental.financings.outsideLimits}
          </p>
        )}
        <dl className="mt-2 grid grid-cols-[auto_auto] gap-x-4 gap-y-1">
          {figures
            .filter(({ key }) => DETAILS.includes(key))
            .map(figure => (
              <div key={figure.key} className="contents">
                <dt className="text-muted-foreground">{figure.label}</dt>
                <dd className="text-right font-medium tabular-nums">
                  <FigureValue
                    figure={figure}
                    analysis={row.analysis}
                    currency={currency}
                  />
                </dd>
              </div>
            ))}
        </dl>
      </TooltipContent>
    </Tooltip>
  )
}
