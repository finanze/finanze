import type { ReactNode } from "react"

import { useLoanMoney } from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatDate, formatNumber } from "@/lib/formatters"
import type { LoanSchedule } from "@/types/loanSimulation"
import type { InstallmentFrequency } from "@/types/position"

interface LoanFiguresProps {
  loan: LoanSchedule
  principal: number
  frequency: InstallmentFrequency
  currency: string
}

/** What the loan costs when nothing is repaid ahead of time. */
export function LoanFigures({
  loan,
  principal,
  frequency,
  currency,
}: LoanFiguresProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan.figures
  const { money } = useLoanMoney(currency)

  const figures: { label: string; value: ReactNode; hint?: ReactNode }[] = [
    {
      label: t.banking.installmentByFrequency[frequency],
      value: <Sensitive>{money(loan.first_installment, 2)}</Sensitive>,
      hint: loan.last_installment !== loan.first_installment && (
        <Sensitive className="text-muted-foreground">
          {texts.atTheEnd.replace("{amount}", money(loan.last_installment, 2))}
        </Sensitive>
      ),
    },
    {
      label: texts.interests,
      value: <Sensitive>{money(loan.interests)}</Sensitive>,
      hint: texts.shareOfLoan.replace(
        "{share}",
        formatNumber(loan.interests / principal, locale, {
          style: "percent",
          maximumFractionDigits: 0,
        }),
      ),
    },
    {
      label: texts.total,
      value: <Sensitive>{money(loan.total)}</Sensitive>,
    },
    {
      label: texts.end,
      value: formatDate(loan.end, locale, { month: "short", year: "numeric" }),
      hint: texts.installments.replace(
        "{count}",
        formatNumber(loan.installments, locale),
      ),
    },
  ]

  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-4 sm:grid-cols-4">
      {figures.map(({ label, value, hint }) => (
        <div key={label} className="flex min-w-0 flex-col">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="text-lg font-semibold tabular-nums">{value}</dd>
          {hint && <dd className="text-xs text-muted-foreground/80">{hint}</dd>}
        </div>
      ))}
    </dl>
  )
}
