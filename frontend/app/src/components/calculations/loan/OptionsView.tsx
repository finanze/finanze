import { useMemo, useState } from "react"

import { useLoanMoney } from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs"
import { useCalculationFigures } from "@/hooks/useCalculationFigures"
import { useI18n } from "@/i18n"
import { formatDate, formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { simulateLoan } from "@/services/api"
import type {
  LoanSchedule,
  LoanSimulationRequest,
  RepaymentEffect,
} from "@/types/loanSimulation"
import {
  buildOptionsRequest,
  effectOf,
  effectsOf,
  repaymentOptions,
  type LoanScenario,
} from "@/utils/loanCalculation"
import { formatShortAmount } from "@/utils/chartAxis"
import { formatShortDuration } from "@/utils/loanChart"
import { shadeOf } from "@/utils/rentalFinancings"
import { MAX_SCENARIOS, scenarioColor } from "@/utils/rentalScenario"
import { parseNumberInput } from "@/utils/manualData"

const POSITIVE_RGB = "22, 163, 74"
const NEGATIVE_RGB = "239, 68, 68"
/** The rest would not fit in a phone. */
const MOBILE_MOMENTS = 4

interface OptionsViewProps {
  request: LoanSimulationRequest
  loan: LoanSchedule
  scenarios: LoanScenario[]
  onAdd: (amount: number, date: string, effect: RepaymentEffect) => void
  onRemove: (id: string) => void
  currency: string
}

/** What a single repayment saves, by how much and when. */
export function OptionsView({
  request,
  loan,
  scenarios,
  onAdd,
  onRemove,
  currency,
}: OptionsViewProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan
  const { money } = useLoanMoney(currency)
  const [chosenEffect, setEffect] = useState<RepaymentEffect>("TERM")
  const effects = effectsOf(request)
  const effect = effectOf(chosenEffect, request)

  const options = useMemo(
    () =>
      repaymentOptions(request.principal, request.first_installment, loan.end),
    [request.principal, request.first_installment, loan.end],
  )
  const { amounts, moments } = options
  const figures = useCalculationFigures(
    { options: buildOptionsRequest(request, options, effect) },
    simulateLoan,
    `loan.options.${effect}`,
  ).options
  const analysis = figures?.analysis
  const results = analysis?.scenarios ?? []
  // the ones of another loan may have other amounts and dates
  const isReady = results.length === amounts.length * moments.length
  const savings = results.map(result => result.savings)
  const isFull = scenarios.length >= MAX_SCENARIOS

  const scenarioOf = (amount: number, date: string) =>
    scenarios.find(
      ({ repayments }) =>
        repayments.length === 1 &&
        repayments[0].frequency === "ONCE" &&
        effectOf(repayments[0].effect, request) === effect &&
        repayments[0].date === date &&
        parseNumberInput(repayments[0].amount) === amount,
    )

  if (moments.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">{texts.options.tooShort}</p>
    )
  }
  return (
    <div className="space-y-4">
      {effects.length > 1 && (
        <Tabs
          value={effect}
          onValueChange={value => setEffect(value as RepaymentEffect)}
        >
          <TabsList className="h-9">
            {effects.map(value => (
              <TabsTrigger key={value} value={value} className="py-1">
                {texts.repayments.effects[value]}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      )}

      <table
        className={cn(
          "w-full table-fixed border-separate border-spacing-0.5 transition-opacity",
          (figures?.isUpdating || !isReady) && "opacity-60 delay-500",
        )}
        aria-busy={figures?.isUpdating}
      >
        <thead>
          <tr className="text-xs text-muted-foreground">
            <td className="w-9 sm:w-11" />
            {moments.map(({ months, date }, column) => (
              <th
                key={date}
                scope="col"
                className={cn(
                  "pb-2 font-normal",
                  column >= MOBILE_MOMENTS && "max-sm:hidden",
                )}
              >
                {formatDate(date, locale, {
                  month: "short",
                  year: "numeric",
                })}
                <span className="block text-[11px]">
                  {formatNumber(months < 12 ? months : months / 12, locale, {
                    style: "unit",
                    unit: months < 12 ? "month" : "year",
                    unitDisplay: "long",
                  })}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {amounts.map((amount, row) => (
            <tr key={amount}>
              <th
                scope="row"
                className="whitespace-nowrap pr-1.5 text-left text-xs font-normal sm:text-sm"
              >
                <Sensitive>{formatShortAmount(amount, locale)}</Sensitive>
              </th>
              {moments.map(({ date }, column) => {
                const result = isReady
                  ? results[row * moments.length + column]
                  : undefined
                const chosen = scenarioOf(amount, date)
                const shade = result && shadeOf(result.savings, savings)
                return (
                  <td
                    key={date}
                    className={cn(
                      "p-0",
                      column >= MOBILE_MOMENTS && "max-sm:hidden",
                    )}
                  >
                    <button
                      type="button"
                      aria-pressed={Boolean(chosen)}
                      disabled={!result || (isFull && !chosen)}
                      onClick={() =>
                        chosen
                          ? onRemove(chosen.id)
                          : onAdd(amount, date, effect)
                      }
                      className={cn(
                        "flex h-12 w-full flex-col items-center justify-center rounded-md px-0.5 text-xs tabular-nums hover:ring-1 hover:ring-foreground/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:hover:ring-0 sm:text-sm",
                        chosen && "border-2 font-semibold",
                      )}
                      style={{
                        backgroundColor:
                          shade &&
                          `rgba(${shade.isNegative ? NEGATIVE_RGB : POSITIVE_RGB}, ${0.06 + 0.4 * shade.strength})`,
                        borderColor: chosen && scenarioColor(chosen),
                      }}
                    >
                      {result && (
                        <>
                          <Sensitive>{money(result.savings)}</Sensitive>
                          <span className="max-w-full truncate text-[10px] font-normal leading-tight text-muted-foreground max-sm:tracking-tight sm:px-0.5 sm:text-[11px]">
                            {effect === "TERM" ? (
                              `−${formatShortDuration(result.end, loan.end, locale)}`
                            ) : (
                              <Sensitive className="text-muted-foreground">
                                {texts.options.lessInstallment.replace(
                                  "{amount}",
                                  money(result.installment_drop),
                                )}
                              </Sensitive>
                            )}
                          </span>
                        </>
                      )}
                    </button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
