import { useState } from "react"

import { useI18n } from "@/i18n"
import { DecimalInput } from "@/components/ui/DecimalInput"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { cn } from "@/lib/utils"
import { formatRate, isRate, type Withholding } from "./dividendDrafts"
import { WithholdingDetails } from "./WithholdingDetails"

interface DividendRateProps {
  id: string
  // what it is withheld from
  name: string
  entityName: string
  // null when it is not the same for all it stands for
  withholding: Withholding | null
  // said for this one alone
  isOwn: boolean
  amount?: number | null
  currency: string
  disabled: boolean
  // undefined to go back to the general one
  onChange: (rate: number | undefined) => void
}

/** The percentage withheld, as a small text that turns into its field. An
 * estimated one tells first where it comes from. */
export function DividendRate({
  id,
  name,
  entityName,
  withholding,
  isOwn,
  amount,
  currency,
  disabled,
  onChange,
}: DividendRateProps) {
  const { t, locale } = useI18n()
  const [editing, setEditing] = useState(false)
  const [explaining, setExplaining] = useState(false)
  const copy = t.management.manualPositions.holdings.dividends
  const rate = withholding?.rate ?? null
  const estimate = withholding?.estimate
  const change = copy.changeWithholding.replace("{name}", name)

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
          aria-label={change}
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

  const text = !withholding
    ? copy.withholdingVaries
    : rate == null
      ? copy.withholdingUnknown
      : estimate
        ? copy.withholdingEstimated.replace("{rate}", formatRate(rate, locale))
        : formatRate(rate, locale)
  const button = (
    <button
      type="button"
      className={cn(
        "relative z-10 rounded-sm text-xs tabular-nums underline decoration-dotted underline-offset-2 after:absolute after:-inset-2 after:content-[''] hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        isRate(rate)
          ? isOwn
            ? "font-medium text-foreground"
            : "text-muted-foreground"
          : "text-red-600 dark:text-red-400",
      )}
      onClick={estimate ? undefined : () => setEditing(true)}
      disabled={disabled}
      aria-label={`${text} · ${
        estimate ? copy.explainWithholding.replace("{name}", name) : change
      }`}
      data-testid={id}
    >
      {text}
    </button>
  )
  if (!estimate) return button

  return (
    <Popover open={explaining} onOpenChange={setExplaining}>
      <PopoverTrigger asChild>{button}</PopoverTrigger>
      <PopoverContent
        align="end"
        collisionPadding={16}
        aria-label={copy.estimatedWithholding}
        data-testid={`${id}-details`}
      >
        <WithholdingDetails
          id={`${id}-details`}
          estimate={estimate}
          entityName={entityName}
          amount={amount}
          currency={currency}
          onChange={() => {
            setExplaining(false)
            setEditing(true)
          }}
        />
      </PopoverContent>
    </Popover>
  )
}
