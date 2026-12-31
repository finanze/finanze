import { useId, type ReactNode } from "react"

import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { useI18n } from "@/i18n"
import { formatNumber } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { FieldRange } from "@/utils/rentalScenario"

interface NumberFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  /** Shown after the number: percent, years or the currency. */
  suffix: string
  /** Button in the place of the suffix. */
  action?: ReactNode
  hint?: string
  placeholder?: string
  range?: FieldRange
  isInvalid?: boolean
  className?: string
}

export function NumberField({
  label,
  value,
  onChange,
  suffix,
  action,
  hint,
  placeholder = "0",
  range,
  isInvalid = false,
  className,
}: NumberFieldProps) {
  const { t, locale } = useI18n()
  const id = useId()
  const note =
    isInvalid && range
      ? t.calculations.rental.range
          .replace("{min}", formatNumber(range.min, locale))
          .replace("{max}", formatNumber(range.max, locale))
      : hint

  return (
    <div className={cn("min-w-0 space-y-1.5", className)}>
      <Label htmlFor={id} className="block truncate text-xs font-normal">
        {label}
      </Label>
      <div className="relative">
        <DecimalInput
          id={id}
          value={value}
          onStringChange={onChange}
          placeholder={placeholder}
          allowNegative={(range?.min ?? 0) < 0}
          suffix={action ? undefined : suffix}
          aria-invalid={isInvalid}
          aria-describedby={note ? `${id}-note` : undefined}
          className={cn(
            suffix.length > 1 && "pr-14",
            action && (suffix.length > 3 ? "pr-20" : "pr-12"),
            isInvalid && "border-red-500 focus-visible:ring-red-500",
          )}
        />
        {action}
      </div>
      {note && (
        <p
          id={`${id}-note`}
          className={cn(
            "text-xs",
            isInvalid ? "text-red-500" : "text-muted-foreground",
          )}
        >
          {note}
        </p>
      )}
    </div>
  )
}
