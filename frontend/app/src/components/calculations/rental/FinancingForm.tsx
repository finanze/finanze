import { X } from "lucide-react"

import {
  ExtraLoans,
  QUIET_BUTTON,
} from "@/components/calculations/rental/LoanFields"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import {
  FINANCING_YEARS,
  type FinancingOptions,
  type MortgageOption,
} from "@/utils/rentalScenario"

const MAX_MORTGAGES = 6

export const chipClass = (isPressed: boolean) =>
  cn(
    "h-8 min-w-10 rounded-full border px-3 text-sm transition-colors",
    isPressed
      ? "border-foreground/40 bg-muted font-medium"
      : "text-muted-foreground hover:text-foreground",
  )

interface FinancingFormProps {
  options: FinancingOptions
  onChange: (options: FinancingOptions) => void
  symbol: string
  className?: string
}

/** The mortgages, terms and other loans that are combined. */
export function FinancingForm({
  options,
  onChange,
  symbol,
  className,
}: FinancingFormProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental
  const { mortgages, years, extraLoans } = options

  const updateMortgage = (id: string, changes: Partial<MortgageOption>) =>
    onChange({
      ...options,
      mortgages: mortgages.map(m => (m.id === id ? { ...m, ...changes } : m)),
    })
  // the last one stays, as without a term there is nothing to work out
  const toggleYears = (value: number) => {
    const next = years.includes(value)
      ? years.filter(y => y !== value)
      : [...years, value].sort((a, b) => a - b)
    if (next.length > 0) onChange({ ...options, years: next })
  }

  return (
    <div className={cn("grid gap-x-8 gap-y-5 md:grid-cols-2", className)}>
      <div className="space-y-2">
        <p className="text-sm font-medium">{texts.financings.mortgages}</p>
        {mortgages.map(mortgage => (
          <div key={mortgage.id} className="flex items-center gap-2">
            <DecimalInput
              value={mortgage.financed}
              onStringChange={financed =>
                updateMortgage(mortgage.id, { financed })
              }
              aria-label={texts.fields.financed}
              suffix="%"
              className="h-9"
            />
            <DecimalInput
              value={mortgage.interestRate}
              onStringChange={interestRate =>
                updateMortgage(mortgage.id, { interestRate })
              }
              aria-label={texts.fields.interestRate}
              suffix="%"
              className="h-9"
            />
            <button
              type="button"
              onClick={() =>
                onChange({
                  ...options,
                  mortgages: mortgages.filter(m => m !== mortgage),
                })
              }
              aria-label={texts.financings.removeMortgage}
              className={cn("shrink-0 p-1", QUIET_BUTTON)}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
        {mortgages.length < MAX_MORTGAGES && (
          <button
            type="button"
            onClick={() =>
              onChange({
                ...options,
                mortgages: [
                  ...mortgages,
                  {
                    id: `${Date.now()}`,
                    financed: "",
                    interestRate: mortgages.at(-1)?.interestRate ?? "3",
                  },
                ],
              })
            }
            className={cn("text-xs", QUIET_BUTTON)}
          >
            {texts.financings.addMortgage}
          </button>
        )}
        <p className="text-xs text-muted-foreground">
          {texts.financings.mortgagesHint}
        </p>
      </div>
      <div className="space-y-5">
        <div className="space-y-2">
          <p className="text-sm font-medium">{texts.financings.years}</p>
          <div className="flex flex-wrap gap-1.5">
            {FINANCING_YEARS.map(value => (
              <button
                key={value}
                type="button"
                aria-pressed={years.includes(value)}
                onClick={() => toggleYears(value)}
                className={chipClass(years.includes(value))}
              >
                {value}
              </button>
            ))}
          </div>
        </div>
        <div className="space-y-3">
          <p className="text-sm font-medium">{texts.financings.extraLoans}</p>
          <div className="grid grid-cols-2 gap-3 [&>fieldset:first-child]:border-t-0 [&>fieldset:first-child]:pt-0">
            <ExtraLoans
              loans={extraLoans}
              onChange={next => onChange({ ...options, extraLoans: next })}
              symbol={symbol}
            />
          </div>
        </div>
      </div>
    </div>
  )
}
