import { forwardRef } from "react"
import { Target, Trash2 } from "lucide-react"

import { Button, type ButtonProps } from "@/components/ui/Button"
import { Sensitive } from "@/components/ui/Sensitive"
import { useAppContext } from "@/context/AppContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { ProductType } from "@/types/position"
import type { GoalProgress } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { GoalPopover } from "./GoalPopover"
import { goalPercent } from "./goalText"

interface GoalButtonProps {
  productType: ProductType
  label: string
  className?: string
}

interface AssetGoalButtonProps extends GoalButtonProps {
  assetKey: string
}

function AssetGoalRow({ progress }: { progress: GoalProgress }) {
  const { t } = useI18n()
  const { showToast } = useAppContext()
  const { removeGoal } = useGoals()
  const { goal } = progress
  const name = goal.asset_name || goal.asset_key || ""
  const percent = goalPercent(progress)

  const handleDelete = async () => {
    try {
      await removeGoal(goal.id)
    } catch {
      showToast(t.goals.errors.delete, "error")
    }
  }

  return (
    <li className="group flex items-center gap-2" data-testid="goal-asset-row">
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-baseline justify-between gap-2 text-xs">
          <span className="truncate">{name}</span>
          <span className="shrink-0 tabular-nums text-muted-foreground">
            {progress.held
              ? percent && <Sensitive>{percent}</Sensitive>
              : t.goals.notHeld}
          </span>
        </div>
        {progress.held && (
          <GoalBar
            progress={progress}
            label={t.goals.progressLabel.replace("{name}", name)}
            className="rounded-full"
          />
        )}
      </div>
      <button
        type="button"
        onClick={handleDelete}
        title={t.common.delete}
        aria-label={`${t.common.delete}: ${name}`}
        className="shrink-0 rounded p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-red-500"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </li>
  )
}

const GoalButton = forwardRef<
  HTMLButtonElement,
  ButtonProps & {
    progress: GoalProgress | undefined
    active: boolean
    testId: string
  }
>(({ progress, active, className, testId, ...props }, ref) => {
  const { t } = useI18n()
  const percent = progress ? goalPercent(progress) : null

  return (
    <Button
      ref={ref}
      type="button"
      variant="ghost"
      size="sm"
      className={cn(
        "h-8 min-w-8 gap-1 px-2 text-xs tabular-nums",
        active ? "text-foreground" : "text-muted-foreground",
        className,
      )}
      title={active ? t.goals.goals : t.goals.setGoal}
      aria-label={active ? t.goals.goals : t.goals.setGoal}
      data-testid={testId}
      data-active={active}
      data-no-expand
      {...props}
    >
      <Target
        size={16}
        className={cn("shrink-0", progress?.reached && "text-emerald-500")}
      />
      {percent && <Sensitive>{percent}</Sensitive>}
    </Button>
  )
})
GoalButton.displayName = "GoalButton"

export function AssetGoalButton({
  productType,
  assetKey,
  label,
  className,
}: AssetGoalButtonProps) {
  const { getProgress } = useGoals()
  const progress = getProgress(productType, assetKey)

  return (
    <GoalPopover
      productType={productType}
      assetKey={assetKey}
      assetName={label}
      label={label}
    >
      <GoalButton
        progress={progress}
        active={Boolean(progress)}
        className={className}
        testId="asset-goal-button"
      />
    </GoalPopover>
  )
}

export function CategoryGoalButton({
  productType,
  label,
  className,
}: GoalButtonProps) {
  const { t } = useI18n()
  const { getProgress, getAssetProgress } = useGoals()
  const progress = getProgress(productType)
  const assetGoals = getAssetProgress(productType)

  return (
    <GoalPopover
      productType={productType}
      label={label}
      footer={
        assetGoals.length > 0 && (
          <div className="mt-3 space-y-2 border-t border-border/50 pt-3">
            <p className="text-[11px] font-medium text-muted-foreground">
              {t.goals.assetGoals}
            </p>
            <ul className="space-y-2">
              {assetGoals.map(progress => (
                <AssetGoalRow key={progress.goal.id} progress={progress} />
              ))}
            </ul>
          </div>
        )
      }
    >
      <GoalButton
        progress={progress}
        active={Boolean(progress) || assetGoals.length > 0}
        className={className}
        testId="category-goal-button"
      />
    </GoalPopover>
  )
}
