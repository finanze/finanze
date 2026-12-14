import { Info } from "lucide-react"

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

export function BetaNotice({
  message,
  contentClassName,
  testId = "evolution-timeline-beta",
}: {
  message?: string
  contentClassName?: string
  testId?: string
}) {
  const { t } = useI18n()

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex shrink-0 items-center text-orange-500 transition-colors hover:text-orange-600 dark:text-orange-400 dark:hover:text-orange-300"
          aria-label={t.evolutionChart.beta}
          data-testid={testId}
        >
          <Info className="h-3 w-3" />
        </button>
      </PopoverTrigger>
      <PopoverContent className={cn("w-72", contentClassName)}>
        <div className="flex items-start gap-2">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-orange-500 dark:text-orange-400" />
          <div className="space-y-1">
            <h4 className="text-sm font-medium">{t.evolutionChart.beta}</h4>
            <p className="text-xs text-muted-foreground">
              {message ?? t.evolutionChart.betaNotice}
            </p>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  )
}
