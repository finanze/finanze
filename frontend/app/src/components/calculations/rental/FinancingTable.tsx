import { ArrowDown, ArrowUp, ArrowUpRight } from "lucide-react"

import {
  isWithinLimits,
  SlotBadge,
  useFinancingTexts,
  type FinancingFigure,
  type FinancingFigureKey,
  type FinancingRow,
} from "@/components/calculations/rental/financings"
import { QUIET_BUTTON } from "@/components/calculations/rental/LoanFields"
import { FigureValue } from "@/components/calculations/rental/ScenarioComparison"
import { LineSample } from "@/components/calculations/rental/YearChart"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

export interface FinancingSort {
  key: FinancingFigureKey
  lowFirst: boolean
}

interface FinancingTableProps {
  withoutLoan: FinancingRow
  rows: FinancingRow[]
  figures: FinancingFigure[]
  chosen: (string | null)[]
  onToggle: (key: string) => void
  /** Undefined when the order means nothing. */
  sort?: FinancingSort
  onSort?: (sort: FinancingSort) => void
  /** The one without a loan is a line in the chart above. */
  isLegend?: boolean
  hasStickyHeader?: boolean
  canOpen: boolean
  onOpen: (row: FinancingRow, name: string) => void
  currency: string
}

export function FinancingTable({
  withoutLoan,
  rows,
  figures,
  chosen,
  onToggle,
  sort,
  onSort,
  isLegend,
  hasStickyHeader,
  canOpen,
  onOpen,
  currency,
}: FinancingTableProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental.financings
  const { describe } = useFinancingTexts(currency)

  const headerCell = cn(
    "bg-card py-2 text-xs font-normal",
    hasStickyHeader &&
      "sticky top-0 shadow-[inset_0_-1px_0_hsl(var(--border))]",
  )
  const cells = (row: FinancingRow) =>
    figures.map(figure => (
      <td
        key={figure.key}
        className="whitespace-nowrap px-3 py-2 text-right tabular-nums last:pr-4 sm:last:pr-5"
      >
        <FigureValue
          figure={figure}
          analysis={row.analysis}
          currency={currency}
        />
      </td>
    ))

  return (
    <table className="w-full text-sm">
      <thead>
        <tr>
          <th
            scope="col"
            className={cn(
              headerCell,
              "sticky left-0 z-20 pl-4 pr-3 text-left text-muted-foreground sm:pl-5",
            )}
          >
            {texts.columns.option}
          </th>
          {figures.map(({ key, label, lowFirst }) => {
            const isSorted = key === sort?.key
            const Arrow = sort?.lowFirst ? ArrowUp : ArrowDown
            return (
              <th
                key={key}
                scope="col"
                aria-sort={
                  isSorted
                    ? sort.lowFirst
                      ? "ascending"
                      : "descending"
                    : undefined
                }
                className={cn(
                  headerCell,
                  "z-10 whitespace-nowrap px-3 text-right text-muted-foreground last:pr-4 sm:last:pr-5",
                )}
              >
                {onSort ? (
                  <button
                    type="button"
                    onClick={() =>
                      onSort({
                        key,
                        lowFirst: isSorted ? !sort.lowFirst : lowFirst,
                      })
                    }
                    className={cn(
                      "inline-flex items-center gap-1",
                      QUIET_BUTTON,
                      isSorted && "font-medium text-foreground",
                    )}
                  >
                    {isSorted && <Arrow className="h-3 w-3" />}
                    {label}
                  </button>
                ) : (
                  label
                )}
              </th>
            )
          })}
        </tr>
      </thead>
      <tbody>
        <tr className="border-y">
          <th
            scope="row"
            className="sticky left-0 z-10 whitespace-nowrap bg-card py-2 pl-4 pr-3 text-left font-medium sm:pl-5"
          >
            <span className="flex items-center gap-2">
              {isLegend ? (
                <LineSample color="hsl(var(--foreground))" isDashed />
              ) : (
                <span className="w-4 shrink-0" />
              )}
              {texts.withoutLoan}
            </span>
          </th>
          {cells(withoutLoan)}
        </tr>
        {rows.map(row => {
          const { option, extra } = describe(row)
          const slot = chosen.indexOf(row.key)
          return (
            <tr key={row.key} className="border-t border-border/60">
              <th
                scope="row"
                className="sticky left-0 z-10 bg-card py-2 pl-4 pr-3 text-left font-normal sm:whitespace-nowrap sm:pl-5"
              >
                <span className="flex items-start gap-2">
                  <button
                    type="button"
                    aria-pressed={slot >= 0}
                    aria-label={`${texts.compare}: ${option} ${extra}`.trim()}
                    title={texts.compare}
                    onClick={() => onToggle(row.key)}
                    className="-m-2 rounded-full p-2 pt-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {slot >= 0 ? (
                      <SlotBadge slot={slot} />
                    ) : (
                      <span className="block h-4 w-4 rounded-full border border-muted-foreground/50" />
                    )}
                  </button>
                  <span>
                    <button
                      type="button"
                      disabled={!canOpen}
                      onClick={() => onOpen(row, option)}
                      title={texts.open}
                      className="group inline-flex items-start gap-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span>
                        <span className="whitespace-nowrap">{option}</span>
                        {extra && (
                          <span className="block text-xs text-muted-foreground">
                            {extra}
                          </span>
                        )}
                      </span>
                      {canOpen && (
                        <ArrowUpRight className="mt-0.5 hidden h-3.5 w-3.5 shrink-0 text-muted-foreground group-hover:text-foreground sm:block" />
                      )}
                    </button>
                    {!isWithinLimits(row) && (
                      <span className="block text-xs text-amber-600 dark:text-amber-400">
                        {texts.outsideLimits}
                      </span>
                    )}
                  </span>
                </span>
              </th>
              {cells(row)}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
