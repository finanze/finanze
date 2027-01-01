import { useState } from "react"
import { ChevronDown } from "lucide-react"

import { QUIET_BUTTON } from "@/components/calculations/rental/LoanFields"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { OwnLoan } from "@/utils/loanCalculation"

interface LoanPickerProps {
  loans: OwnLoan[]
  onPick: (loan: OwnLoan) => void
}

export function LoanPicker({ loans, onPick }: LoanPickerProps) {
  const { t, locale } = useI18n()
  const [isOpen, setIsOpen] = useState(false)

  return (
    <Popover open={isOpen} onOpenChange={setIsOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn("inline-flex items-center gap-1 text-xs", QUIET_BUTTON)}
        >
          {t.calculations.loan.load}
          <ChevronDown className="h-3.5 w-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-72 overflow-auto p-1">
        {loans.map(own => (
          <button
            key={own.loan.id}
            type="button"
            onClick={() => {
              setIsOpen(false)
              onPick(own)
            }}
            className="block w-full rounded px-3 py-2 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
          >
            <span className="block truncate">
              {own.loan.name || t.loanTypes[own.loan.type]}
            </span>
            <span className="block truncate text-xs text-muted-foreground">
              {own.entityName}
              {" · "}
              <Sensitive className="text-muted-foreground">
                {formatCurrency(
                  own.loan.principal_outstanding,
                  locale,
                  own.loan.currency,
                )}
              </Sensitive>
            </span>
          </button>
        ))}
      </PopoverContent>
    </Popover>
  )
}
