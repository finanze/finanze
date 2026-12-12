import { forwardRef, type ComponentPropsWithoutRef } from "react"
import { Target, Trash2 } from "lucide-react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useAppContext } from "@/context/AppContext"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import { ProductType } from "@/types/position"
import type { GoalProgress } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { GoalPopover } from "./GoalPopover"
import { GoalRing } from "./GoalRing"
import { goalPercent } from "./goalText"
import { useArmedConfirm } from "./useArmedConfirm"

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
  // Small spots name the target only on hover, of the button or of a group/goal around it
  nameOnHover?: boolean
}

interface AssetGoalButtonProps extends GoalButtonProps {
  assetKey: string
  // Off where the heading is the asset itself, such as a metal grouping several positions
  onlyIfSet?: boolean
  // Narrow screens show only the ring
  compact?: boolean
}

function AssetGoalRow({ progress }: { progress: GoalProgress }) {
  const { t } = useI18n()
  const { showToast } = useAppContext()
  const { removeGoal } = useGoals()
  const deletion = useArmedConfirm()
  const { goal } = progress
  // Metals take their name from the current language, not from the one they were saved in
  const metal =
    goal.product_type === ProductType.COMMODITY
      ? (t.enums.commodityType as Record<string, string>)[goal.asset_key ?? ""]
      : undefined
  const name = metal || goal.asset_name || goal.asset_key || ""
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

const GoalButton = forwardRef<
  HTMLButtonElement,
  ComponentPropsWithoutRef<"button"> & {
    progress: GoalProgress | undefined
    active: boolean
    // What the goal is for, read out with the action and the progress
    scope: string
    title: string
    testId: string
    compact?: boolean
    nameOnHover?: boolean
    // Beside a large amount the name centres on the target rather than sharing nearby labels' baseline
    centerName?: boolean
  }
>(
  (
    {
      progress,
      active,
      scope,
      title,
      compact = false,
      nameOnHover = false,
      centerName = false,
      className,
      testId,
      ...props
    },
    ref,
  ) => {
    const { t } = useI18n()
    const { mode } = useDataDisplayMode()
    const percent = progress ? goalPercent(progress) : null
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
          "group/goal relative inline-flex h-8 min-w-8 shrink-0 items-center justify-center gap-1.5 rounded-full text-sm font-medium tabular-nums transition-colors after:absolute after:-inset-1.5 after:content-[''] hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring data-[state=open]:bg-accent",
          value
            ? "border border-border/70 bg-background/60 pl-1.5 pr-2.5 text-foreground"
            : active
              ? "text-foreground"
              : "text-muted-foreground hover:text-foreground",
          !value && "md:px-2.5",
          value &&
            compact &&
            "max-md:border-transparent max-md:bg-transparent max-md:px-0",
          className,
        )}
        title={title}
        aria-label={
          percent && mode !== DataDisplayMode.PRIVATE
            ? `${title}: ${scope}, ${percent}`
            : `${title}: ${scope}`
        }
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
        {!value && (
          // Wide screens name the bare target so it reads as a goal
          <span
            className={cn(
              "hidden",
              centerName && "[text-box:trim-both_cap_alphabetic]",
              nameOnHover
                ? "md:group-hover/goal:inline md:group-focus-visible/goal:inline md:group-data-[state=open]/goal:inline"
                : "md:inline",
            )}
          >
            {active ? t.goals.goals : t.goals.goal}
          </span>
        )}
        {value && (
          // Digits have no descenders, so centre them on their cap height
          <span
            className={cn(
              "[text-box:trim-both_cap_alphabetic]",
              compact && "max-md:hidden",
            )}
          >
            <Sensitive className="text-current">{value}</Sensitive>
          </span>
        )}
      </button>
    )
  },
)
GoalButton.displayName = "GoalButton"

export function AssetGoalButton({
  productType,
  assetKey,
  label,
  className,
  onlyIfSet = true,
  compact = false,
}: AssetGoalButtonProps) {
  const { t } = useI18n()
  const { getProgress } = useGoals()
  const progress = getProgress(productType, assetKey)
  if (onlyIfSet && !progress) return null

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
        scope={label}
        title={progress ? t.goals.goal : t.goals.setGoal}
        compact={compact}
        centerName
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
  nameOnHover = false,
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
        scope={label}
        title={active ? t.goals.goals : t.goals.setGoal}
        nameOnHover={nameOnHover}
        className={cn(filtered && progress && "opacity-70", className)}
        testId="category-goal-button"
      />
    </GoalPopover>
  )
}
