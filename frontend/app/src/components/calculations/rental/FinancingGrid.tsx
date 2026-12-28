import {
  FinancingDetails,
  isWithinLimits,
  SlotBadge,
  slotColor,
  useFinancingTexts,
  type FinancingRow,
  type FinancingViewProps,
} from "@/components/calculations/rental/financings"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { groupBy, shadeOf, type Shade } from "@/utils/rentalFinancings"

const POSITIVE_RGB = "22, 163, 74"
const NEGATIVE_RGB = "239, 68, 68"

const shadeColor = ({ isNegative, strength }: Shade) =>
  `rgba(${isNegative ? NEGATIVE_RGB : POSITIVE_RGB}, ${0.06 + 0.4 * strength})`

const extraLoansOf = ({ inputs }: FinancingRow) =>
  inputs.extraLoans.map(loan => loan.id).join()

/** A box for each mortgage and term, apart when there is another loan. */
export function FinancingGrid({
  rows,
  isShown,
  figures,
  figure,
  chosen,
  onToggle,
  currency,
}: FinancingViewProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental.financings
  const { describe, money, short } = useFinancingTexts(currency)

  const valueOf = (row: FinancingRow) => figure.value(row.analysis) ?? null
  // what the bank would not lend does not count to tell which one is better
  const values = rows
    .filter(row => isShown(row) && isWithinLimits(row))
    .map(valueOf)
    .filter(value => value !== null)
  const best = figure.lowFirst ? Math.min(...values) : Math.max(...values)
  const hasBest = values.some(value => value !== best)
  const hasNegative = values.some(value => value < 0)
  const groups = groupBy(rows, extraLoansOf)
  const years = groupBy(rows, row => row.inputs.loanYears)

  return (
    <div className="space-y-4">
      <div
        className="grid gap-x-8 gap-y-5"
        style={{
          gridTemplateColumns: `repeat(auto-fit, minmax(min(100%, ${8 + years.length * 4.5}rem), 1fr))`,
        }}
      >
        {groups.map(([group, options]) => (
          <div key={group} className="min-w-0 overflow-x-auto pr-1">
            <table className="w-full border-separate border-spacing-0.5">
              {groups.length > 1 && (
                <caption className="pb-1 pl-0.5 text-left text-sm font-medium">
                  {describe(options[0]).extra || texts.onlyMortgage}
                </caption>
              )}
              <thead>
                <tr className="text-xs text-muted-foreground">
                  <td />
                  {years.map(([year]) => (
                    <th
                      key={year}
                      scope="col"
                      className="whitespace-nowrap pb-2 font-normal"
                    >
                      {texts.term.replace("{years}", year)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {groupBy(options, row => row.mortgageId).map(
                  ([mortgageId, terms]) => (
                    <tr key={mortgageId}>
                      <th
                        scope="row"
                        className="sticky left-0 z-10 w-px whitespace-nowrap bg-card pr-3 text-left text-xs font-normal leading-tight sm:text-sm sm:leading-tight"
                      >
                        {describe(terms[0]).mortgage}
                        <span className="block text-[11px] text-muted-foreground sm:text-xs">
                          <Sensitive className="text-muted-foreground">
                            {texts.ownMoney.replace(
                              "{amount}",
                              money(terms[0].analysis.own_capital),
                            )}
                          </Sensitive>
                        </span>
                      </th>
                      {years.map(([year]) => {
                        const row = terms.find(
                          term =>
                            term.inputs.loanYears === year && isShown(term),
                        )
                        if (!row) return <td key={year} />

                        const value = valueOf(row)
                        const slot = chosen.indexOf(row.key)
                        const isChosen = slot >= 0
                        const isWithin = isWithinLimits(row)
                        return (
                          <td key={year} className="p-0">
                            <FinancingDetails
                              row={row}
                              figures={figures}
                              currency={currency}
                            >
                              <button
                                type="button"
                                aria-pressed={isChosen}
                                onClick={() => onToggle(row.key)}
                                className={cn(
                                  "relative flex h-11 w-full flex-col items-center justify-center whitespace-nowrap rounded-md px-1.5 text-xs tabular-nums hover:ring-1 hover:ring-foreground/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm",
                                  isChosen
                                    ? "border-2"
                                    : isWithin
                                      ? ""
                                      : "border",
                                  !isWithin && "text-muted-foreground",
                                )}
                                style={{
                                  backgroundColor:
                                    isWithin && value !== null
                                      ? shadeColor(
                                          shadeOf(
                                            value,
                                            values,
                                            figure.lowFirst,
                                          ),
                                        )
                                      : undefined,
                                  borderColor: isChosen
                                    ? slotColor(slot)
                                    : undefined,
                                }}
                              >
                                <span className="sr-only">
                                  {describe(row).option}{" "}
                                  {describe(row).extra}{" "}
                                </span>
                                <span>
                                  {value === null ? (
                                    t.common.notAvailable
                                  ) : (
                                    <Sensitive>
                                      {short(figure, value)}
                                    </Sensitive>
                                  )}
                                </span>
                                {hasBest && isWithin && value === best && (
                                  <span className="text-[10px] leading-none">
                                    {figure.lowFirst
                                      ? texts.lowest
                                      : texts.highest}
                                  </span>
                                )}
                                {isChosen && (
                                  <SlotBadge
                                    slot={slot}
                                    className="absolute -right-1 -top-1.5 ring-2 ring-card"
                                  />
                                )}
                              </button>
                            </FinancingDetails>
                          </td>
                        )
                      })}
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        ))}
      </div>

      <ul className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
        {hasNegative ? (
          [true, false].map(isNegative => (
            <li key={String(isNegative)} className="flex items-center gap-1.5">
              <span
                className="h-3.5 w-3.5 rounded"
                style={{
                  backgroundColor: shadeColor({ isNegative, strength: 1 }),
                }}
              />
              {isNegative ? texts.negative : texts.positive}
            </li>
          ))
        ) : (
          <li className="flex items-center gap-1.5">
            {figure.lowFirst ? texts.more : texts.less}
            <span
              className="h-2.5 w-16 rounded"
              style={{
                backgroundImage: `linear-gradient(to right, ${[0, 1]
                  .map(strength => shadeColor({ isNegative: false, strength }))
                  .join()})`,
              }}
            />
            {figure.lowFirst ? texts.less : texts.more}
          </li>
        )}
        {rows.some(row => isShown(row) && !isWithinLimits(row)) && (
          <li className="flex items-center gap-1.5">
            <span className="h-3.5 w-3.5 rounded border" />
            {texts.outsideLimits}
          </li>
        )}
      </ul>
    </div>
  )
}
