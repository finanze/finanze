import { useState } from "react"

import { useI18n } from "@/i18n"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { cn } from "@/lib/utils"
import { formatGroupedNumber } from "@/lib/formatters"
import { isRate } from "./dividendDrafts"

interface DividendRateProps {
  id: string
  // what it is withheld from
  name: string
  rate: number | null
  // the one that applies to all, to tell the ones that differ
  generalRate: number | null
  disabled: boolean
  // undefined to go back to the general one
  onChange: (rate: number | undefined) => void
}

/** The percentage withheld, as a small text that turns into its field. */
export function DividendRate({
  id,
  name,
  rate,
  generalRate,
  disabled,
  onChange,
}: DividendRateProps) {
  const { t, locale } = useI18n()
  const [editing, setEditing] = useState(false)
  const text = formatGroupedNumber((rate ?? 0) / 100, locale, {
    style: "percent",
    maximumFractionDigits: 3,
  })
  const label =
    t.management.manualPositions.holdings.dividends.changeWithholding.replace(
      "{name}",
      name,
    )

  if (editing) {
    return (
      <span className="relative z-10 inline-block w-[4.5rem] align-middle">
        <DecimalInput
          autoFocus
          id={id}
          data-testid={id}
          className={cn(
            "h-7 pl-1.5 pr-7 text-right text-xs",
            !isRate(rate) && "border-red-600 dark:border-red-400",
          )}
          value={rate}
          suffix="%"
          aria-label={label}
          aria-invalid={!isRate(rate)}
          disabled={disabled}
          onValueChange={value => onChange(value ?? undefined)}
          onFocus={event => event.target.select()}
          onBlur={() => setEditing(false)}
          onKeyDown={event => {
            if (event.key === "Enter") event.currentTarget.blur()
          }}
        />
      </span>
    )
  }

  return (
    <button
      type="button"
      className={cn(
        "relative z-10 rounded-sm text-xs tabular-nums underline decoration-dotted underline-offset-2 after:absolute after:-inset-2 after:content-[''] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        isRate(rate)
          ? (rate ?? 0) === (generalRate ?? 0)
            ? "text-muted-foreground"
            : "font-medium text-foreground"
          : "text-red-600 dark:text-red-400",
      )}
      onClick={() => setEditing(true)}
      disabled={disabled}
      aria-label={`${text}. ${label}`}
      data-testid={id}
    >
      {text}
    </button>
  )
}
