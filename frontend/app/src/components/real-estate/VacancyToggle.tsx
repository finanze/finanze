import { useId } from "react"

import { Sensitive } from "@/components/ui/Sensitive"
import { Switch } from "@/components/ui/Switch"
import { useCountVacancy } from "@/hooks/useCountVacancy"
import { useI18n } from "@/i18n"
import { formatCurrency, formatPercentTick } from "@/lib/formatters"
import { cn } from "@/lib/utils"

interface VacancyToggleProps {
  rate?: number | null
  /** What the vacancy takes away, so the effect is clear before counting it. */
  loss?: { amount: number; currency: string }
  className?: string
}

/** Counts or leaves out the vacancy in every rental figure of the app. */
export function VacancyToggle({ rate, loss, className }: VacancyToggleProps) {
  const { t, locale } = useI18n()
  const [countVacancy, setCountVacancy] = useCountVacancy()
  const id = useId()

  return (
    <label
      htmlFor={id}
      className={cn(
        "flex cursor-pointer items-center gap-2 text-xs text-muted-foreground",
        className,
      )}
    >
      <Switch
        id={id}
        size="sm"
        checked={countVacancy}
        onCheckedChange={setCountVacancy}
      />
      <span>
        {rate == null
          ? t.realEstate.rent.countVacancy
          : t.realEstate.rent.vacancyShort.replace(
              "{rate}",
              formatPercentTick(rate, locale),
            )}
      </span>
      {loss && (
        <span
          className={cn(
            "ml-auto transition-opacity",
            countVacancy
              ? "font-medium text-red-600 dark:text-red-400"
              : "opacity-60",
          )}
        >
          <Sensitive>
            {formatCurrency(-loss.amount, locale, loss.currency)}
          </Sensitive>
        </span>
      )}
    </label>
  )
}
