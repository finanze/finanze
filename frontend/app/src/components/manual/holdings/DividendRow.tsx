import { useState } from "react"
import { ChevronDown } from "lucide-react"

import { useI18n } from "@/i18n"
import { Checkbox } from "@/components/ui/Checkbox"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import type { DividendSuggestion, HoldingProductType } from "@/types/position"
import { localDay } from "../depositDates"
import { DividendRate } from "./DividendRate"
import {
  draftProblem,
  withheldFrom,
  type DividendDraft,
  type Withholding,
} from "./dividendDrafts"
import {
  formatQuantity,
  formatUnitPrice,
  roundMoney,
  withUnits,
  type UnitWords,
} from "./holdingUtils"

interface DividendRowProps {
  id: string
  suggestion: DividendSuggestion
  draft: DividendDraft
  withholding: Withholding
  entityName: string
  productType: HoldingProductType
  words: UnitWords
  disabled: boolean
  onChange: (changes: Partial<DividendDraft>) => void
  onNotReceived: () => void
}

/** A dividend found: what it was in a line, and its details to correct them. */
export function DividendRow({
  id,
  suggestion,
  draft,
  withholding,
  entityName,
  productType,
  words,
  disabled,
  onChange,
  onNotReceived,
}: DividendRowProps) {
  const { t, locale } = useI18n()
  const [open, setOpen] = useState(false)
  const holdings = t.management.manualPositions.holdings
  const copy = holdings.dividends
  const { currency } = suggestion
  const day = formatDate(draft.date, locale)
  const [beforeNet, afterNet] = copy.net.split("{amount}")
  const withheld = withheldFrom(draft.amount, withholding, currency) ?? 0
  const problem = draft.included ? draftProblem(draft) : null
  const problems = {
    date: holdings.errors.IN_FUTURE,
    shares: copy.invalidShares,
    amount: copy.invalidAmount,
  }
  const doubt =
    suggestion.certainty === "PARTIAL_HISTORY"
      ? copy.partialHistory
      : suggestion.certainty === "CHANGED_BETWEEN_SAVES"
        ? copy.changedBetweenSaves
        : null

  return (
    <li className="py-2.5" data-testid={id}>
      <div className="flex items-center gap-3">
        <Checkbox
          checked={draft.included}
          onCheckedChange={included => onChange({ included })}
          disabled={disabled}
          aria-label={copy.include.replace("{date}", day)}
          data-testid={`${id}-include`}
        />
        <div
          className={cn(
            "relative flex min-w-0 flex-1 items-center gap-2 sm:gap-3",
            !draft.included && "opacity-60",
          )}
        >
          <button
            type="button"
            className="min-w-0 flex-1 text-left after:absolute after:inset-0 after:content-['']"
            onClick={() => setOpen(!open)}
            aria-expanded={open}
            data-testid={`${id}-details`}
          >
            <span className="block text-sm font-medium">{day}</span>
            <Sensitive>
              <span className="block text-xs text-muted-foreground">
                {copy.row
                  .replace(
                    "{units}",
                    draft.shares === 1 ? words.one : words.other,
                  )
                  .replace(
                    "{shares}",
                    formatQuantity(draft.shares ?? 0, locale, productType),
                  )
                  .replace(
                    "{price}",
                    formatUnitPrice(
                      suggestion.per_share,
                      locale,
                      suggestion.per_share_currency,
                      4,
                    ),
                  )}
              </span>
            </Sensitive>
          </button>
          <div className="shrink-0 text-right tabular-nums">
            <Sensitive>
              <span
                className="block text-sm font-medium"
                data-testid={`${id}-gross`}
              >
                {formatCurrency(draft.amount ?? 0, locale, currency)}
              </span>
            </Sensitive>
            <div className="flex items-center justify-end gap-1.5 text-xs text-muted-foreground">
              <DividendRate
                id={`${id}-rate`}
                name={day}
                entityName={entityName}
                withholding={withholding}
                isOwn={draft.rate !== undefined}
                amount={draft.amount}
                currency={currency}
                disabled={disabled}
                onChange={rate => onChange({ rate })}
              />
              {withheld > 0 && (
                <Sensitive>
                  <span data-testid={`${id}-net`}>
                    <span className="max-sm:sr-only">{beforeNet}</span>
                    {formatCurrency(
                      (draft.amount ?? 0) - withheld,
                      locale,
                      currency,
                    )}
                    <span className="max-sm:sr-only">{afterNet}</span>
                  </span>
                </Sensitive>
              )}
            </div>
          </div>
          <ChevronDown
            className={cn(
              "h-4 w-4 shrink-0 text-muted-foreground transition-transform",
              open && "rotate-180",
            )}
          />
        </div>
      </div>
      {doubt && (
        <p
          className="mt-1 text-xs text-amber-600 dark:text-amber-400"
          data-testid={`${id}-doubt`}
        >
          {withUnits(doubt, words)}
        </p>
      )}
      {problem && (
        <p
          className="mt-1 text-xs text-red-600 dark:text-red-400"
          data-testid={`${id}-problem`}
        >
          {problems[problem]}
        </p>
      )}
      {open && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div className="col-span-2 space-y-1 sm:col-span-1">
              <Label htmlFor={`${id}-date`} className="text-xs">
                {copy.date}
              </Label>
              <DatePicker
                id={`${id}-date`}
                value={draft.date}
                onChange={date => onChange({ date: date || suggestion.date })}
                maxDate={localDay()}
                disabled={disabled}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor={`${id}-shares`} className="text-xs">
                {words.label}
              </Label>
              <DecimalInput
                id={`${id}-shares`}
                data-testid={`${id}-shares`}
                value={draft.shares}
                disabled={disabled}
                onValueChange={shares =>
                  onChange({
                    shares,
                    included: true,
                    ...(shares != null
                      ? {
                          amount: roundMoney(
                            shares * suggestion.price,
                            currency,
                          ),
                        }
                      : {}),
                  })
                }
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor={`${id}-amount`} className="text-xs">
                {copy.amount}
              </Label>
              <DecimalInput
                id={`${id}-amount`}
                data-testid={`${id}-amount`}
                value={draft.amount}
                prefix={getCurrencySymbol(currency)}
                disabled={disabled}
                onValueChange={amount => onChange({ amount, included: true })}
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span>
              {copy.exDate.replace(
                "{date}",
                formatDate(suggestion.ex_date, locale),
              )}
            </span>
            <button
              type="button"
              className="font-medium text-primary hover:underline disabled:opacity-60"
              onClick={onNotReceived}
              disabled={disabled}
              data-testid={`${id}-not-received`}
            >
              {copy.notReceived}
            </button>
          </div>
          <p className="text-xs text-muted-foreground">
            {copy.notReceivedHint}
          </p>
        </div>
      )}
    </li>
  )
}
