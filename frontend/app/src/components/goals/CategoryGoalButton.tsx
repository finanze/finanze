import { forwardRef, type ComponentPropsWithoutRef } from "react"
import { Target, Trash2 } from "lucide-react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useAppContext } from "@/context/AppContext"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import type { ProductType } from "@/types/position"
import type { GoalProgress } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { GoalPopover } from "./GoalPopover"
import { goalPercent } from "./goalText"
import { useArmedConfirm } from "./useArmedConfirm"

const RING_RADIUS = 7
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS

interface GoalButtonProps {
  productType: ProductType
  label: string
  className?: string
}

interface CategoryGoalButtonProps extends GoalButtonProps {
  // The page shows a filtered subset while the goal always tracks the whole category
  filtered?: boolean
  // Renders nothing until the category has a goal
  onlyIfSet?: boolean
}

interface AssetGoalButtonProps extends GoalButtonProps {
  assetKey: string
}

function AssetGoalRow({ progress }: { progress: GoalProgress }) {
  const { t } = useI18n()
  const { showToast } = useAppContext()
  const { removeGoal } = useGoals()
  const deletion = useArmedConfirm()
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
    <li className="flex items-center gap-1" data-testid="goal-asset-row">
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-baseline justify-between gap-2 text-xs">
          <span className="truncate">{name}</span>
          <span className="shrink-0 tabular-nums text-muted-foreground">
            {progress.held
              ? percent && (
                  <Sensitive className="text-current">{percent}</Sensitive>
                )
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
        onClick={() => deletion.confirm(handleDelete)}
        title={t.common.delete}
        aria-label={
          deletion.armed
            ? `${t.goals.confirmDelete} ${name}`
            : `${t.common.delete}: ${name}`
        }
        data-armed={deletion.armed}
        className={cn(
          "flex h-9 min-w-9 shrink-0 items-center justify-center rounded-md px-2 text-muted-foreground transition-colors hover:bg-accent hover:text-red-500",
          deletion.armed &&
            "bg-red-500/10 text-[11px] font-medium text-red-500 hover:bg-red-500/15",
        )}
      >
        {deletion.armed ? (
          t.goals.confirmDelete
        ) : (
          <Trash2 className="h-3.5 w-3.5" />
        )}
      </button>
    </li>
  )
}

function GoalRing({ ratio, reached }: { ratio: number; reached: boolean }) {
  const filled = Math.min(Math.max(ratio, 0), 1)
  const offset = RING_CIRCUMFERENCE * (1 - filled)

  return (
    <svg
      viewBox="0 0 18 18"
      className="h-[18px] w-[18px] shrink-0 -rotate-90"
      aria-hidden
      data-testid="goal-ring"
    >
      <circle
        cx="9"
        cy="9"
        r={RING_RADIUS}
        fill="none"
        strokeWidth="2.5"
        className="stroke-muted-foreground/20"
      />
      {filled > 0 && (
        <circle
          cx="9"
          cy="9"
          r={RING_RADIUS}
          fill="none"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray={RING_CIRCUMFERENCE}
          strokeDashoffset={offset}
          className={cn(
            "transition-[stroke-dashoffset] duration-500 motion-reduce:transition-none",
            reached ? "stroke-emerald-500" : "stroke-foreground/75",
          )}
        />
      )}
    </svg>
  )
}

const GoalButton = forwardRef<
  HTMLButtonElement,
  ComponentPropsWithoutRef<"button"> & {
    progress: GoalProgress | undefined
    active: boolean
    testId: string
  }
>(({ progress, active, className, testId, ...props }, ref) => {
  const { t } = useI18n()
  const { mode } = useDataDisplayMode()
  const percent = progress ? goalPercent(progress) : null
  const label = active ? t.goals.goals : t.goals.setGoal
  // A goal whose progress can't be computed still reads as set
  const value = percent ?? (progress ? "–" : null)
  const ring =
    progress?.ratio != null && mode !== DataDisplayMode.PRIVATE ? (
      <GoalRing ratio={progress.ratio} reached={progress.reached} />
    ) : null

  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        "relative inline-flex h-8 min-w-8 shrink-0 items-center justify-center gap-1.5 rounded-full text-sm font-medium tabular-nums transition-colors after:absolute after:-inset-1.5 after:content-[''] hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring data-[state=open]:bg-accent",
        value
          ? "border border-border/70 bg-background/60 pl-1.5 pr-2.5 text-foreground"
          : active
            ? "text-foreground"
            : "text-muted-foreground hover:text-foreground",
        className,
      )}
      title={label}
      aria-label={label}
      data-testid={testId}
      data-active={active}
      data-no-expand
      {...props}
    >
      {ring ?? (
        <Target
          className={cn(
            "h-4 w-4 shrink-0",
            progress?.reached && "text-emerald-500",
          )}
        />
      )}
      {value && <Sensitive className="text-current">{value}</Sensitive>}
    </button>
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
  // New asset goals start from the asset itself; the heading only reflects existing ones
  if (!progress) return null

  return (
    <GoalPopover
      productType={productType}
      assetKey={assetKey}
      assetName={label}
      label={label}
    >
      <GoalButton
        progress={progress}
        active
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
  filtered = false,
  onlyIfSet = false,
}: CategoryGoalButtonProps) {
  const { t } = useI18n()
  const { getProgress, getAssetProgress } = useGoals()
  const progress = getProgress(productType)
  const assetGoals = getAssetProgress(productType)
  const active = Boolean(progress) || assetGoals.length > 0
  if (onlyIfSet && !active) return null

  return (
    <GoalPopover
      productType={productType}
      label={label}
      align="end"
      note={filtered && progress ? t.goals.filtersIgnored : undefined}
      footer={
        assetGoals.length > 0 && (
          <div className="mt-3 space-y-1 border-t border-border/50 pt-3">
            <p className="text-[11px] font-medium text-muted-foreground">
              {t.goals.assetGoals}
            </p>
            <ul className="space-y-1">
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
        active={active}
        className={cn(filtered && progress && "opacity-70", className)}
        testId="category-goal-button"
      />
    </GoalPopover>
  )
}
