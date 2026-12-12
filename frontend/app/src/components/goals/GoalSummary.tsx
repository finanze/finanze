import { Fragment } from "react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { GoalProgress } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { goalAmounts, goalDetails, goalPercent } from "./goalText"

interface GoalSummaryProps {
  progress: GoalProgress
  label: string
  title?: string
  className?: string
  testId?: string
}

export function GoalSummary({
  progress,
  label,
  title,
  className,
  testId,
}: GoalSummaryProps) {
  const { t, locale } = useI18n()
  const percent = goalPercent(progress)
  const details = goalDetails(progress, t, locale)

  return (
    <div className={cn("space-y-1.5", className)} data-testid={testId}>
      {title && (
        <p className="text-xs font-medium text-muted-foreground">{title}</p>
      )}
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
            <Sensitive className="text-current">{percent}</Sensitive>
          </span>
        )}
      </div>
      <GoalBar
        progress={progress}
        label={t.goals.progressLabel.replace("{name}", label)}
        className="h-1 rounded-full"
      />
      <p className="text-[11px] leading-snug text-muted-foreground">
        {details.map((detail, index) => (
          <Fragment key={index}>
            {index > 0 && " "}
            <span className="whitespace-nowrap">
              {detail.sensitive ? (
                <Sensitive className="text-muted-foreground">
                  {detail.text}
                </Sensitive>
              ) : (
                detail.text
              )}
              {index < details.length - 1 && " ·"}
            </span>
          </Fragment>
        ))}
      </p>
    </div>
  )
}
