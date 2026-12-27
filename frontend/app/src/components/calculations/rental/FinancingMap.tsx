import {
  FinancingDetails,
  isWithinLimits,
  slotColor,
  useFinancingTexts,
  type FinancingRow,
  type FinancingViewProps,
} from "@/components/calculations/rental/financings"
import { Sensitive } from "@/components/ui/Sensitive"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import { axisTicks, groupBy } from "@/utils/rentalFinancings"

const HEIGHT = 360
const MIN_COLUMN_WIDTH = 28
const COLUMN = "min-w-7 max-w-11 flex-1"
const MIN_BAND_WIDTH = 54
/** With less room than this between two terms their numbers do not fit. */
const MIN_GAP = 16

interface FinancingMapProps extends FinancingViewProps {
  /** Null when it was not said how much there is. */
  availableCash: number | null
  maxDebtRatio: number
}

/** A column for each mortgage, placed by the money that has to be put in. */
export function FinancingMap({
  rows,
  isShown,
  figures,
  figure,
  chosen,
  onToggle,
  currency,
  availableCash,
  maxDebtRatio,
}: FinancingMapProps) {
  const { t } = useI18n()
  const { mode } = useDataDisplayMode()
  const texts = t.calculations.rental.financings
  const { describe, money, tick } = useFinancingTexts(currency)

  const points = rows.flatMap(row => {
    const value = figure.value(row.analysis)
    return isShown(row) && value != null ? [{ row, value }] : []
  })
  if (points.length === 0) return null

  const limit = figure.key === "debtRatio" ? maxDebtRatio : null
  const values = points.map(point => point.value)
  const all = limit === null ? values : [...values, limit]
  const margin = (Math.max(...all) - Math.min(...all) || 1) * 0.06
  const min = Math.min(...all) - margin
  const max = Math.max(...all) + margin
  const heightOf = (value: number) => ((value - min) / (max - min)) * 100
  const ticks = axisTicks(min, max).map(value => ({
    value,
    text: mode === DataDisplayMode.PRIVATE ? "••••" : tick(figure, value),
  }))

  const bands = groupBy(points, ({ row }) =>
    Math.round(row.analysis.own_capital),
  )
    .sort(([a], [b]) => a - b)
    .map(([ownCapital, group]) => ({
      ownCapital,
      columns: groupBy(
        group,
        ({ row }) =>
          `${row.mortgageId}|${row.inputs.extraLoans.map(l => l.id)}`,
      ),
    }))
  const isBeyond = (ownCapital: number) =>
    availableCash !== null && ownCapital > Math.round(availableCash)
  const firstBeyond = bands.findIndex(band => isBeyond(band.ownCapital))

  const gaps = bands.flatMap(({ columns }) =>
    columns.flatMap(([, column]) =>
      column
        .map(point => point.value)
        .sort((a, b) => a - b)
        .flatMap((value, index, sorted) =>
          index > 0 ? [value - sorted[index - 1]] : [],
        ),
    ),
  )
  const hasNumbers =
    (Math.min(...gaps, Infinity) / (max - min)) * HEIGHT >= MIN_GAP

  const dot = (row: FinancingRow) => {
    const slot = chosen.indexOf(row.key)
    const isWithin = isWithinLimits(row)
    const hasExtra = row.inputs.extraLoans.length > 0
    return (
      <span
        className={cn(
          "flex items-center justify-center rounded-full text-[10px] font-semibold tabular-nums leading-none ring-2 ring-card group-focus-visible:ring-ring",
          hasNumbers ? "h-5 w-5" : "h-3 w-3",
          slot >= 0
            ? "text-white"
            : hasExtra
              ? cn(
                  "border-[1.5px] bg-card",
                  isWithin
                    ? "border-zinc-600 dark:border-zinc-300"
                    : "border-zinc-300 text-zinc-400 dark:border-zinc-700 dark:text-zinc-500",
                )
              : isWithin
                ? "bg-zinc-600 text-white dark:bg-zinc-300 dark:text-zinc-900"
                : "bg-zinc-200 text-zinc-500 dark:bg-zinc-800 dark:text-zinc-400",
        )}
        style={{ backgroundColor: slot >= 0 ? slotColor(slot) : undefined }}
      >
        {hasNumbers && row.inputs.loanYears}
      </span>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex gap-2 text-[11px] leading-none text-muted-foreground">
        <div className="relative mt-6 shrink-0" style={{ height: HEIGHT }}>
          {ticks.map(({ value, text }) => (
            <span
              key={value}
              className="absolute right-0 translate-y-1/2 whitespace-nowrap tabular-nums"
              style={{ bottom: `${heightOf(value)}%` }}
            >
              {text}
            </span>
          ))}
          {/* the longest one makes room for the rest, which are out of flow */}
          {ticks.map(({ value, text }) => (
            <span
              key={value}
              aria-hidden
              className="block h-0 overflow-hidden whitespace-nowrap tabular-nums"
            >
              {text}
            </span>
          ))}
        </div>
        <div className="min-w-0 flex-1 overflow-x-auto">
          <div className="relative w-max min-w-full pt-6">
            <div
              className="pointer-events-none absolute inset-x-0 top-6"
              style={{ height: HEIGHT }}
            >
              {ticks.map(({ value }) => (
                <div
                  key={value}
                  className={cn(
                    "absolute inset-x-0 border-t",
                    value === 0 && "border-muted-foreground",
                  )}
                  style={{ bottom: `${heightOf(value)}%` }}
                />
              ))}
              {limit !== null && (
                <div
                  className="absolute inset-x-0 border-t border-dashed border-muted-foreground"
                  style={{ bottom: `${heightOf(limit)}%` }}
                >
                  <span className="absolute bottom-1 left-1 whitespace-nowrap">
                    {texts.maxDebtRatio.replace("{rate}", tick(figure, limit))}
                  </span>
                </div>
              )}
            </div>
            <div className="relative flex">
              {bands.map(({ ownCapital, columns }, index) => (
                <div
                  key={ownCapital}
                  className="flex-1"
                  style={{
                    minWidth: Math.max(
                      columns.length * MIN_COLUMN_WIDTH,
                      MIN_BAND_WIDTH,
                    ),
                  }}
                >
                  <div
                    className={cn(
                      "relative flex justify-center",
                      isBeyond(ownCapital) && "bg-muted-foreground/10",
                      index === firstBeyond &&
                        "border-l border-dashed border-muted-foreground",
                    )}
                    style={{ height: HEIGHT }}
                  >
                    {index === firstBeyond && (
                      <span
                        className={cn(
                          "absolute bottom-full mb-1.5 whitespace-nowrap",
                          index > bands.length / 2 ? "right-full" : "left-0",
                        )}
                      >
                        <Sensitive className="text-muted-foreground">
                          {texts.availableCash.replace(
                            "{amount}",
                            money(availableCash!),
                          )}
                        </Sensitive>
                      </span>
                    )}
                    {columns.map(([key, column]) => {
                      const heights = column.map(p => heightOf(p.value))
                      const lowest = Math.min(...heights)
                      return (
                        <div key={key} className={cn("relative", COLUMN)}>
                          <div
                            className="absolute left-1/2 w-px bg-muted-foreground/50"
                            style={{
                              bottom: `${lowest}%`,
                              height: `${Math.max(...heights) - lowest}%`,
                            }}
                          />
                          {column.map(({ row, value }) => {
                            const isChosen = chosen.includes(row.key)
                            const { option, extra } = describe(row)
                            return (
                              <FinancingDetails
                                key={row.key}
                                row={row}
                                figures={figures}
                                currency={currency}
                                side="right"
                              >
                                <button
                                  type="button"
                                  aria-label={`${option} ${extra}`.trim()}
                                  aria-pressed={isChosen}
                                  onClick={() => onToggle(row.key)}
                                  className={cn(
                                    "group absolute left-1/2 flex h-6 w-6 -translate-x-1/2 translate-y-1/2 items-center justify-center rounded-full text-foreground outline-none hover:z-20",
                                    isChosen && "z-10",
                                  )}
                                  style={{ bottom: `${heightOf(value)}%` }}
                                >
                                  {dot(row)}
                                </button>
                              </FinancingDetails>
                            )
                          })}
                        </div>
                      )
                    })}
                  </div>
                  <div
                    className={cn(
                      "mt-2 space-y-1 pb-1 text-center",
                      index > 0 && "border-l",
                    )}
                  >
                    <div className="flex justify-center">
                      {columns.map(([key, [{ row }]]) => (
                        <div
                          key={key}
                          className={cn(
                            "space-y-1 whitespace-nowrap text-[10px]",
                            COLUMN,
                          )}
                        >
                          <p className="text-[11px] font-medium text-foreground">
                            {describe(row).share}
                          </p>
                          <p>{describe(row).rate}</p>
                        </div>
                      ))}
                    </div>
                    <p className="whitespace-nowrap px-1 pt-0.5">
                      <Sensitive className="text-muted-foreground">
                        {money(ownCapital)}
                      </Sensitive>
                    </p>
                  </div>
                </div>
              ))}
            </div>
            <p className="pt-1 text-right">
              {t.calculations.rental.figures.ownCapital}
            </p>
          </div>
        </div>
      </div>

      <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
        <li className="flex items-center gap-1.5">
          <span className="h-3 w-3 rounded-full bg-zinc-600 dark:bg-zinc-300" />
          {texts.onlyMortgage}
        </li>
        {rows.some(row => row.inputs.extraLoans.length > 0) && (
          <li className="flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-full border-[1.5px] border-zinc-600 dark:border-zinc-300" />
            {texts.withExtraLoan}
          </li>
        )}
        {points.some(({ row }) => !isWithinLimits(row)) && (
          <li className="flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-full bg-zinc-200 dark:bg-zinc-800" />
            {texts.outsideLimits}
          </li>
        )}
      </ul>
    </div>
  )
}
