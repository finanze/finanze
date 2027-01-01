import type { ReactNode } from "react"

import { useLoanMoney } from "@/components/calculations/loan/chartParts"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatDate, formatNumber } from "@/lib/formatters"
import type {
  LoanSchedule,
  LoanSimulationRequest,
} from "@/types/loanSimulation"

interface LoanFiguresProps {
  loan: LoanSchedule
  request: LoanSimulationRequest
  currency: string
}

/** What the loan costs when nothing is repaid ahead of time. */
export function LoanFigures({ loan, request, currency }: LoanFiguresProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan.figures
  const { money } = useLoanMoney(currency)

  // how the installment changes, when it is not always the first one
  const changes: string[] = []
  let installment = loan.first_installment
  const firstWithPrincipal = loan.periods?.[request.interest_only_installments]
  if (request.interest_only_installments > 0 && firstWithPrincipal) {
    installment = firstWithPrincipal.interests + firstWithPrincipal.principal
    changes.push(
      texts.since.replace("{amount}", money(installment, 2)).replace(
        "{date}",
        formatDate(firstWithPrincipal.date, locale, {
          month: "short",
          year: "numeric",
        }),
      ),
    )
  }
  if (Math.abs(loan.last_installment - installment) >= 0.01) {
    changes.push(
      texts.atTheEnd.replace("{amount}", money(loan.last_installment, 2)),
    )
  }
  if (request.amortization === "INTEREST_ONLY") {
    changes.push(
      texts.principalAtTheEnd.replace("{amount}", money(request.principal)),
    )
  }

  const figures: { label: string; value: ReactNode; hint?: ReactNode }[] = [
    {
      label: t.banking.installmentByFrequency[request.frequency],
      value: <Sensitive>{money(loan.first_installment, 2)}</Sensitive>,
      hint:
        changes.length > 0 &&
        changes.map(change => (
          <span key={change} className="block">
            <Sensitive className="text-muted-foreground">{change}</Sensitive>
          </span>
        )),
    },
    {
      label: texts.interests,
      value: <Sensitive>{money(loan.interests)}</Sensitive>,
      hint: texts.shareOfLoan.replace(
        "{share}",
        formatNumber(loan.interests / request.principal, locale, {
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
