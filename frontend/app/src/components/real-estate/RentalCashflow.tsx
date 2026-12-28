import { Sensitive } from "@/components/ui/Sensitive"
import { useCountVacancy } from "@/hooks/useCountVacancy"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalAnalysis } from "@/types/rental"
import { pickRentalReturns } from "@/utils/rental"

interface RentalCashflowProps {
  analysis: RentalAnalysis | null | undefined
  currency: string
}

/** Monthly cashflow of a rented property, before taxes. */
export function RentalCashflow({ analysis, currency }: RentalCashflowProps) {
  const { t, locale } = useI18n()
  const [countVacancy] = useCountVacancy()
  const cashflow = pickRentalReturns(analysis, countVacancy)?.cashflow

  if (cashflow == null) {
    return (
      <div className="font-semibold text-muted-foreground">
        {t.common.notAvailable}
      </div>
    )
  }

  return (
    <div
      className={cn(
        "font-semibold",
        cashflow >= 0
          ? "text-green-600 dark:text-green-400"
          : "text-red-600 dark:text-red-400",
      )}
    >
      <Sensitive>
        {cashflow >= 0 ? "+" : ""}
        {formatCurrency(cashflow, locale, currency)}
      </Sensitive>
    </div>
  )
}
