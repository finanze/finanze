import { Target } from "lucide-react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import type { ProductType } from "@/types/position"
import { GoalBar } from "./GoalBar"
import { GoalRing } from "./GoalRing"
import { goalPercent } from "./goalText"

interface CategoryGoalProps {
  productType: ProductType
  label: string
  className?: string
}

export function CategoryGoalBar({
  productType,
  label,
  className,
}: CategoryGoalProps) {
  const { t } = useI18n()
  const { getProgress } = useGoals()

  return (
    <GoalBar
      progress={getProgress(productType)}
      label={t.goals.progressLabel.replace("{name}", label)}
      className={cn("absolute inset-x-0 bottom-0", className)}
      trackClassName="bg-transparent"
      testId="category-goal-bar"
    />
  )
}

export function CategoryGoalPercent({
  productType,
  label,
  className,
}: CategoryGoalProps) {
  const { t } = useI18n()
  const { mode } = useDataDisplayMode()
  const { getProgress } = useGoals()
  const progress = getProgress(productType)
  const percent = progress ? goalPercent(progress) : null
  if (!progress || !percent) return null

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-[11px] font-medium tabular-nums",
        className,
      )}
      title={t.goals.progressLabel.replace("{name}", label)}
      data-testid="category-goal-percent"
    >
      {progress.ratio !== null && mode !== DataDisplayMode.PRIVATE ? (
        <GoalRing
          ratio={progress.ratio}
          reached={progress.reached}
          className="h-3.5 w-3.5"
        />
      ) : (
        <Target
          className={cn("h-3 w-3", progress.reached && "text-emerald-500")}
        />
      )}
      <Sensitive className="text-current">{percent}</Sensitive>
    </span>
  )
}
