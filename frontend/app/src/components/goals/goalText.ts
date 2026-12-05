import type { Translations } from "@/i18n"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { GoalMetric } from "@/types/goal"
import { monthsFromDays, type GoalProgress } from "@/utils/goalProgress"

const DAYS_SHOWN_AS_DAYS = 45

export const goalPercent = (progress: GoalProgress): string | null =>
  progress.ratio === null ? null : `${Math.floor(progress.ratio * 100)}%`

const money = (value: number, locale: string, currency: string) =>
  formatCurrency(value, locale, currency, undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  })

export function goalAmounts(
  progress: GoalProgress,
  t: Translations,
  locale: string,
): string {
  const { goal, current } = progress
  const target = money(goal.target_amount, locale, goal.currency)
  if (current === null) return target
  return t.goals.ofTarget
    .replace("{current}", money(current, locale, goal.currency))
    .replace("{target}", target)
}

export function goalTimeLeft(
  progress: GoalProgress,
  t: Translations,
): string | null {
  const { daysLeft, reached, overdue } = progress
  if (daysLeft === null || reached) return null
  if (overdue) return t.goals.overdue
  if (daysLeft === 0) return t.goals.dueToday
  if (daysLeft === 1) return t.goals.dayLeft
  if (daysLeft < DAYS_SHOWN_AS_DAYS) {
    return t.goals.daysLeft.replace("{count}", String(daysLeft))
  }
  const months = monthsFromDays(daysLeft)
  return months === 1
    ? t.goals.monthLeft
    : t.goals.monthsLeft.replace("{count}", String(months))
}

export function goalDetails(
  progress: GoalProgress,
  t: Translations,
  locale: string,
): string[] {
  const { goal, remaining, reached, monthlyNeeded } = progress
  if (progress.current === null) return [t.goals.unknownProgress]

  const details: string[] = []
  if (reached) {
    details.push(t.goals.reached)
  } else if (remaining !== null) {
    details.push(
      t.goals.remaining.replace(
        "{amount}",
        money(remaining, locale, goal.currency),
      ),
    )
  }
  const timeLeft = goalTimeLeft(progress, t)
  if (timeLeft) details.push(timeLeft)
  if (monthlyNeeded !== null) {
    details.push(
      t.goals.perMonth.replace(
        "{amount}",
        money(monthlyNeeded, locale, goal.currency),
      ),
    )
  }
  if (goal.metric === GoalMetric.CONTRIBUTED && goal.start_date) {
    details.push(
      `${t.goals.metric.CONTRIBUTED} ${t.goals.since.replace(
        "{date}",
        formatDate(goal.start_date, locale),
      )}`,
    )
  }
  return details
}
