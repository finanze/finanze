import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { GoalProgress } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { goalAmounts, goalDetails, goalPercent } from "./goalText"

interface GoalSummaryProps {
  progress: GoalProgress
  label: string
  className?: string
  testId?: string
}

export function GoalSummary({
  progress,
  label,
  className,
  testId,
}: GoalSummaryProps) {
  const { t, locale } = useI18n()
  const percent = goalPercent(progress)

  return (
    <div className={cn("space-y-1.5", className)} data-testid={testId}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm font-medium">
          <Sensitive>{goalAmounts(progress, t, locale)}</Sensitive>
        </span>
        {percent && (
          <span
            className={cn(
              "text-xs font-medium tabular-nums",
              progress.reached ? "text-emerald-500" : "text-muted-foreground",
            )}
          >
            <Sensitive>{percent}</Sensitive>
          </span>
        )}
      </div>
      <GoalBar
        progress={progress}
        label={t.goals.progressLabel.replace("{name}", label)}
        className="h-1 rounded-full"
      />
      <p className="text-[11px] leading-snug text-muted-foreground">
        <Sensitive className="text-muted-foreground">
          {goalDetails(progress, t, locale).join(" · ")}
        </Sensitive>
      </p>
    </div>
  )
}
