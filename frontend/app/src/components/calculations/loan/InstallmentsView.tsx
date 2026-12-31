import {
  LOAN_COLORS,
  Swatch,
  useLoanMoney,
  type LoanChartProps,
} from "@/components/calculations/loan/chartParts"
import { InstallmentsChart } from "@/components/calculations/loan/InstallmentsChart"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { barScale, groupPeriods, type LoanGrouping } from "@/utils/loanChart"

const HATCHED =
  "repeating-linear-gradient(135deg, hsl(var(--muted-foreground) / 0.6) 0 1.2px, transparent 1.2px 4px)"

interface InstallmentsViewProps extends LoanChartProps {
  grouping: LoanGrouping
  isInterestOnly: boolean
  onSelect: (id: string) => void
}

/** The loan as it is and, under it, what each scenario changes. */
export function InstallmentsView({
  simulation,
  columns,
  activeId,
  currency,
  grouping,
  isInterestOnly,
  onSelect,
}: InstallmentsViewProps) {
  const { t } = useI18n()
  const texts = t.calculations.loan
  const { money } = useLoanMoney(currency)

  const periods = simulation.loan.periods ?? []
  const firstYear = Number(periods[0]?.date.slice(0, 4))
  const loan = groupPeriods(periods, grouping, firstYear)
  const scenarios = columns.map(column => ({
    ...column,
    bars: groupPeriods(column.result.periods ?? [], grouping, firstYear),
  }))
  const top = barScale(
    loan,
    scenarios.map(({ bars }) => bars),
    isInterestOnly,
  )
  const chart = { loan, grouping, top, currency }

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        {columns.length > 0 && (
          <PanelTitle
            label={texts.withoutRepayments}
            color={LOAN_COLORS.loan}
            aside={texts.interestsOf.replace(
              "{amount}",
              money(simulation.loan.interests),
            )}
          />
        )}
        <InstallmentsChart
          {...chart}
          title={texts.chart.title}
          // on its own it does not share the scale with anything
          height={columns.length > 0 ? 200 : 280}
        />
      </div>

      {scenarios.length > 0 && (
        <div
          className={cn(
            "grid gap-x-6 gap-y-5",
            scenarios.length > 1 && "xl:grid-cols-2",
          )}
        >
          {scenarios.map(({ id, label, color, result, bars }) => (
            <div key={id} className="min-w-0 space-y-1">
              <button
                type="button"
                aria-pressed={id === activeId}
                onClick={() => onSelect(id)}
                className="block w-full rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <PanelTitle
                  label={label}
                  color={color}
                  isActive={id === activeId}
                  aside={(result.savings < 0
                    ? texts.losesOf
                    : texts.savesOf
                  ).replace("{amount}", money(Math.abs(result.savings)))}
                />
              </button>
              <InstallmentsChart
                {...chart}
                title={`${texts.chart.title}: ${label}`}
                scenario={{ bars, color }}
                height={190}
              />
            </div>
          ))}
        </div>
      )}

      <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
        {[
          [LOAN_COLORS.interests, texts.chart.interests],
          [LOAN_COLORS.principal, texts.chart.principal],
          ...(columns.length > 0
            ? [
                [
                  `linear-gradient(90deg, ${columns
                    .map(
                      ({ color }, index) =>
                        `${color} ${(index * 100) / columns.length}% ${((index + 1) * 100) / columns.length}%`,
                    )
                    .join()})`,
                  texts.chart.repaid,
                ],
                [HATCHED, texts.chart.noLongerPaid],
              ]
            : []),
        ].map(([background, label]) => (
          <li key={label} className="flex items-center gap-1.5">
            <Swatch background={background} />
            {label}
          </li>
        ))}
      </ul>
    </div>
  )
}

function PanelTitle({
  label,
  color,
  aside,
  isActive = false,
}: {
  label: string
  color: string
  aside: string
  isActive?: boolean
}) {
  return (
    <span className="flex items-start gap-2 text-xs sm:text-sm">
      <span
        className="mt-[0.2rem] h-2.5 w-2.5 shrink-0 rounded-full sm:mt-[0.3rem]"
        style={{ backgroundColor: color }}
      />
      <span className="min-w-0">
        <span className={cn("block truncate", isActive && "font-semibold")}>
          <Sensitive>{label}</Sensitive>
        </span>
        <span className="block text-xs text-muted-foreground">
          <Sensitive className="text-muted-foreground">{aside}</Sensitive>
        </span>
      </span>
    </span>
  )
}
