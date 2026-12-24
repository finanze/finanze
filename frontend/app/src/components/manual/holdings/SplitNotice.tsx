import { useI18n } from "@/i18n"
import { Button } from "@/components/ui/Button"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency } from "@/lib/formatters"
import type { HoldingProductType, SplitSuggestion } from "@/types/position"
import { formatQuantity, splitName, type UnitWords } from "./holdingUtils"

interface SplitNoticeProps {
  id: string
  suggestion: SplitSuggestion
  productType: HoldingProductType
  words: UnitWords
  disabled: boolean
  onApply: () => void
  onDiscard: () => void
}

/** A split the shares of a holding do not show, and what it would leave. */
export function SplitNotice({
  id,
  suggestion,
  productType,
  words,
  disabled,
  onApply,
  onDiscard,
}: SplitNoticeProps) {
  const { t, locale } = useI18n()
  const copy = t.management.manualPositions.holdings.splits
  const shares = (value: number) => formatQuantity(value, locale, productType)
  const money = (value: number) =>
    formatCurrency(value, locale, suggestion.currency)

  return (
    <div
      className="-mx-6 space-y-2 bg-muted/50 px-6 py-3 sm:mx-0 sm:rounded-md sm:px-3"
      data-testid={id}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 space-y-0.5">
          <p className="text-sm font-medium">
            {splitName(suggestion, copy, locale)}
          </p>
          <Sensitive>
            <p className="flex flex-wrap gap-x-4 text-sm tabular-nums text-muted-foreground">
              <span>
                {copy.shares
                  .replace("{before}", shares(suggestion.shares))
                  .replace("{after}", shares(suggestion.shares_after))
                  .replace(
                    "{units}",
                    suggestion.shares_after === 1 ? words.one : words.other,
                  )}
              </span>
              {suggestion.market_value !== suggestion.market_value_after && (
                <span>
                  {`${money(suggestion.market_value)} → ${money(suggestion.market_value_after)}`}
                </span>
              )}
            </p>
          </Sensitive>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={onDiscard}
            disabled={disabled}
            data-testid={`${id}-discard`}
          >
            {copy.discard}
          </Button>
          <Button
            size="sm"
            onClick={onApply}
            disabled={disabled}
            data-testid={`${id}-apply`}
          >
            {copy.apply}
          </Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">{copy.hint}</p>
    </div>
  )
}
