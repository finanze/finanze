import { Target } from "lucide-react"

import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { ProductType } from "@/types/position"
import { GoalBar } from "./GoalBar"
import { GoalPopover } from "./GoalPopover"
import { GoalSummary } from "./GoalSummary"

interface AssetGoalProps {
  productType: ProductType
  assetKey: string
  assetName: string
  className?: string
}

export function AssetGoalBar({
  productType,
  assetKey,
  assetName,
  className,
}: AssetGoalProps) {
  const { t } = useI18n()
  const { getProgress } = useGoals()
  if (!assetKey.trim()) return null

  return (
    <GoalBar
      progress={getProgress(productType, assetKey)}
      label={t.goals.progressLabel.replace("{name}", assetName)}
      className={cn("absolute inset-x-0 bottom-0", className)}
      trackClassName="bg-transparent"
      testId="asset-goal-bar"
    />
  )
}

export function AssetGoalSummary({
  productType,
  assetKey,
  assetName,
  title,
  className,
}: AssetGoalProps & { title?: string }) {
  const { getProgress } = useGoals()
  const progress = assetKey.trim()
    ? getProgress(productType, assetKey)
    : undefined
  if (!progress) return null

  return (
    <GoalSummary
      progress={progress}
      label={assetName}
      title={title}
      className={className}
      testId="asset-goal-summary"
    />
  )
}

export function AssetGoalLink({
  productType,
  assetKey,
  assetName,
  className,
}: AssetGoalProps) {
  const { t } = useI18n()
  const { getProgress } = useGoals()
  if (!assetKey.trim()) return null
  const hasGoal = Boolean(getProgress(productType, assetKey))

  return (
    <GoalPopover
      productType={productType}
      assetKey={assetKey}
      assetName={assetName}
      label={assetName}
    >
      <button
        type="button"
        data-no-expand
        data-testid="asset-goal-link"
        className={cn(
          "inline-flex items-center gap-1.5 text-sm text-primary hover:underline transition-colors",
          className,
        )}
      >
        <Target className="h-3.5 w-3.5" />
        {hasGoal ? t.goals.editGoal : t.goals.setGoal}
      </button>
    </GoalPopover>
  )
}
