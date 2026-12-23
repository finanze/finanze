import type { ReactNode } from "react"

import { useI18n } from "@/i18n"

interface DiscardedSuggestionsProps {
  id: string
  label: string
  items: { key: string; text: ReactNode; onRestore: () => void }[]
  disabled: boolean
}

/** What was said not to concern a holding, folded, to take it back. */
export function DiscardedSuggestions({
  id,
  label,
  items,
  disabled,
}: DiscardedSuggestionsProps) {
  const { t } = useI18n()
  if (items.length === 0) return null

  return (
    <details data-testid={`${id}-discarded`}>
      <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
        {label}
      </summary>
      <ul className="mt-1 space-y-1">
        {items.map(({ key, text, onRestore }) => (
          <li
            key={key}
            className="flex items-center justify-between gap-3 text-xs text-muted-foreground"
          >
            <span>{text}</span>
            <button
              type="button"
              className="font-medium text-primary hover:underline"
              onClick={onRestore}
              disabled={disabled}
              data-testid={`${id}-${key}-restore`}
            >
              {t.management.manualPositions.holdings.dividends.restore}
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}
