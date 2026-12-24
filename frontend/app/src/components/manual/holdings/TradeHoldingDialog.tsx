import { useEffect, useMemo, useState } from "react"
import { X } from "lucide-react"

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
import { Label } from "@/components/ui/Label"
import { DatePicker } from "@/components/ui/DatePicker"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { getManualHoldingLots, tradeManualPosition } from "@/services/api"
import {
  ProductType,
  type HoldingProductType,
  type HoldingTradeKind,
  type TradeManualPositionRequest,
  type TradeManualPositionResponse,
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
  formatUnitPrice,
  invalidTradeMessage,
  roundMoney,
  roundPrice,
  roundQuantity,
  unitWords,
  useTradePreview,
  withUnits,
} from "./holdingUtils"
import {
  PriceSuggestionHint,
  nextAutoPrice,
  samePrice,
  useSuggestedPrice,
  type PriceInstrument,
} from "./priceSuggestion"

export interface HoldingTarget {
  entityId: string
  entityName: string
  productType: HoldingProductType
  entryId: string
  name: string
  isin?: string | null
  ticker?: string | null
  equityType?: string | null
  issuer?: string | null
  // coins
  symbol?: string | null
  contractAddress?: string | null
  provider?: string | null
  providerId?: string | null
  // what its trades are in
  currency: string
  shares: number
  marketValue: number
  initialInvestment: number
}

/** What the price of a holding is looked up by. */
export const instrumentOf = (target: HoldingTarget): PriceInstrument => ({
  productType: target.productType,
  currency: target.currency,
  isin: target.isin,
  ticker: target.ticker,
  name: target.name,
  equityType: target.equityType,
  provider: target.provider,
  providerId: target.providerId,
})

interface TradeHoldingDialogProps {
  target: HoldingTarget | null
  kind: HoldingTradeKind
  onClose: () => void
  onTraded: (result: TradeManualPositionResponse) => void
}

export function TradeHoldingDialog({
  target,
  kind,
  onClose,
  onTraded,
}: TradeHoldingDialogProps) {
  return (
    <ManualDialog open={target !== null} onClose={onClose}>
      {target && (
        <TradeHoldingForm
          key={`${target.entryId}-${kind}`}
          target={target}
          initialKind={kind}
          onClose={onClose}
          onTraded={onTraded}
        />
      )}
    </ManualDialog>
  )
}

export const unitPriceOf = (target: {
  shares: number
  marketValue: number
}): number | null =>
  target.shares > 0 && target.marketValue > 0
    ? roundPrice(target.marketValue / target.shares)
    : null

function TradeHoldingForm({
  target,
  initialKind,
  onClose,
  onTraded,
}: {
  target: HoldingTarget
  initialKind: HoldingTradeKind
  onClose: () => void
  onTraded: (result: TradeManualPositionResponse) => void
}) {
  const { t, locale } = useI18n()
  const { showToast } = useAppContext()
  const ht = t.management.manualPositions.holdings
  const tt = ht.trade
  const words = unitWords(ht.units, target.productType, target.symbol)
  const symbol = getCurrencySymbol(target.currency)

  const [kind, setKind] = useState<HoldingTradeKind>(initialKind)
  // received without paying: there is nothing to pay, only what it was worth
  const isReward = kind === "REWARD"
  const [shares, setShares] = useState<number | null>(null)
  // an amount typed instead of shares, which the shares then follow
  const [typedAmount, setTypedAmount] = useState<number | null>(null)
  const [price, setPrice] = useState<number | null>(() => unitPriceOf(target))
  // the price filled in for the date, until one is typed
  const [filledPrice, setFilledPrice] = useState<number | null>(() =>
    unitPriceOf(target),
  )
  const [date, setDate] = useState(() => localDay())
  const instrument = useMemo(() => instrumentOf(target), [target])
  const suggested = useSuggestedPrice(instrument, date)
  const [fees, setFees] = useState<number | null>(null)
  const [showFees, setShowFees] = useState(false)
  const [tradesAfter, setTradesAfter] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  useModalBackLock(isSubmitting)

  useEffect(() => {
    let cancelled = false
    getManualHoldingLots(target.entityId, target.productType, target.entryId)
      .then(lots => {
        if (!cancelled) setTradesAfter(lots.trades_after)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [target.entityId, target.productType, target.entryId])

  const formatShares = (value: number) =>
    formatQuantity(value, locale, target.productType)
  const formatAmount = (value: number | null | undefined) =>
    formatCurrency(value ?? 0, locale, target.currency)

  const fillPrice = (value: number) => {
    setPrice(value)
    setFilledPrice(value)
  }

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

  // an amount typed buys whatever shares the price gives
  useEffect(() => {
    if (typedAmount != null && price != null && price > 0) {
      setShares(roundQuantity(typedAmount / price, target.productType))
    }
  }, [price])

  const amount =
    shares != null && price != null
      ? roundMoney(shares * price, target.currency)
      : null

  const request = useMemo<TradeManualPositionRequest | null>(() => {
    if (shares == null || shares <= 0 || !date) return null
    if (price != null && price < 0) return null
    if (isReward) {
      return {
        entity_id: target.entityId,
        product_type: target.productType,
        entry_id: target.entryId,
        kind,
        date,
        shares,
        price: price ?? 0,
      }
    }
    if (price == null) return null
    return {
      entity_id: target.entityId,
      product_type: target.productType,
      entry_id: target.entryId,
      kind,
      date,
      shares,
      price,
      fees: fees ?? 0,
      // an amount typed is what was paid or received, kept as it is
      ...(typedAmount != null && typedAmount >= 0
        ? { amount: typedAmount }
        : {}),
    }
  }, [target, kind, date, shares, price, fees, typedAmount])

  const preview = useTradePreview(request)
  const result = preview.result
  const sellsTooMuch =
    kind === "SELL" && shares != null && shares > target.shares
  const errorMessage = sellsTooMuch
    ? withUnits(ht.errors.MORE_THAN_HELD, words).replace(
        "{limit}",
        formatShares(target.shares),
      )
    : preview.invalid
      ? invalidTradeMessage(
          preview.invalid,
          ht.errors as Record<string, string>,
          locale,
          formatShares,
          words,
        )
      : preview.failed
        ? tt.error
        : null
  const canSubmit =
    request !== null &&
    result !== null &&
    !preview.loading &&
    // not with the price of another day while the close of this one is sought
    !(suggested.loading && samePrice(price, filledPrice)) &&
    !errorMessage &&
    !isSubmitting

  const handleSubmit = async () => {
    if (!canSubmit || !request) return
    setIsSubmitting(true)
    try {
      const saved = await tradeManualPosition({ ...request, preview: false })
      onTraded(saved)
      onClose()
    } catch (error) {
      console.error("Manual trade failed", error)
      showToast(tt.error, "error")
    } finally {
      setIsSubmitting(false)
    }
  }

  const kindButton = (value: HoldingTradeKind, label: string) => (
    <button
      type="button"
      onClick={() => setKind(value)}
      aria-pressed={kind === value}
      data-testid={`trade-kind-${value.toLowerCase()}`}
      className={cn(
        "flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
        kind === value
          ? "bg-background text-foreground shadow-sm"
          : "text-muted-foreground hover:text-foreground",
      )}
    >
      {label}
    </button>
  )

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="trade-dialog">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0">
        <div className="min-w-0 space-y-1">
          <CardTitle className="text-xl">
            {isReward
              ? tt.rewardTitle
              : kind === "BUY"
                ? tt.buyTitle
                : tt.sellTitle}
          </CardTitle>
          <p className="truncate text-sm text-muted-foreground">
            {target.name} · {target.entityName}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={onClose}
          disabled={isSubmitting}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className={cn("space-y-5", DIALOG_BODY_CLASS)}>
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {kindButton("BUY", ht.actions.buy)}
          {kindButton("SELL", ht.actions.sell)}
          {target.productType === ProductType.CRYPTO &&
            kindButton("REWARD", tt.reward)}
        </div>
        {isReward && (
          <p className="text-sm text-muted-foreground">{tt.rewardHint}</p>
        )}
        <p className="text-xs text-muted-foreground">
          {withUnits(tt.held, words).replace(
            "{shares}",
            formatShares(target.shares),
          )}
        </p>

        <div className={cn("grid gap-3", !isReward && "grid-cols-2")}>
          <div className="space-y-2">
            <Label htmlFor="trade-shares">{words.label}</Label>
            <DecimalInput
              id="trade-shares"
              data-testid="trade-shares"
              value={shares}
              onValueChange={value => {
                setTypedAmount(null)
                setShares(value)
              }}
            />
            {kind === "SELL" && (
              <button
                type="button"
                className="text-xs font-medium text-primary hover:underline"
                onClick={() => {
                  setTypedAmount(null)
                  setShares(target.shares)
                }}
                data-testid="trade-sell-all"
              >
                {tt.sellAll} ({formatShares(target.shares)})
              </button>
            )}
          </div>
          {!isReward && (
            <div className="space-y-2">
              <Label htmlFor="trade-amount">{tt.amount}</Label>
              <DecimalInput
                id="trade-amount"
                data-testid="trade-amount"
                value={typedAmount ?? amount}
                prefix={symbol}
                onValueChange={value => {
                  setTypedAmount(value)
                  if (value == null || price == null || price <= 0) return
                  setShares(roundQuantity(value / price, target.productType))
                }}
              />
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="trade-price">
              {withUnits(isReward ? tt.rewardPrice : tt.price, words)}
              {isReward && (
                <span className="ml-1 text-xs font-normal text-muted-foreground">
                  ({t.common.optional})
                </span>
              )}
            </Label>
            <DecimalInput
              id="trade-price"
              data-testid="trade-price"
              value={price}
              prefix={symbol}
              onValueChange={setPrice}
            />
            <PriceSuggestionHint
              state={suggested}
              price={price}
              currency={target.currency}
              onUse={fillPrice}
              testId="trade-price-suggestion"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="trade-date">{tt.date}</Label>
            <DatePicker id="trade-date" value={date} onChange={setDate} />
            {date !== localDay() && (
              <button
                type="button"
                className="text-xs font-medium text-primary hover:underline"
                onClick={() => setDate(localDay())}
                data-testid="trade-today"
              >
                {tt.today}
              </button>
            )}
          </div>
        </div>
        {tradesAfter && (
          <p className="-mt-2 text-xs text-muted-foreground">
            {tt.datesAfter.replace("{date}", formatDate(tradesAfter, locale))}
          </p>
        )}

        {isReward ? null : showFees ? (
          <div className="space-y-2">
            <Label htmlFor="trade-fees">{tt.fees}</Label>
            <DecimalInput
              id="trade-fees"
              data-testid="trade-fees"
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
            data-testid="trade-add-fees"
          >
            + {tt.addFees}
          </button>
        )}

        <div
          className="-mx-6 space-y-1 border-y border-border bg-muted/40 px-6 py-3 text-sm last:!-mb-6 last:border-b-0 sm:mx-0 sm:rounded-md sm:border sm:px-4 sm:last:!mb-0 sm:last:border-b"
          data-testid="trade-summary"
          aria-live="polite"
        >
          {errorMessage ? (
            <p
              className="text-red-600 dark:text-red-400"
              data-testid="trade-error"
            >
              {errorMessage}
            </p>
          ) : !request ? (
            <p className="text-muted-foreground">—</p>
          ) : preview.loading || !result ? (
            <p className="text-muted-foreground">{tt.working}</p>
          ) : kind !== "SELL" ? (
            <Sensitive>
              <p data-testid="trade-result">
                {withUnits(
                  isReward
                    ? tt.rewardSummary
                    : result.initial_investment == null
                      ? tt.holdNoCost
                      : tt.buySummary,
                  words,
                )
                  .replace("{shares}", formatShares(result.shares))
                  .replace(
                    "{invested}",
                    formatAmount(result.initial_investment),
                  )
                  .replace(
                    "{price}",
                    formatUnitPrice(
                      result.average_buy_price ?? 0,
                      locale,
                      target.currency,
                    ),
                  )}
              </p>
            </Sensitive>
          ) : (
            <Sensitive>
              {result.realized_gain == null ? (
                <p data-testid="trade-no-cost">
                  {tt.sellNoCost.replace(
                    "{proceeds}",
                    formatAmount(result.proceeds),
                  )}
                </p>
              ) : (
                <>
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-muted-foreground">{tt.sellGain}</span>
                    <span
                      className={cn(
                        "text-lg font-semibold",
                        result.realized_gain >= 0
                          ? "text-green-600 dark:text-green-400"
                          : "text-red-600 dark:text-red-400",
                      )}
                      data-testid="trade-gain"
                    >
                      {formatAmount(result.realized_gain)}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {tt.sellCost
                      .replace("{cost}", formatAmount(result.cost_sold))
                      .replace("{proceeds}", formatAmount(result.proceeds))}
                  </p>
                </>
              )}
              <p className="text-xs text-muted-foreground">
                {result.closes_position
                  ? tt.closes
                  : withUnits(
                      result.initial_investment == null
                        ? tt.sellLeftNoCost
                        : tt.sellLeft,
                      words,
                    )
                      .replace("{shares}", formatShares(result.shares))
                      .replace(
                        "{invested}",
                        formatAmount(result.initial_investment),
                      )}
              </p>
            </Sensitive>
          )}
        </div>
      </CardContent>
      <CardFooter className={DIALOG_FOOTER_CLASS}>
        <Button variant="outline" onClick={onClose} disabled={isSubmitting}>
          {t.common.cancel}
        </Button>
        <Button
          onClick={handleSubmit}
          disabled={!canSubmit}
          data-testid="trade-confirm"
        >
          {isReward
            ? tt.confirmReward
            : kind === "BUY"
              ? tt.confirmBuy
              : tt.confirmSell}
        </Button>
      </CardFooter>
    </Card>
  )
}
