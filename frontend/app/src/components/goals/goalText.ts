import type { Translations } from "@/i18n"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { GoalMetric } from "@/types/goal"
import {
  monthsFromDays,
  parseDay,
  percentFromRatio,
  type GoalProgress,
} from "@/utils/goalProgress"

// From here on the months round to two or more
const DAYS_SHOWN_AS_MONTHS = 46
const MAX_SHOWN_PERCENT = 9999

export function goalPercent(progress: GoalProgress): string | null {
  if (progress.ratio === null) return null
  const percent = percentFromRatio(progress.ratio)
  return percent > MAX_SHOWN_PERCENT ? `>${MAX_SHOWN_PERCENT}%` : `${percent}%`
}

export const goalMoney = (value: number, locale: string, currency: string) =>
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
  const target = goalMoney(goal.target_amount, locale, goal.currency)
  if (current === null) return target
  return t.goals.ofTarget
    .replace("{current}", goalMoney(current, locale, goal.currency))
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
  if (daysLeft < DAYS_SHOWN_AS_MONTHS) {
    return t.goals.daysLeft.replace("{count}", String(daysLeft))
  }
  return t.goals.monthsLeft.replace("{count}", String(monthsFromDays(daysLeft)))
}

export interface GoalDetail {
  text: string
  // Amounts are masked in private mode; dates and time left stay readable
  sensitive: boolean
}

export function goalDetails(
  progress: GoalProgress,
  t: Translations,
  locale: string,
): GoalDetail[] {
  const { goal, remaining, reached, monthlyNeeded } = progress
  if (progress.current === null) {
    return [{ text: t.goals.unknownProgress, sensitive: false }]
  }

  const details: GoalDetail[] = []
  if (reached) {
    details.push({ text: t.goals.reached, sensitive: false })
  } else if (remaining !== null) {
    details.push({
      text: t.goals.remaining.replace(
        "{amount}",
        goalMoney(remaining, locale, goal.currency),
      ),
      sensitive: true,
    })
  }
  const timeLeft = goalTimeLeft(progress, t)
  if (timeLeft) details.push({ text: timeLeft, sensitive: false })
  if (monthlyNeeded !== null) {
    details.push({
      text: t.goals.perMonth.replace(
        "{amount}",
        goalMoney(monthlyNeeded, locale, goal.currency),
      ),
      sensitive: true,
    })
  }
  if (goal.metric === GoalMetric.CONTRIBUTED && goal.start_date) {
    details.push({
      text: `${t.goals.metric.CONTRIBUTED} ${t.goals.since.replace(
        "{date}",
        formatDate(parseDay(goal.start_date), locale),
      )}`,
      sensitive: false,
    })
  }
  return details
}
