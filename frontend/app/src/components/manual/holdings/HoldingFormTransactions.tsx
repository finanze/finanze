import { useEffect, useMemo, useState } from "react"

import { useI18n } from "@/i18n"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { ProductType } from "@/types/position"
import type {
  HoldingProductType,
  ManualEntryTxOptions,
  ShareChangeKind,
  ShareChangePayload,
  TradeManualPositionRequest,
} from "@/types/position"
import { formatNumberInput, parseNumberInput } from "@/utils/manualData"
import { localDay } from "../depositDates"
import type { ManualPositionFormBase } from "../manualPositionTypes"
import {
  formatQuantity,
  formatUnitPrice,
  invalidTradeMessage,
  priceInput,
  quantityInput,
  roundPrice,
  roundQuantity,
  unitWords,
  useTradePreview,
  withUnits,
} from "./holdingUtils"
import {
  PurchaseLotsEditor,
  emptyLot,
  lotsToPurchases,
  purchaseTotals,
  type LotDraft,
} from "./PurchaseLotsEditor"
import {
  PriceSuggestionHint,
  nextAutoPrice,
  samePrice,
  suggestedValue,
  useSuggestedPrice,
  type PriceInstrument,
} from "./priceSuggestion"

/** Fields the stock, fund and coin forms keep for their transactions. */
export interface HoldingTransactionFields {
  shares: string
  average_buy_price: string
  initial_investment: string
  market_value: string
  currency: string
  _last_investment_field: string
  // a new holding bought on one day
  _purchase_date: string
  // the price and shares filled in from the close of that day, while shown
  _suggested_price: string
  _suggested_shares: string
  // or a list of purchases, as JSON
  _purchase_lots: string
  // "1" while the purchases set the totals
  _lots_drive_totals: string
  // what the holding was when its edit started
  _original_entry_id: string
  _original_shares: string
  _original_market_value: string
  // what a change of the share count means, as JSON
  _share_change: string
  _share_change_error: string
  // the cost the holding had before the one its trade leaves, as JSON
  _before_trade: string
}

type HoldingForm = ManualPositionFormBase & HoldingTransactionFields

export const holdingFormDefaults = (): Omit<
  HoldingTransactionFields,
  | "shares"
  | "average_buy_price"
  | "initial_investment"
  | "market_value"
  | "currency"
  | "_last_investment_field"
> => ({
  _purchase_date: "",
  _suggested_price: "",
  _suggested_shares: "",
  _purchase_lots: "",
  _lots_drive_totals: "1",
  _original_entry_id: "",
  _original_shares: "",
  _original_market_value: "",
  _share_change: "",
  _share_change_error: "",
  _before_trade: "",
})

interface BeforeTrade {
  initial: string
  average: string
  market: string
  last: string
  // the invested amount the trade filled in
  filled: string
}

const parseBeforeTrade = (value: string): BeforeTrade | null => {
  if (!value) return null
  try {
    return JSON.parse(value) as BeforeTrade
  } catch {
    return null
  }
}

const parseLots = (value: string): LotDraft[] | null => {
  if (!value) return null
  try {
    const parsed = JSON.parse(value)
    return Array.isArray(parsed) ? parsed : null
  } catch {
    return null
  }
}

/** Whether the purchases typed in set the shares, invested amount and average
 * price, which then only show what the purchases add up to. */
export function lotsDriveTotals(form: HoldingTransactionFields): boolean {
  return (
    Boolean(parseLots(form._purchase_lots)?.length) &&
    form._lots_drive_totals !== "0"
  )
}

// a field that shows a value worked out elsewhere
export const DERIVED_INPUT_CLASS =
  "cursor-default bg-muted/60 text-muted-foreground focus-visible:ring-0 focus-visible:ring-offset-0"

const parseShareChange = (value: string): ShareChangePayload | null => {
  if (!value) return null
  try {
    return JSON.parse(value) as ShareChangePayload
  } catch {
    return null
  }
}

/** The form fields of a draft, restoring its pending transaction choices. */
export function holdingFormFromDraft(draft: {
  originalId?: string
  shares?: number
  market_value?: number | null
  _tx_options?: ManualEntryTxOptions
}): ReturnType<typeof holdingFormDefaults> {
  const fields = holdingFormDefaults()
  const options = draft._tx_options
  if (draft.originalId) {
    fields._original_entry_id = draft.originalId
    fields._original_shares = String(
      (draft as { _original_shares?: number })._original_shares ??
        draft.shares ??
        "",
    )
    fields._original_market_value = String(
      (draft as { _original_market_value?: number | null })
        ._original_market_value ??
        draft.market_value ??
        "",
    )
    if (options?.share_change) {
      fields._share_change = JSON.stringify(options.share_change)
      fields._before_trade =
        (draft as { _before_trade?: string })._before_trade ?? ""
    }
    return fields
  }
  const purchases = options?.purchases ?? []
  if (
    purchases.length === 1 &&
    purchases[0].shares === draft.shares &&
    !purchases[0].received
  ) {
    fields._purchase_date = purchases[0].date
  } else if (purchases.length > 0) {
    fields._purchase_lots = JSON.stringify(
      purchases.map(purchase =>
        emptyLot({
          date: purchase.date,
          shares: String(purchase.shares),
          price: String(purchase.price),
          fees: purchase.fees ? String(purchase.fees) : "",
          ...(purchase.received ? { received: true } : {}),
        }),
      ),
    )
    // purchases that were not the whole position do not become it now
    const bought = purchases.reduce((sum, purchase) => sum + purchase.shares, 0)
    if (draft.shares != null && Math.abs(bought - draft.shares) > 1e-9) {
      fields._lots_drive_totals = "0"
    }
  }
  return fields
}

/** The transaction choices of the entry the form describes. */
export function holdingTxOptions(
  form: HoldingTransactionFields,
  entry: { shares: number; average_buy_price?: number | null },
): ManualEntryTxOptions | undefined {
  if (form._original_entry_id) {
    const original = parseNumberInput(form._original_shares)
    if (original == null || entry.shares === original) return undefined
    const change = parseShareChange(form._share_change)
    return { share_change: change ?? { kind: "CORRECTION" } }
  }
  const lots = parseLots(form._purchase_lots)
  if (lots) {
    const purchases = lotsToPurchases(lots)
    return purchases && purchases.length > 0 ? { purchases } : undefined
  }
  if (form._purchase_date && entry.average_buy_price != null) {
    // an amount invested typed is what was paid, kept as it is
    const invested =
      form._last_investment_field === "initial"
        ? parseNumberInput(form.initial_investment)
        : null
    return {
      purchases: [
        {
          date: form._purchase_date,
          shares: entry.shares,
          price: roundPrice(entry.average_buy_price, 6),
          ...(invested != null && invested >= 0 ? { amount: invested } : {}),
        },
      ],
    }
  }
  return undefined
}

/** Problems with the transactions the form would record, by field. */
export function validateHoldingTransactions(
  form: HoldingTransactionFields,
  t: (path: string) => string,
  productType: HoldingProductType = ProductType.STOCK_ETF,
  symbol?: string,
): Partial<Record<"shares" | "_purchase_lots", string>> {
  const errors: Partial<Record<"shares" | "_purchase_lots", string>> = {}
  if (form._original_entry_id) {
    if (form._share_change_error) errors.shares = form._share_change_error
    return errors
  }
  const lots = parseLots(form._purchase_lots)
  if (!lots) return errors
  const purchases = lotsToPurchases(lots)
  if (!purchases) {
    errors._purchase_lots = t(
      "management.manualPositions.holdings.purchases.invalidLot",
    )
    return errors
  }
  const shares = parseNumberInput(form.shares)
  if (
    shares != null &&
    purchaseTotals(purchases, null, productType).shares > shares + 1e-9
  ) {
    const words = (kind: string) => ({
      label: "",
      one: t(`management.manualPositions.holdings.units.${kind}.one`),
      other: t(`management.manualPositions.holdings.units.${kind}.other`),
    })
    errors._purchase_lots = withUnits(
      t("management.manualPositions.holdings.purchases.exceeds"),
      unitWords(
        {
          stock: words("stock"),
          fund: words("fund"),
          crypto: words("crypto"),
        },
        productType,
        symbol,
      ),
    )
  }
  return errors
}

interface HoldingFormTransactionsProps<Form extends HoldingForm> {
  form: Form
  updateField: (field: keyof Form, value: string) => void
  errors: Partial<Record<keyof Form, string>>
  productType: HoldingProductType
  trackingActive: boolean
  // what a coin is counted by
  symbol?: string
  // the asset, to suggest the close of a trade day
  instrument?: PriceInstrument | null
}

export function HoldingFormTransactions<Form extends HoldingForm>(
  props: HoldingFormTransactionsProps<Form>,
) {
  if (props.form._original_entry_id) {
    return <HoldingShareChange {...props} />
  }
  return <HoldingPurchases {...props} />
}

function HoldingPurchases<Form extends HoldingForm>({
  form,
  updateField,
  errors,
  productType,
  symbol,
  instrument,
}: HoldingFormTransactionsProps<Form>) {
  const { t, locale } = useI18n()
  const pt = t.management.manualPositions.holdings.purchases
  const words = unitWords(
    t.management.manualPositions.holdings.units,
    productType,
    symbol,
  )
  const set = (field: keyof HoldingTransactionFields, value: string) =>
    updateField(field as keyof Form, value)
  const lots = parseLots(form._purchase_lots)
  const purchases = lots ? lotsToPurchases(lots) : null
  const totals = purchases
    ? purchaseTotals(purchases, form.currency, productType)
    : null
  const drives = form._lots_drive_totals !== "0"
  const today = localDay()
  const formatAmount = (value: number | null | undefined) =>
    form.currency
      ? formatCurrency(value ?? 0, locale, form.currency)
      : (value ?? 0).toLocaleString(locale, { maximumFractionDigits: 2 })
  const formatShares = (value: number) =>
    formatQuantity(value, locale, productType)

  // while the purchases set the totals, the position follows them
  useEffect(() => {
    if (!lots || !drives || !totals || totals.shares <= 0) return
    const shares = quantityInput(totals.shares, productType)
    const invested = formatNumberInput(totals.invested, {
      maximumFractionDigits: 4,
    })
    const average = priceInput(totals.average)
    if (form.shares !== shares) set("shares", shares)
    if (form.initial_investment !== invested) {
      set("initial_investment", invested)
      set("_last_investment_field", "initial")
    }
    if (form.average_buy_price !== average) set("average_buy_price", average)
  }, [form._purchase_lots, drives])

  const setLots = (next: LotDraft[]) =>
    set("_purchase_lots", next.length > 0 ? JSON.stringify(next) : "")

  // one purchase day: its close stands in for a price nobody typed
  const suggested = useSuggestedPrice(
    lots ? null : instrument,
    lots ? null : form._purchase_date,
  )
  const investedAmount = parseNumberInput(form.initial_investment)
  const byAmount =
    form._last_investment_field === "initial" &&
    investedAmount != null &&
    investedAmount > 0
  const typedShares = parseNumberInput(form.shares)
  const effectivePrice =
    byAmount && typedShares != null && typedShares > 0
      ? roundPrice(investedAmount / typedShares, 6)
      : parseNumberInput(form.average_buy_price)
  const takeClose = (value: number) => {
    const price = priceInput(value)
    set("average_buy_price", price)
    set("_last_investment_field", "average")
    set("_suggested_price", price)
  }
  useEffect(() => {
    if (lots) return
    const autoPrice =
      form._suggested_price !== "" &&
      form.average_buy_price === form._suggested_price
    const autoShares =
      form._suggested_shares !== "" && form.shares === form._suggested_shares
    const suggestion = suggested.suggestion
    // bought today: the price the form knows for today, if any
    const known =
      form._purchase_date && form._purchase_date >= localDay()
        ? (instrument?.currentPrice ?? null)
        : suggestion && suggestion.date === form._purchase_date
          ? suggestedValue(suggestion)
          : null
    if (known == null) {
      // a day without a close, or not known yet, takes back what another
      // day's close filled in: it would be recorded with the wrong price
      if (autoPrice) set("average_buy_price", "")
      if (autoShares) set("shares", "")
      if (autoPrice || autoShares) {
        set("_suggested_price", "")
        set("_suggested_shares", "")
      }
      return
    }
    const price = priceInput(known)
    if (byAmount) {
      // an amount invested buys the shares the close gives
      if (form.shares.trim() !== "" && !autoShares) return
      const shares = quantityInput(investedAmount / known, productType)
      set("shares", shares)
      set("_suggested_shares", shares)
      set("average_buy_price", price)
      set("_suggested_price", price)
      return
    }
    if (form.average_buy_price.trim() !== "" && !autoPrice) return
    if (form.average_buy_price !== price) takeClose(known)
    else set("_suggested_price", price)
  }, [
    lots === null,
    form._purchase_date,
    suggested.suggestion,
    suggested.loading,
    instrument?.currentPrice,
  ])

  if (!lots) {
    return (
      <div className="space-y-2" data-testid="holding-purchases">
        <Label htmlFor="holding-purchase-date">{pt.date}</Label>
        <div className="flex flex-wrap items-center gap-2">
          <div className="min-w-[11rem] flex-1">
            <DatePicker
              id="holding-purchase-date"
              value={form._purchase_date}
              onChange={value => set("_purchase_date", value)}
            />
          </div>
          {form._purchase_date !== today && (
            <button
              type="button"
              className="rounded-md border px-3 py-2 text-sm font-medium hover:bg-accent"
              onClick={() => set("_purchase_date", today)}
              data-testid="holding-purchase-today"
            >
              {pt.today}
            </button>
          )}
          {form._purchase_date && (
            <button
              type="button"
              className="text-xs text-muted-foreground hover:underline"
              onClick={() => set("_purchase_date", "")}
            >
              {pt.clear}
            </button>
          )}
        </div>
        <p
          className="text-xs text-muted-foreground"
          data-testid="holding-purchase-hint"
        >
          {!form._purchase_date
            ? pt.noDateHint
            : effectivePrice == null && !suggested.loading
              ? pt.noPriceHint
              : pt.oneDateHint}
        </p>
        <PriceSuggestionHint
          state={suggested}
          price={effectivePrice}
          currency={form.currency}
          onUse={takeClose}
          testId="holding-purchase-price-suggestion"
        />
        <button
          type="button"
          className="text-sm font-medium text-primary hover:underline"
          data-testid="holding-add-purchase"
          onClick={() => {
            set("_lots_drive_totals", "1")
            setLots([
              emptyLot({
                date: form._purchase_date || today,
                shares: form.shares,
                price: form.average_buy_price,
                // a close filled in keeps following the day
                suggested:
                  form._suggested_price !== "" &&
                  form.average_buy_price === form._suggested_price
                    ? form._suggested_price
                    : "",
              }),
              emptyLot(),
            ])
            set("_purchase_date", "")
          }}
        >
          + {pt.addAnother}
        </button>
        {productType === ProductType.CRYPTO && (
          <button
            type="button"
            className="ml-4 text-sm font-medium text-primary hover:underline"
            data-testid="holding-received"
            onClick={() => {
              set("_lots_drive_totals", "1")
              setLots([
                emptyLot({
                  date: form._purchase_date || today,
                  shares: form.shares,
                  received: true,
                }),
              ])
              set("_purchase_date", "")
            }}
          >
            {pt.received}
          </button>
        )}
      </div>
    )
  }

  const heldShares = parseNumberInput(form.shares)
  const invested = parseNumberInput(form.initial_investment)
  return (
    <div className="space-y-3" data-testid="holding-purchases">
      <Label>{pt.title}</Label>
      <PurchaseLotsEditor
        lots={lots}
        onChange={setLots}
        currency={form.currency}
        productType={productType}
        idPrefix="holding-purchase"
        sharesLabel={words.label}
        instrument={instrument}
        bleed
      />
      <button
        type="button"
        className="text-sm font-medium text-primary hover:underline"
        data-testid="holding-add-purchase"
        onClick={() => setLots([...lots, emptyLot()])}
      >
        + {pt.addAnother}
      </button>
      {errors._purchase_lots && (
        <p className="text-xs text-red-600 dark:text-red-400">
          {errors._purchase_lots}
        </p>
      )}
      {totals && totals.shares > 0 && (
        <div
          className="space-y-1 rounded-md bg-muted/50 px-3 py-2 text-sm"
          data-testid="holding-purchase-totals"
        >
          <Sensitive>
            <p>
              {withUnits(pt.totals, words)
                .replace("{shares}", formatShares(totals.shares))
                .replace("{invested}", formatAmount(totals.invested))
                .replace(
                  "{price}",
                  formatUnitPrice(totals.average ?? 0, locale, form.currency),
                )}
            </p>
          </Sensitive>
          {drives ? (
            <button
              type="button"
              className="text-xs font-medium text-primary hover:underline"
              onClick={() => set("_lots_drive_totals", "0")}
              data-testid="holding-hold-more"
            >
              {withUnits(pt.holdMore, words)}
            </button>
          ) : heldShares != null && totals.shares < heldShares ? (
            <p
              className="text-xs text-muted-foreground"
              data-testid="holding-purchase-explained"
            >
              {withUnits(pt.explained, words)
                .replace("{explained}", formatShares(totals.shares))
                .replace("{shares}", formatShares(heldShares))}
              . {pt.unexplainedHint}
            </p>
          ) : heldShares != null &&
            Math.abs(totals.shares - heldShares) < 1e-9 &&
            invested != null &&
            Math.abs(totals.invested - invested) > 0.01 ? (
            <p className="text-xs text-amber-600 dark:text-amber-400">
              {pt.costDiffers
                .replace("{purchases}", formatAmount(totals.invested))
                .replace("{invested}", formatAmount(invested))}
            </p>
          ) : null}
        </div>
      )}
    </div>
  )
}

function HoldingShareChange<Form extends HoldingForm>({
  form,
  updateField,
  productType,
  trackingActive,
  symbol: coinSymbol,
  instrument,
}: HoldingFormTransactionsProps<Form>) {
  const { t, locale } = useI18n()
  const ht = t.management.manualPositions.holdings
  const sc = ht.shareChange
  const words = unitWords(ht.units, productType, coinSymbol)
  const set = (field: keyof HoldingTransactionFields, value: string) =>
    updateField(field as keyof Form, value)
  const original = parseNumberInput(form._original_shares)
  const current = parseNumberInput(form.shares)
  const delta =
    original != null && current != null && current > 0
      ? roundQuantity(current - original, productType)
      : 0
  const originalValue = parseNumberInput(form._original_market_value)
  const quoted = instrument?.currentPrice
  const unitPrice =
    original && originalValue
      ? roundPrice(originalValue / original, 6)
      : quoted == null
        ? null
        : roundPrice(quoted)
  const stored = parseShareChange(form._share_change)
  const change: ShareChangePayload = stored ?? {
    kind: "TRADE",
    date: localDay(),
    price: unitPrice ?? undefined,
  }
  const symbol = form.currency ? getCurrencySymbol(form.currency) : undefined
  const formatAmount = (value: number | null | undefined) =>
    form.currency
      ? formatCurrency(value ?? 0, locale, form.currency)
      : (value ?? 0).toLocaleString(locale, { maximumFractionDigits: 2 })
  const formatShares = (value: number) =>
    formatQuantity(value, locale, productType)
  const [showFees, setShowFees] = useState(false)

  // a new count starts as a trade today at the current price, with no typing
  useEffect(() => {
    if (delta === 0) {
      if (form._share_change) set("_share_change", "")
      if (form._share_change_error) set("_share_change_error", "")
    } else if (!stored) {
      set("_share_change", JSON.stringify(change))
    }
  }, [delta === 0])

  const update = (changes: Partial<ShareChangePayload>) =>
    set("_share_change", JSON.stringify({ ...change, ...changes }))

  // nothing is received when there is less than before
  useEffect(() => {
    if (delta < 0 && stored?.kind === "REWARD") update({ kind: "TRADE" })
  }, [delta < 0])

  // the close of the trade day stands in for a price nobody typed
  const receiving = delta > 0 && change.kind === "REWARD"
  const trading = (delta !== 0 && change.kind === "TRADE") || receiving
  const suggested = useSuggestedPrice(
    trading ? instrument : null,
    trading ? change.date : null,
  )
  const [filledPrice, setFilledPrice] = useState<number | null>(unitPrice)
  const fillPrice = (value: number) => {
    update({ price: value })
    setFilledPrice(value)
  }
  useEffect(() => {
    if (!trading || !change.date) return
    const next = nextAutoPrice({
      price: change.price ?? null,
      filled: filledPrice,
      date: change.date,
      todayPrice: unitPrice,
      suggestion: suggested.suggestion,
    })
    if (next != null) fillPrice(next)
  }, [trading, change.date, suggested.suggestion])

  const request = useMemo<TradeManualPositionRequest | null>(() => {
    if (
      !trading ||
      !change.date ||
      (change.price == null && !receiving) ||
      !form.entity_id
    )
      return null
    return {
      entity_id: form.entity_id,
      product_type: productType,
      entry_id: form._original_entry_id,
      kind: receiving ? "REWARD" : delta > 0 ? "BUY" : "SELL",
      date: change.date,
      shares: Math.abs(delta),
      price: change.price ?? 0,
      fees: receiving ? 0 : (change.fees ?? 0),
    }
  }, [
    delta,
    trading,
    receiving,
    change.date,
    change.price,
    change.fees,
    form.entity_id,
    form._original_entry_id,
    productType,
  ])
  const preview = useTradePreview(request)
  // the price of another day, until the close of this one is known
  const priceIsStale =
    trading && suggested.loading && samePrice(change.price ?? null, filledPrice)
  const invalid = priceIsStale
    ? ht.price.lookingUp
    : preview.invalid
      ? invalidTradeMessage(
          preview.invalid,
          ht.errors as Record<string, string>,
          locale,
          formatShares,
          words,
        )
      : trading && !receiving && change.price == null && !suggested.loading
        ? sc.needsPrice
        : ""

  useEffect(() => {
    if (form._share_change_error !== invalid)
      set("_share_change_error", invalid)
  }, [invalid])

  // what the trade leaves is what the holding will say
  const result = request ? preview.result : null
  useEffect(() => {
    if (!result) return
    const invested = formatNumberInput(result.initial_investment, {
      maximumFractionDigits: 4,
    })
    const before = parseBeforeTrade(form._before_trade) ?? {
      initial: form.initial_investment,
      average: form.average_buy_price,
      market: form.market_value,
      last: form._last_investment_field,
    }
    set("_before_trade", JSON.stringify({ ...before, filled: invested }))
    set("initial_investment", invested)
    set("_last_investment_field", "initial")
    if (result.average_buy_price != null) {
      set("average_buy_price", priceInput(result.average_buy_price))
    }
    if (!trackingActive) {
      set(
        "market_value",
        formatNumberInput(result.market_value, { maximumFractionDigits: 4 }),
      )
    }
  }, [result])

  // without the trade, what it filled in goes back to what it was
  useEffect(() => {
    const before = parseBeforeTrade(form._before_trade)
    if (trading || !before) return
    set("_before_trade", "")
    // unless it was typed over
    if (form.initial_investment !== before.filled) return
    set("initial_investment", before.initial)
    set("average_buy_price", before.average)
    set(
      "_last_investment_field",
      // a correction only changes the count, not what was paid
      delta !== 0 && before.initial ? "initial" : before.last,
    )
    if (delta === 0 && !trackingActive) set("market_value", before.market)
  }, [trading])

  if (delta === 0) return null

  const option = (kind: ShareChangeKind, label: string) => (
    <button
      type="button"
      onClick={() => update({ kind })}
      aria-pressed={change.kind === kind}
      data-testid={`holding-share-change-${kind.toLowerCase()}`}
      className={cn(
        "flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
        change.kind === kind
          ? "bg-background text-foreground shadow-sm"
          : "text-muted-foreground hover:text-foreground",
      )}
    >
      {label}
    </button>
  )

  return (
    <div
      className="space-y-3 rounded-md border border-border bg-muted/30 p-3"
      data-testid="holding-share-change"
    >
      <p className="text-sm font-medium">
        {withUnits(
          change.kind !== "TRADE"
            ? `${delta > 0 ? "+" : "−"}{shares} {units}`
            : delta > 0
              ? sc.increase
              : sc.decrease,
          words,
        ).replace("{shares}", formatShares(Math.abs(delta)))}
      </p>
      <div className="flex gap-1 rounded-lg bg-muted p-1">
        {option("TRADE", sc.trade)}
        {productType === ProductType.CRYPTO &&
          delta > 0 &&
          option("REWARD", sc.reward)}
        {option("CORRECTION", sc.correction)}
      </div>
      {trading && (
        <div className="space-y-2">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="holding-share-change-date" className="text-xs">
                {ht.trade.date}
              </Label>
              <DatePicker
                id="holding-share-change-date"
                value={change.date ?? ""}
                onChange={value => update({ date: value })}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="holding-share-change-price" className="text-xs">
                {withUnits(
                  receiving ? ht.trade.rewardPrice : ht.trade.price,
                  words,
                )}
              </Label>
              <DecimalInput
                id="holding-share-change-price"
                data-testid="holding-share-change-price"
                value={change.price ?? null}
                prefix={symbol}
                onValueChange={value => update({ price: value ?? undefined })}
              />
              <PriceSuggestionHint
                state={suggested}
                price={change.price ?? null}
                currency={form.currency}
                onUse={fillPrice}
                testId="holding-share-change-price-suggestion"
              />
            </div>
          </div>
          {receiving ? null : showFees || change.fees ? (
            <div className="flex items-center gap-2">
              <Label
                htmlFor="holding-share-change-fees"
                className="shrink-0 text-xs text-muted-foreground"
              >
                {ht.trade.fees}
              </Label>
              <div className="w-32">
                <DecimalInput
                  id="holding-share-change-fees"
                  data-testid="holding-share-change-fees"
                  className="h-8 text-xs"
                  value={change.fees ?? null}
                  prefix={symbol}
                  onValueChange={value => update({ fees: value ?? undefined })}
                />
              </div>
            </div>
          ) : (
            <button
              type="button"
              className="text-xs font-medium text-primary hover:underline"
              onClick={() => setShowFees(true)}
              data-testid="holding-share-change-add-fees"
            >
              + {ht.trade.addFees}
            </button>
          )}
          <p
            className={cn(
              "text-xs",
              invalid && !priceIsStale
                ? "text-red-600 dark:text-red-400"
                : "text-muted-foreground",
            )}
            data-testid="holding-share-change-result"
          >
            {invalid ||
              (receiving
                ? sc.rewardHint
                : !result
                  ? ht.trade.working
                  : result.initial_investment == null
                    ? withUnits(
                        delta > 0 ? ht.trade.holdNoCost : ht.trade.sellNoCost,
                        words,
                      )
                        .replace("{shares}", formatShares(result.shares))
                        .replace("{proceeds}", formatAmount(result.proceeds))
                    : delta > 0
                      ? sc.buyResult
                          .replace(
                            "{invested}",
                            formatAmount(result.initial_investment),
                          )
                          .replace(
                            "{price}",
                            formatUnitPrice(
                              result.average_buy_price ?? 0,
                              locale,
                              form.currency,
                            ),
                          )
                      : sc.sellResult
                          .replace("{gain}", formatAmount(result.realized_gain))
                          .replace(
                            "{invested}",
                            formatAmount(result.initial_investment),
                          ))}
          </p>
        </div>
      )}
      {change.kind === "CORRECTION" && (
        <p className="text-xs text-muted-foreground">{sc.correctionHint}</p>
      )}
    </div>
  )
}
