import { useState } from "react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Input } from "@/components/ui/Input"
import { Label } from "@/components/ui/Label"
import { localDay, toLocalDay } from "@/components/manual/depositDates"
import { formatCompactCurrency, formatCurrency } from "@/lib/formatters"
import { getCurrencySymbol } from "@/lib/utils"
import { saveAlternativeValuation } from "@/services/api"
import {
  companyMultiple,
  multipleOf,
  type AlternativeHolding,
} from "@/utils/alternatives"
import { AlternativeActionDialog } from "./AlternativeActionDialog"
import { formatMultiple } from "./alternativeLabels"

interface AlternativeValuationDialogProps {
  holding: AlternativeHolding
  onClose: () => void
  onSaved: () => void
}

export function AlternativeValuationDialog({
  holding,
  onClose,
  onSaved,
}: AlternativeValuationDialogProps) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const copy = t.alternatives.valuation

  const [value, setValue] = useState<number | null>(holding.value)
  const [date, setDate] = useState(localDay())
  const [note, setNote] = useState("")
  const [isSubmitting, setIsSubmitting] = useState(false)

  const money = (amount: number) =>
    formatCurrency(amount, locale, holding.currency)
  const multiple =
    value != null
      ? multipleOf(value, holding.collected, holding.invested)
      : null
  const companyGrowth = companyMultiple(holding.info)

  const handleSubmit = async () => {
    if (
      value == null ||
      value < 0 ||
      !date ||
      !holding.entityId ||
      !holding.key
    ) {
      showToast(copy.invalid, "error", { reportable: false })
      return
    }
    if (date < toLocalDay(holding.start)) {
      showToast(copy.beforePurchase, "error", { reportable: false })
      return
    }
    setIsSubmitting(true)
    try {
      await saveAlternativeValuation({
        entity_id: holding.entityId,
        entity_account_id: holding.entityAccountId,
        key: holding.key,
        date,
        value,
        note: note.trim() || null,
      })
      showToast(copy.success, "success")
      onSaved()
      onClose()
    } catch (error) {
      console.error("Save alternative valuation failed", error)
      showToast(copy.error, "error")
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <AlternativeActionDialog
      onClose={onClose}
      title={copy.title}
      subtitle={holding.name}
      confirmText={t.common.save}
      onConfirm={handleSubmit}
      isSubmitting={isSubmitting}
    >
      <div className="space-y-2">
        <Label htmlFor="alternative-valuation-value">{copy.value}</Label>
        <DecimalInput
          id="alternative-valuation-value"
          value={value}
          onValueChange={setValue}
          placeholder="0.00"
          prefix={getCurrencySymbol(holding.currency)}
        />
        {multiple !== null && (
          <p
            className="text-sm text-muted-foreground"
            data-testid="valuation-multiple"
          >
            {(holding.collected > 0
              ? copy.equivalentCollected
              : copy.equivalent
            )
              .replace("{multiple}", formatMultiple(multiple, locale))
              .replace("{invested}", money(holding.invested))
              .replace("{collected}", money(holding.collected))}
          </p>
        )}
        {companyGrowth !== null && (
          <div className="space-y-1.5 rounded-md bg-muted/60 p-3 text-sm text-muted-foreground">
            <p>
              {copy.companyHint
                .replace(
                  "{before}",
                  formatCompactCurrency(
                    holding.info?.entry_company_value ?? 0,
                    locale,
                    holding.currency,
                  ),
                )
                .replace(
                  "{now}",
                  formatCompactCurrency(
                    holding.info?.company_value ?? 0,
                    locale,
                    holding.currency,
                  ),
                )}
            </p>
            <button
              type="button"
              className="font-medium text-foreground underline underline-offset-4"
              onClick={() =>
                setValue(
                  Math.round(holding.pending * companyGrowth * 100) / 100,
                )
              }
            >
              {copy.useMultiple.replace(
                "{multiple}",
                formatMultiple(companyGrowth, locale),
              )}
            </button>
            <p>{copy.dilution}</p>
          </div>
        )}
      </div>
      <div className="space-y-2">
        <Label>{copy.date}</Label>
        <DatePicker value={date} onChange={setDate} maxDate={localDay()} />
      </div>
      <div className="space-y-2">
        <Label htmlFor="alternative-valuation-note">
          {copy.note}{" "}
          <span className="font-normal text-muted-foreground">
            ({t.common.optional.toLowerCase()})
          </span>
        </Label>
        <Input
          id="alternative-valuation-note"
          value={note}
          maxLength={200}
          placeholder={copy.notePlaceholder}
          onChange={event => setNote(event.target.value)}
        />
      </div>
    </AlternativeActionDialog>
  )
}
