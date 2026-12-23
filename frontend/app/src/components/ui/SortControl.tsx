import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  type LucideIcon,
} from "lucide-react"

import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

interface SortControlProps<Field extends string> {
  // with an icon, the label only names it
  options: readonly { value: Field; label: string; icon?: LucideIcon }[]
  value: Field
  onChange: (value: Field) => void
  order: "asc" | "desc"
  onOrderChange: (order: "asc" | "desc") => void
}

/** What a list is sorted by, after the button that turns its order around. */
export function SortControl<Field extends string>({
  options,
  value,
  onChange,
  order,
  onOrderChange,
}: SortControlProps<Field>) {
  const { t } = useI18n()
  const ascending = order === "asc"
  const turnAround = ascending ? t.banking.descending : t.banking.ascending
  const Icon = ascending ? ArrowUpNarrowWide : ArrowDownWideNarrow

  return (
    <div className="flex items-center gap-1.5 sm:gap-2">
      <button
        type="button"
        onClick={() => onOrderChange(ascending ? "desc" : "asc")}
        className="-ml-1 rounded-md px-1 py-2 text-muted-foreground transition-all hover:bg-muted hover:text-foreground sm:-ml-1.5 sm:p-1.5"
        aria-label={turnAround}
        data-haptic="selection"
        title={turnAround}
        data-testid="sort-order"
      >
        <Icon size={16} />
      </button>
      <div className="flex items-center rounded-lg bg-muted p-1">
        {options.map(({ value: field, label, icon: FieldIcon }) => (
          <button
            key={field}
            type="button"
            onClick={() => onChange(field)}
            aria-label={FieldIcon && label}
            title={FieldIcon && label}
            aria-pressed={value === field}
            className={cn(
              "rounded-md px-2 py-1 text-xs font-medium transition-all sm:px-3 sm:py-1.5 sm:text-sm",
              value === field
                ? "bg-background text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {FieldIcon ? <FieldIcon size={16} /> : label}
          </button>
        ))}
      </div>
    </div>
  )
}
