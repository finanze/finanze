import { Fragment, useState } from "react"
import { ChevronRight } from "lucide-react"

import {
  LOAN_COLORS,
  type LoanChartProps,
} from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatDate, formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { LoanPeriod } from "@/types/loanSimulation"
import { groupPeriods, type LoanBar } from "@/utils/loanChart"
import { groupBy } from "@/utils/rentalFinancings"

/** The ones of a short loan are shown without grouping them by years. */
const MAX_UNGROUPED = 24
/** Where the column of the repayments is, if there is any. */
const REPAID = 3

/** Every installment, by years. */
export function ScheduleTable({
  simulation,
  columns,
  activeId,
}: Omit<LoanChartProps, "currency">) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan
  const [isLoanChosen, setIsLoanChosen] = useState(false)
  const [openYears, setOpenYears] = useState<string[]>([])

  const active = columns.find(column => column.id === activeId)
  const shown = active && !isLoanChosen ? active : null
  const periods = (shown?.result ?? simulation.loan).periods ?? []
  const hasRepaid = periods.some(period => period.repaid > 0)
  const isGrouped = periods.length > MAX_UNGROUPED

  const headers = [
    texts.chart.installment,
    texts.chart.interests,
    texts.chart.principal,
    ...(hasRepaid ? [texts.chart.repaid] : []),
    texts.chart.outstanding,
  ]
  const amounts = (row: LoanPeriod | LoanBar) => [
    row.interests + row.principal,
    row.interests,
    row.principal,
    ...(hasRepaid ? [row.repaid] : []),
    row.outstanding,
  ]
  const cells = (row: LoanPeriod | LoanBar, decimals: number) =>
    amounts(row).map((amount, index) => (
      <td
        key={headers[index]}
        className="whitespace-nowrap py-1.5 pl-1.5 text-right sm:pl-3"
      >
        {hasRepaid && index === REPAID && amount === 0 ? (
          "–"
        ) : (
          <Sensitive>
            {/* without the symbol, so every column fits in a phone */}
            {formatNumber(amount, locale, {
              minimumFractionDigits: decimals,
              maximumFractionDigits: decimals,
            })}
          </Sensitive>
        )}
      </td>
    ))
  const installments = (rows: LoanPeriod[], className?: string) =>
    rows.map(row => (
      <tr key={row.date} className={className}>
        <th
          scope="row"
          className="sticky left-0 whitespace-nowrap bg-card py-1.5 text-left font-normal"
        >
          {formatDate(
            row.date,
            locale,
            // the year is the one of the group
            isGrouped ? { day: "numeric", month: "short" } : undefined,
          )}
        </th>
        {cells(row, 2)}
      </tr>
    ))

  return (
    <div className="space-y-3">
      {active && (
        <div className="flex flex-wrap gap-1.5">
          {[
            {
              label: texts.withoutRepayments,
              color: LOAN_COLORS.loan,
              isLoan: true,
            },
            { label: active.label, color: active.color, isLoan: false },
          ].map(({ label, color, isLoan }) => (
            <button
              key={label}
              type="button"
              aria-pressed={isLoan === !shown}
              onClick={() => setIsLoanChosen(isLoan)}
              className={cn(
                "inline-flex h-8 max-w-full items-center gap-2 rounded-full border px-3 text-xs",
                isLoan === !shown
                  ? "border-foreground/40 bg-muted font-medium"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <span
                className="h-2 w-2 shrink-0 rounded-full"
                style={{ backgroundColor: color }}
              />
              <span className="truncate">
                <Sensitive>{label}</Sensitive>
              </span>
            </button>
          ))}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-xs tabular-nums sm:text-sm">
          <thead className="text-xs text-muted-foreground">
            <tr>
              <th
                scope="col"
                className="sticky left-0 bg-card pb-2 text-left align-bottom font-normal"
              >
                {isGrouped ? texts.chart.year : texts.chart.date}
              </th>
              {headers.map(header => (
                <th
                  key={header}
                  scope="col"
                  className="pb-2 pl-1.5 text-right align-bottom font-normal sm:whitespace-nowrap sm:pl-3"
                >
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {isGrouped
              ? groupBy(periods, period => period.date.slice(0, 4)).map(
                  ([year, rows]) => {
                    const isOpen = openYears.includes(year)
                    const [total] = groupPeriods(rows, "year", Number(year))
                    return (
                      <Fragment key={year}>
                        <tr>
                          <th
                            scope="row"
                            className="sticky left-0 bg-card text-left font-normal"
                          >
                            <button
                              type="button"
                              aria-expanded={isOpen}
                              onClick={() =>
                                setOpenYears(previous =>
                                  isOpen
                                    ? previous.filter(open => open !== year)
                                    : [...previous, year],
                                )
                              }
                              className="flex items-center gap-1 rounded py-1.5 pr-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            >
                              <ChevronRight
                                className={cn(
                                  "h-3.5 w-3.5 text-muted-foreground transition-transform",
                                  isOpen && "rotate-90",
                                )}
                              />
                              {year}
                            </button>
                          </th>
                          {cells(total, 0)}
                        </tr>
                        {isOpen &&
                          installments(
                            rows,
                            "text-[11px] text-muted-foreground sm:text-xs",
                          )}
                      </Fragment>
                    )
                  },
                )
              : installments(periods)}
          </tbody>
        </table>
      </div>
    </div>
  )
}
