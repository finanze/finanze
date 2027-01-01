import { useState } from "react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { BadgeOption } from "@/components/ui/BadgeOption"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { localDay, toLocalDay } from "@/components/manual/depositDates"
import { refusalMessage } from "@/components/manual/holdings/holdingUtils"
import { formatCurrency } from "@/lib/formatters"
import { getCurrencySymbol } from "@/lib/utils"
import {
  partialAmortizeManualInvestment,
  settleManualInvestment,
} from "@/services/api"
import { ProductType } from "@/types/position"
import type { AlternativeHolding } from "@/utils/alternatives"
import { AlternativeActionDialog } from "./AlternativeActionDialog"

type Portion = "ALL" | "PART"

interface SellStakeDialogProps {
  holding: AlternativeHolding
  /** Lost altogether, nothing was paid for it. */
  lost: boolean
  onClose: () => void
  onSaved: () => void
}

export function SellStakeDialog({
  holding,
  lost,
  onClose,
  onSaved,
}: SellStakeDialogProps) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const copy = t.alternatives.sale
  const lossCopy = t.alternatives.loss

  const [portion, setPortion] = useState<Portion>("ALL")
  const [amount, setAmount] = useState<number | null>(null)
  const [date, setDate] = useState(localDay())
  const [fees, setFees] = useState<number | null>(0)
  const [retentions, setRetentions] = useState<number | null>(0)
  // what is kept is worked out until the user says otherwise
  const [typedRemaining, setTypedRemaining] = useState<number | null>()
  const [createInvestmentTx, setCreateInvestmentTx] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const symbol = getCurrencySymbol(holding.currency)
  const money = (value: number) =>
    formatCurrency(value, locale, holding.currency)
  const remaining =
    typedRemaining !== undefined
      ? typedRemaining
      : Math.max(Math.round((holding.value - (amount ?? 0)) * 100) / 100, 0)

  const save = () => {
    const common = {
      entity_id: holding.entityId ?? "",
      entry_id: holding.id,
      product_type: ProductType.ALTERNATIVE,
      create_investment_tx: createInvestmentTx,
    }
    if (lost) {
      return settleManualInvestment({ ...common, maturity: date, proceeds: 0 })
    }
    const sale = { fees: fees ?? 0, retentions: retentions ?? 0 }
    return portion === "ALL"
      ? settleManualInvestment({
          ...common,
          ...sale,
          maturity: date,
          proceeds: amount,
        })
      : partialAmortizeManualInvestment({
          ...common,
          ...sale,
          amount: amount ?? 0,
          date,
          remaining_value: remaining,
        })
  }

  const handleSubmit = async () => {
    if (!lost && (!amount || amount <= 0)) {
      showToast(copy.invalidAmount, "error", { reportable: false })
      return
    }
    if (!lost && portion === "PART" && remaining === null) {
      showToast(copy.invalidRemaining, "error", { reportable: false })
      return
    }
    if (date < toLocalDay(holding.start)) {
      showToast(t.alternatives.valuation.beforePurchase, "error", {
        reportable: false,
      })
      return
    }
    setIsSubmitting(true)
    try {
      await save()
      showToast(lost ? lossCopy.success : copy.success, "success")
      onSaved()
      onClose()
    } catch (error) {
      console.error("Register stake sale failed", error)
      const refusal = refusalMessage(
        error,
        t.management.manualPositions.holdings.errors,
        locale,
      )
      showToast(refusal ?? (lost ? lossCopy.error : copy.error), "error", {
        reportable: !refusal,
      })
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <AlternativeActionDialog
      onClose={onClose}
      title={lost ? lossCopy.title : copy.title}
      subtitle={holding.name}
      confirmText={lost ? lossCopy.confirm : copy.confirm}
      onConfirm={handleSubmit}
      isSubmitting={isSubmitting}
      destructive={lost}
    >
      {lost ? (
        <p className="text-sm text-muted-foreground">
          {lossCopy.message.replace(
            "{amount}",
            money(Math.max(holding.invested - holding.collected, 0)),
          )}
        </p>
      ) : (
        <>
          <div className="space-y-2">
            <Label>{copy.portion}</Label>
            <div
              className="flex flex-wrap gap-2"
              role="group"
              aria-label={copy.portion}
            >
              {(
                [
                  ["ALL", copy.whole],
                  ["PART", copy.part],
                ] as [Portion, string][]
              ).map(([value, label]) => (
                <BadgeOption
                  key={value}
                  active={portion === value}
                  onSelect={() => setPortion(value)}
                >
                  {label}
                </BadgeOption>
              ))}
            </div>
          </div>
          <div className="space-y-2">
            <Label htmlFor="stake-sale-amount">
              {copy.amount} <span className="text-red-500">*</span>
            </Label>
            <DecimalInput
              id="stake-sale-amount"
              value={amount}
              onValueChange={setAmount}
              placeholder="0.00"
              prefix={symbol}
            />
          </div>
          {portion === "PART" && (
            <div className="space-y-2">
              <Label htmlFor="stake-sale-remaining">{copy.remaining}</Label>
              <DecimalInput
                id="stake-sale-remaining"
                value={remaining}
                onValueChange={setTypedRemaining}
                placeholder="0.00"
                prefix={symbol}
              />
              <p className="text-sm text-muted-foreground">
                {copy.remainingHint}
              </p>
            </div>
          )}
        </>
      )}
      <div className="space-y-2">
        <Label>{lost ? lossCopy.date : copy.date}</Label>
        <DatePicker value={date} onChange={setDate} maxDate={localDay()} />
      </div>
      {!lost && (
        <div className="grid grid-cols-2 gap-4">
          <div className="space-y-2">
            <Label htmlFor="stake-sale-fees">{t.transactions.fees}</Label>
            <DecimalInput
              id="stake-sale-fees"
              value={fees}
              onValueChange={setFees}
              placeholder="0.00"
              prefix={symbol}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="stake-sale-retentions">
              {t.transactions.retentions}
            </Label>
            <DecimalInput
              id="stake-sale-retentions"
              value={retentions}
              onValueChange={setRetentions}
              placeholder="0.00"
              prefix={symbol}
            />
          </div>
        </div>
      )}
      {!holding.purchaseRecorded && (
        <div className="flex items-center gap-2">
          <Switch
            id="stake-sale-create-investment-tx"
            checked={createInvestmentTx}
            onCheckedChange={setCreateInvestmentTx}
          />
          <Label
            htmlFor="stake-sale-create-investment-tx"
            className="cursor-pointer text-sm"
          >
            {t.management.manualPositions.settle.createInvestmentTx}
          </Label>
        </div>
      )}
    </AlternativeActionDialog>
  )
}
