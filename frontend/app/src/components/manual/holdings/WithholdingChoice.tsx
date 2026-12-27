import { useI18n } from "@/i18n"
import { BADGE_BUTTON_CLASS } from "@/components/ui/badgeButton"
import { useCountryName } from "@/hooks/useCountryName"
import { cn } from "@/lib/utils"
import type { WithholdingEstimate } from "@/types/position"
import { formatRate } from "./dividendDrafts"

interface WithholdingChoiceProps {
  id: string
  entityName: string
  ways: WithholdingEstimate[]
  way: number | undefined
  disabled: boolean
  onChange: (way: number) => void
}

/** Asks in which of the ways an entity may withhold it does. */
export function WithholdingChoice({
  id,
  entityName,
  ways,
  way,
  disabled,
  onChange,
}: WithholdingChoiceProps) {
  const { t, locale } = useI18n()
  const countryName = useCountryName()
  const copy = t.management.manualPositions.holdings.dividends
  const question = copy.whichWithholding.replace("{entity}", entityName)
  const countries = new Intl.ListFormat(locale, { type: "conjunction" })

  return (
    <div
      role="group"
      aria-label={question}
      className="space-y-2"
      data-testid={id}
    >
      <p className="text-sm">{question}</p>
      <div className="flex flex-wrap gap-2">
        {ways.map(({ rate, origin, residence }, index) => (
          <button
            key={index}
            type="button"
            className={cn(
              BADGE_BUTTON_CLASS,
              "h-auto min-h-8 py-1 text-left",
              way === index && "border-primary bg-primary/10",
            )}
            aria-pressed={way === index}
            onClick={() => onChange(index)}
            disabled={disabled}
            data-testid={`${id}-${index}`}
          >
            {formatRate(rate, locale)}
            {" · "}
            {countries.format(
              [origin, residence]
                .filter(tax => tax && tax.rate > 0)
                .map(tax => countryName(tax!.country)),
            ) || copy.withholdingNone}
          </button>
        ))}
      </div>
    </div>
  )
}
