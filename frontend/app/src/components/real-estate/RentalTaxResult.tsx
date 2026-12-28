import { useId, useState } from "react"
import { ChevronDown } from "lucide-react"

import { Collapse } from "@/components/ui/Collapse"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency, formatPercentTick } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalReturns } from "@/types/rental"
import type { RentalTaxSettings } from "@/utils/rentalTax"

interface RentalTaxResultProps {
  returns: RentalReturns
  settings: RentalTaxSettings
  currency: string
  /** Twelve for a year. */
  months: number
}

/** The tax, and how it is reached from the rent when it is opened. */
export function RentalTaxResult({
  returns,
  settings: { tax: rules, rate },
  currency,
  months,
}: RentalTaxResultProps) {
  const { t, locale } = useI18n()
  const texts = t.realEstate.taxes
  const contentId = useId()
  const [isOpen, setIsOpen] = useState(false)
  if (returns.tax === null) return null

  const { tax_detail: detail } = returns
  const isSaving = returns.tax < 0
  const money = (monthly: number) => (
    <Sensitive>{formatCurrency(monthly * months, locale, currency)}</Sensitive>
  )
  const appliedRate = (rate ?? 0) + (isSaving ? 0 : rules.surcharge_rate)
  const subtracted: [string, number][] = [
    [texts.deductions.costs, detail.costs],
    [texts.deductions.interests, detail.interests],
    [texts.deductions.amortizations, detail.amortizations],
    [
      `${texts.reduction} (${formatPercentTick(rules.reduction_rate, locale)})`,
      detail.reduction,
    ],
  ]

  return (
    <div
      className={cn(
        "rounded-md text-sm",
        isSaving
          ? "bg-green-50 text-green-700 dark:bg-green-900/20 dark:text-green-300"
          : "bg-orange-50 text-orange-700 dark:bg-orange-900/20 dark:text-orange-300",
      )}
    >
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-controls={contentId}
        className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left"
      >
        <span>
          {
            (isSaving ? texts.savedTax : texts.tax)[
              months === 1 ? "monthly" : "yearly"
            ]
          }
        </span>
        <span className="flex shrink-0 items-center gap-1.5 font-medium">
          {money(Math.abs(returns.tax))}
          <ChevronDown
            className={cn(
              "h-4 w-4 transition-transform",
              isOpen && "rotate-180",
            )}
          />
        </span>
      </button>
      <Collapse open={isOpen} id={contentId}>
        <dl className="space-y-1 px-3 pb-3 text-xs">
          <Row label={texts.rent}>{money(returns.income)}</Row>
          {subtracted.map(
            ([label, amount]) =>
              amount > 0 && (
                <Row key={label} label={label}>
                  −{money(amount)}
                </Row>
              ),
          )}
          <Row
            label={texts.base}
            className="border-t border-current pt-1 font-medium"
          >
            {money(detail.base)}
          </Row>
          <Row label={texts.appliedRate}>
            {formatPercentTick(appliedRate, locale)}
          </Row>
        </dl>
        {isSaving && <p className="px-3 pb-3 text-xs">{texts.savedTaxHint}</p>}
      </Collapse>
    </div>
  )
}

interface RowProps {
  label: string
  children: React.ReactNode
  className?: string
}

const Row = ({ label, children, className }: RowProps) => (
  <div className={cn("flex justify-between gap-3", className)}>
    <dt>{label}</dt>
    <dd className="tabular-nums">{children}</dd>
  </div>
)
