import { useEffect, useMemo, useState } from "react"
import { CircleCheckBig, Trash2, Undo2, X } from "lucide-react"

import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { DatePicker } from "@/components/ui/DatePicker"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { getManualHoldingLots, tradeManualPosition } from "@/services/api"
import type {
  TradeManualPositionRequest,
  TradeManualPositionResponse,
} from "@/types/position"
import { localDay } from "../depositDates"
import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
  DIALOG_FOOTER_CLASS,
  ManualDialog,
} from "../ManualDialog"
import {
  formatQuantity,
  invalidTradeMessage,
  unitWords,
  useTradePreview,
  withUnits,
} from "./holdingUtils"
import {
  instrumentOf,
  unitPriceOf,
  type HoldingTarget,
} from "./TradeHoldingDialog"
import {
  PriceSuggestionHint,
  nextAutoPrice,
  samePrice,
  useSuggestedPrice,
} from "./priceSuggestion"

interface DeleteHoldingDialogProps {
  target: HoldingTarget | null
  // trades need the saved holding, so pending local edits block them
  canSell: boolean
  onClose: () => void
  onSold: (result: TradeManualPositionResponse) => void
  onDelete: (discardTransactions: boolean) => void
}

export function DeleteHoldingDialog({
  target,
  canSell,
  onClose,
  onSold,
  onDelete,
}: DeleteHoldingDialogProps) {
  return (
    <ManualDialog open={target !== null} onClose={onClose} size="md">
      {target && (
        <DeleteHoldingChoices
          key={target.entryId}
          target={target}
          canSell={canSell}
          onClose={onClose}
          onSold={onSold}
          onDelete={onDelete}
        />
      )}
    </ManualDialog>
  )
}

type Choice = "sold" | "mistake" | null

function DeleteHoldingChoices({
  target,
  canSell,
  onClose,
  onSold,
  onDelete,
}: {
  target: HoldingTarget
  canSell: boolean
  onClose: () => void
  onSold: (result: TradeManualPositionResponse) => void
  onDelete: (discardTransactions: boolean) => void
}) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const ht = t.management.manualPositions.holdings
  const dt = ht.delete
  const words = unitWords(ht.units, target.productType, target.symbol)
  const symbol = getCurrencySymbol(target.currency)

  const [choice, setChoice] = useState<Choice>(null)
  const [linkedCount, setLinkedCount] = useState<number | null>(null)
  const [discardTransactions, setDiscardTransactions] = useState(true)
  const [date, setDate] = useState(() => localDay())
  const [price, setPrice] = useState<number | null>(() => unitPriceOf(target))
  // the price filled in for the date, until one is typed
  const [filledPrice, setFilledPrice] = useState<number | null>(() =>
    unitPriceOf(target),
  )
  const instrument = useMemo(() => instrumentOf(target), [target])
  const suggested = useSuggestedPrice(
    choice === "sold" ? instrument : null,
    date,
  )
  const fillPrice = (value: number) => {
    setPrice(value)
    setFilledPrice(value)
  }
  const [fees, setFees] = useState<number | null>(null)
  const [showFees, setShowFees] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  useModalBackLock(isSubmitting)

  useEffect(() => {
    let cancelled = false
    getManualHoldingLots(target.entityId, target.productType, target.entryId)
      .then(lots => {
        if (!cancelled) setLinkedCount(lots.transaction_ids.length)
      })
      .catch(() => {
        if (!cancelled) setLinkedCount(0)
      })
    return () => {
      cancelled = true
    }
  }, [target.entityId, target.productType, target.entryId])

  const formatShares = (value: number) =>
    formatQuantity(value, locale, target.productType)
  const formatAmount = (value: number | null | undefined) =>
    formatCurrency(value ?? 0, locale, target.currency)

  // the close of the day stands in for a price nobody typed
  useEffect(() => {
    const next = nextAutoPrice({
      price,
      filled: filledPrice,
      date,
      todayPrice: unitPriceOf(target),
      suggestion: suggested.suggestion,
    })
    if (next != null) fillPrice(next)
  }, [date, suggested.suggestion])

  const saleRequest = useMemo<TradeManualPositionRequest | null>(
    () =>
      choice === "sold" && price != null && price >= 0 && date
        ? {
            entity_id: target.entityId,
            product_type: target.productType,
            entry_id: target.entryId,
            kind: "SELL",
            date,
            shares: target.shares,
            price,
            fees: fees ?? 0,
          }
        : null,
    [choice, target, date, price, fees],
  )
  const preview = useTradePreview(saleRequest)
  const saleError = preview.invalid
    ? invalidTradeMessage(
        preview.invalid,
        ht.errors as Record<string, string>,
        locale,
        formatShares,
        words,
      )
    : preview.failed
      ? ht.trade.error
      : null

  const recordSale = async () => {
    if (!saleRequest || !preview.result || saleError) return
    setIsSubmitting(true)
    try {
      onSold(await tradeManualPosition({ ...saleRequest, preview: false }))
      onClose()
    } catch (error) {
      console.error("Manual sale failed", error)
      showToast(ht.trade.error, "error")
    } finally {
      setIsSubmitting(false)
    }
  }

  const optionClass =
    "flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-accent/50 disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-transparent"

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="delete-holding-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0 space-y-1">
          <CardTitle className="text-xl">{dt.title}</CardTitle>
          <p className="truncate text-sm text-muted-foreground">
            {target.name}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className={cn("space-y-3", DIALOG_BODY_CLASS)}>
        <button
          type="button"
          className={cn(
            optionClass,
            choice === "sold" &&
              "border-green-500/60 bg-green-500/5 hover:bg-green-500/10",
          )}
          onClick={() => setChoice("sold")}
          disabled={!canSell}
          aria-pressed={choice === "sold"}
          data-testid="delete-holding-sold"
        >
          <CircleCheckBig className="mt-0.5 h-5 w-5 shrink-0 text-green-600 dark:text-green-400" />
          <span className="space-y-0.5">
            <span className="block font-medium">{dt.sold}</span>
            <span className="block text-sm text-muted-foreground">
              {canSell
                ? withUnits(dt.soldDescription, words).replace(
                    "{shares}",
                    formatShares(target.shares),
                  )
                : dt.saveChangesFirst}
            </span>
          </span>
        </button>
        {choice === "sold" && (
          <div className="space-y-3 pl-1">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="delete-holding-date">{ht.trade.date}</Label>
                <DatePicker
                  id="delete-holding-date"
                  value={date}
                  onChange={setDate}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="delete-holding-price">
                  {withUnits(ht.trade.price, words)}
                </Label>
                <DecimalInput
                  id="delete-holding-price"
                  data-testid="delete-holding-price"
                  value={price}
                  prefix={symbol}
                  onValueChange={setPrice}
                />
                <PriceSuggestionHint
                  state={suggested}
                  price={price}
                  currency={target.currency}
                  onUse={fillPrice}
                  testId="delete-holding-price-suggestion"
                />
              </div>
            </div>
            {showFees ? (
              <div className="space-y-2">
                <Label htmlFor="delete-holding-fees">{ht.trade.fees}</Label>
                <DecimalInput
                  id="delete-holding-fees"
                  value={fees}
                  prefix={symbol}
                  onValueChange={setFees}
                />
              </div>
            ) : (
              <button
                type="button"
                className="text-sm font-medium text-primary hover:underline"
                onClick={() => setShowFees(true)}
              >
                + {ht.trade.addFees}
              </button>
            )}
            <div
              className="-ml-7 -mr-6 border-y border-border bg-muted/40 py-3 pl-7 pr-6 text-sm sm:mx-0 sm:rounded-md sm:border sm:px-3 sm:py-2"
              data-testid="delete-holding-sale-summary"
              aria-live="polite"
            >
              {saleError ? (
                <p className="text-red-600 dark:text-red-400">{saleError}</p>
              ) : !saleRequest ? (
                <p className="text-muted-foreground">—</p>
              ) : preview.loading || !preview.result ? (
                <p className="text-muted-foreground">{ht.trade.working}</p>
              ) : preview.result.realized_gain == null ? (
                <Sensitive>
                  <p data-testid="delete-holding-no-cost">
                    {ht.trade.sellNoCost.replace(
                      "{proceeds}",
                      formatAmount(preview.result.proceeds),
                    )}
                  </p>
                </Sensitive>
              ) : (
                <Sensitive>
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-muted-foreground">
                      {ht.trade.sellGain}
                    </span>
                    <span
                      className="font-semibold"
                      data-testid="delete-holding-gain"
                    >
                      {formatAmount(preview.result.realized_gain)}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {ht.trade.sellCost
                      .replace("{cost}", formatAmount(preview.result.cost_sold))
                      .replace(
                        "{proceeds}",
                        formatAmount(preview.result.proceeds),
                      )}
                  </p>
                </Sensitive>
              )}
            </div>
          </div>
        )}
        <button
          type="button"
          className={cn(
            optionClass,
            choice === "mistake" &&
              "border-red-500/60 bg-red-500/5 hover:bg-red-500/10",
          )}
          onClick={() => setChoice("mistake")}
          aria-pressed={choice === "mistake"}
          data-testid="delete-holding-mistake"
        >
          <Undo2 className="mt-0.5 h-5 w-5 shrink-0 text-red-600 dark:text-red-400" />
          <span className="space-y-0.5">
            <span className="block font-medium">{dt.mistake}</span>
            <span className="block text-sm text-muted-foreground">
              {dt.mistakeDescription}
            </span>
          </span>
        </button>
        {choice === "mistake" && linkedCount != null && linkedCount > 0 && (
          <div className="space-y-1 pt-1">
            <div className="flex items-center gap-2">
              <Switch
                id="delete-holding-transactions"
                data-testid="delete-holding-transactions"
                checked={discardTransactions}
                onCheckedChange={setDiscardTransactions}
              />
              <Label
                htmlFor="delete-holding-transactions"
                className="cursor-pointer text-sm"
              >
                {(linkedCount === 1
                  ? dt.deleteTransactionsSingle
                  : dt.deleteTransactionsPlural
                ).replace("{count}", String(linkedCount))}
              </Label>
            </div>
            {!discardTransactions && (
              <p className="pl-11 text-xs text-amber-600 dark:text-amber-400">
                {dt.keepTransactionsWarning}
              </p>
            )}
          </div>
        )}
      </CardContent>
      {choice && (
        <CardFooter className={DIALOG_FOOTER_CLASS}>
          <Button variant="outline" onClick={onClose} disabled={isSubmitting}>
            {t.common.cancel}
          </Button>
          {choice === "sold" ? (
            <Button
              onClick={recordSale}
              disabled={
                isSubmitting ||
                !preview.result ||
                preview.loading ||
                (suggested.loading && samePrice(price, filledPrice)) ||
                Boolean(saleError)
              }
              data-testid="delete-holding-confirm-sale"
            >
              {dt.confirmSale}
            </Button>
          ) : (
            <Button
              variant="destructive"
              onClick={() =>
                onDelete(discardTransactions && (linkedCount ?? 0) > 0)
              }
              disabled={linkedCount === null}
              data-testid="delete-holding-confirm"
            >
              <Trash2 className="mr-2 h-4 w-4" />
              {dt.confirmDelete}
            </Button>
          )}
        </CardFooter>
      )}
    </Card>
  )
}
