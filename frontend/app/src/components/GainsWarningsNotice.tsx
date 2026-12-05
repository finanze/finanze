import { TriangleAlert } from "lucide-react"

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { GainsWarning } from "@/types/gainsTimeline"

export function GainsWarningsNotice({
  warnings,
  className,
  contentClassName,
}: {
  warnings: GainsWarning[]
  className?: string
  contentClassName?: string
}) {
  const { t } = useI18n()
  const messages: Partial<Record<GainsWarning, string>> =
    t.evolutionChart.warnings
  const known = warnings.filter(warning => messages[warning])

  if (known.length === 0) return null

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn(
            "inline-flex shrink-0 items-center text-muted-foreground transition-colors hover:text-foreground",
            className,
          )}
          aria-label={t.evolutionChart.warningsTitle}
          data-testid="evolution-timeline-warnings"
        >
          <TriangleAlert className="h-3 w-3" />
        </button>
      </PopoverTrigger>
      <PopoverContent className={cn("w-80", contentClassName)}>
        <div className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
          <div className="space-y-1">
            <h4 className="text-sm font-medium">
              {t.evolutionChart.warningsTitle}
            </h4>
            <ul className="space-y-1.5 text-xs text-muted-foreground">
              {known.map(warning => (
                <li key={warning} data-testid={`evolution-warning-${warning}`}>
                  {messages[warning]}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  )
}
