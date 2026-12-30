import type { ReactNode } from "react"

import {
  useLoanMoney,
  type LoanChartProps,
} from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatDate, formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { formatDuration } from "@/utils/loanChart"

const MUTED = "text-muted-foreground"

interface Cell {
  value: ReactNode
  note?: ReactNode
  /** The end is the only one with a note too long for a single line. */
  wrapsNote?: boolean
  className?: string
}

/** What each scenario saves, and since when it is better than investing. */
export function RepaymentComparison({
  simulation,
  columns,
  activeId,
  currency,
  onSelect,
}: LoanChartProps & { onSelect: (id: string) => void }) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan.comparison
  const { money } = useLoanMoney(currency)
  const { loan } = simulation

  const headers = [texts.savings, texts.end, texts.installment, texts.worthIt]
  const cellsOf = ({ result }: LoanChartProps["columns"][number]): Cell[] => {
    const less = loan.last_installment - result.last_installment
    const breakEven = result.break_even_return
    return [
      {
        value: <Sensitive>{money(result.savings)}</Sensitive>,
        className:
          result.savings < 0
            ? "text-red-600 dark:text-red-400"
            : "text-green-600 dark:text-green-400",
        note:
          result.fees > 0 ? (
            <Sensitive className={MUTED}>
              {texts.afterFees.replace("{amount}", money(result.fees))}
            </Sensitive>
          ) : (
            texts.inInterests
          ),
      },
      {
        value: formatDate(result.end, locale, {
          month: "short",
          year: "numeric",
        }),
        note:
          result.end < loan.end
            ? t.calculations.loan.sooner.replace(
                "{time}",
                formatDuration(result.end, loan.end, locale),
              )
            : texts.same,
        wrapsNote: true,
      },
      {
        value: <Sensitive>{money(result.last_installment, 2)}</Sensitive>,
        note:
          less > 0 ? (
            <Sensitive className={MUTED}>
              {texts.less.replace("{amount}", money(less, 2))}
            </Sensitive>
          ) : (
            texts.same
          ),
      },
      breakEven
        ? {
            value: formatNumber(breakEven, locale, {
              style: "percent",
              minimumFractionDigits: 2,
              maximumFractionDigits: 2,
            }),
            note: texts.perYear,
          }
        : { value: texts.never },
    ]
  }

  return (
    <table className="w-full text-sm max-sm:block">
      <thead className="text-xs text-muted-foreground max-sm:sr-only">
        <tr>
          <th scope="col" className="pb-2 pr-3 text-left font-normal">
            {texts.scenario}
          </th>
          {headers.map((header, index) => (
            <th
              key={header}
              scope="col"
              className={cn(
                "pb-2 text-right align-bottom font-normal",
                index < headers.length - 1 ? "pr-4" : "w-36",
              )}
            >
              {header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="max-sm:block max-sm:space-y-5">
        {columns.map(column => (
          <tr
            key={column.id}
            className="align-top max-sm:grid max-sm:grid-cols-2 max-sm:gap-x-4 max-sm:gap-y-3 sm:border-t"
          >
            <th
              scope="row"
              className="text-left font-normal max-sm:col-span-2 sm:py-2.5 sm:pr-3"
            >
              <button
                type="button"
                aria-pressed={column.id === activeId}
                onClick={() => onSelect(column.id)}
                className="flex items-start gap-2 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span
                  className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: column.color }}
                />
                <span>
                  <span
                    className={cn(column.id === activeId && "font-semibold")}
                  >
                    <Sensitive>{column.label}</Sensitive>
                  </span>
                  <span className="block text-xs text-muted-foreground">
                    <Sensitive className={MUTED}>
                      {texts.repaid.replace(
                        "{amount}",
                        money(column.result.repaid),
                      )}
                    </Sensitive>
                  </span>
                </span>
              </button>
            </th>
            {cellsOf(column).map(
              ({ value, note, wrapsNote, className }, index) => (
                <td
                  key={headers[index]}
                  className={cn(
                    "tabular-nums sm:py-2.5 sm:text-right",
                    index < headers.length - 1 && "sm:pr-4",
                  )}
                >
                  <span
                    aria-hidden
                    className="block text-xs text-muted-foreground sm:hidden"
                  >
                    {headers[index]}
                  </span>
                  <span className={cn("block font-semibold", className)}>
                    {value}
                  </span>
                  {note && (
                    <span
                      className={cn(
                        "block text-xs text-muted-foreground",
                        !wrapsNote && "sm:whitespace-nowrap",
                      )}
                    >
                      {note}
                    </span>
                  )}
                </td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
