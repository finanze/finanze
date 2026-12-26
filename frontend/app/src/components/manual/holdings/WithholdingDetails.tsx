import { useI18n } from "@/i18n"
import { Sensitive } from "@/components/ui/Sensitive"
import { useCountryName } from "@/hooks/useCountryName"
import { formatCurrency, formatDate } from "@/lib/formatters"
import type { WithholdingEstimate } from "@/types/position"
import { formatRate, withheldTaxes } from "./dividendDrafts"

interface WithholdingDetailsProps {
  id: string
  estimate: WithholdingEstimate
  entityName: string
  // of the dividend, when it is told for just one
  amount?: number | null
  currency: string
  onChange: () => void
}

/** What each country withholds in an estimate, and how it is known. */
export function WithholdingDetails({
  id,
  estimate,
  entityName,
  amount,
  currency,
  onChange,
}: WithholdingDetailsProps) {
  const { t, locale } = useI18n()
  const countryName = useCountryName()
  const copy = t.management.manualPositions.holdings.dividends

  return (
    <div className="space-y-3 text-left text-xs">
      <p className="flex justify-between gap-4 text-sm font-medium">
        <span>{copy.estimatedWithholding}</span>
        <span className="tabular-nums">
          {formatRate(estimate.rate, locale)}
        </span>
      </p>
      <ul className="space-y-3">
        {withheldTaxes(amount ?? 0, estimate, currency).map(
          ({ tax, amount: withheld }, index) => (
            <li key={index} className="space-y-0.5">
              <p className="flex justify-between gap-4 font-medium">
                <span>{countryName(tax.country)}</span>
                {amount != null && (
                  <Sensitive>
                    <span className="tabular-nums">
                      {formatCurrency(withheld, locale, currency)}
                    </span>
                  </Sensitive>
                )}
              </p>
              <p>
                {tax.rate > 0
                  ? (index > 0
                      ? copy.withheldFromRest
                      : copy.withheldFromDividend
                    ).replace("{rate}", formatRate(tax.rate, locale))
                  : (index > 0
                      ? copy.notWithheldByEntity
                      : copy.notWithheld
                    ).replace("{entity}", entityName)}
              </p>
              {tax.note && <p>{copy.withholdingNotes[tax.note]}</p>}
              <p className="text-muted-foreground">
                {copy.withholdingEvidence[tax.evidence].replace(
                  "{entity}",
                  entityName,
                )}
                {tax.source && (
                  <>
                    {" "}
                    <a
                      href={tax.source}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="underline underline-offset-2 hover:text-foreground"
                    >
                      {copy.withholdingSource}
                    </a>
                  </>
                )}
              </p>
            </li>
          ),
        )}
      </ul>
      <div className="flex items-center justify-between gap-4 border-t pt-3">
        <span className="text-muted-foreground">
          {copy.withholdingChecked.replace(
            "{date}",
            formatDate(estimate.checked_on, locale),
          )}
        </span>
        <button
          type="button"
          className="font-medium text-primary hover:underline"
          onClick={onChange}
          data-testid={`${id}-change`}
        >
          {copy.changeRate}
        </button>
      </div>
    </div>
  )
}
