import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import { percentFromRatio, type GoalProgress } from "@/utils/goalProgress"

interface GoalBarProps {
  progress: GoalProgress | undefined
  label: string
  className?: string
  trackClassName?: string
  testId?: string
}

export function GoalBar(props: GoalBarProps) {
  if (!props.progress || props.progress.ratio === null) return null
  return <VisibleGoalBar {...props} ratio={props.progress.ratio} />
}

function VisibleGoalBar({
  progress,
  ratio,
  label,
  className,
  trackClassName,
  testId,
}: GoalBarProps & { ratio: number }) {
  const { mode } = useDataDisplayMode()
  if (mode === DataDisplayMode.PRIVATE) return null
  const percent = Math.min(percentFromRatio(ratio), 100)

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      data-testid={testId}
      className={cn(
        "h-0.5 overflow-hidden bg-muted",
        trackClassName,
        className,
      )}
    >
      <div
        className={cn(
          "h-full rounded-r-full transition-[width] duration-500 motion-reduce:transition-none",
          progress?.reached ? "bg-emerald-500" : "bg-foreground/60",
        )}
        style={{ width: `${percent}%` }}
      />
    </div>
  )
}
