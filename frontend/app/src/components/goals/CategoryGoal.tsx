import { Target } from "lucide-react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useAppContext } from "@/context/AppContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type { ProductType } from "@/types/position"
import { withBaseValue } from "@/utils/goalProgress"
import { GoalBar } from "./GoalBar"
import { goalPercent } from "./goalText"

interface CategoryGoalProps {
  productType: ProductType
  label: string
  className?: string
}

interface CategoryGoalBarProps extends CategoryGoalProps {
  // Value shown next to the bar, in the default currency, when it differs from the live positions
  displayedValue?: number
}

export function CategoryGoalBar({
  productType,
  label,
  className,
  displayedValue,
}: CategoryGoalBarProps) {
  const { t } = useI18n()
  const { settings, exchangeRates } = useAppContext()
  const { getProgress } = useGoals()
  const progress = getProgress(productType)

  return (
    <GoalBar
      progress={
        progress && displayedValue !== undefined
          ? withBaseValue(
              progress,
              displayedValue,
              settings.general.defaultCurrency,
              exchangeRates,
            )
          : progress
      }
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
      <Target
        className={cn("h-3 w-3", progress.reached && "text-emerald-500")}
      />
      <Sensitive className="text-current">{percent}</Sensitive>
    </span>
  )
}
