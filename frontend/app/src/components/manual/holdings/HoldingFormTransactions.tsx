import { useEffect, useMemo } from "react"

import { useI18n } from "@/i18n"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatCurrency } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import type {
  HoldingProductType,
  ManualEntryTxOptions,
  ShareChangePayload,
  TradeManualPositionRequest,
} from "@/types/position"
import { formatNumberInput, parseNumberInput } from "@/utils/manualData"
import { localDay } from "../depositDates"
import type { ManualPositionFormBase } from "../manualPositionTypes"
import { invalidTradeMessage, roundTo, useTradePreview } from "./holdingUtils"
import {
  PurchaseLotsEditor,
  emptyLot,
  lotsToPurchases,
  purchaseTotals,
  type LotDraft,
} from "./PurchaseLotsEditor"

/** Fields the stock and fund forms keep for their transactions. */
export interface HoldingTransactionFields {
  shares: string
  average_buy_price: string
  initial_investment: string
  market_value: string
  currency: string
  _last_investment_field: string
  // a new holding bought on one day
  _purchase_date: string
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
  _purchase_lots: "",
  _lots_drive_totals: "1",
  _original_entry_id: "",
  _original_shares: "",
  _original_market_value: "",
  _share_change: "",
  _share_change_error: "",
})

const parseLots = (value: string): LotDraft[] | null => {
  if (!value) return null
  try {
    const parsed = JSON.parse(value)
    return Array.isArray(parsed) ? parsed : null
  } catch {
    return null
  }
}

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
    }
    return fields
  }
  const purchases = options?.purchases ?? []
  if (purchases.length === 1 && purchases[0].shares === draft.shares) {
    fields._purchase_date = purchases[0].date
  } else if (purchases.length > 0) {
    fields._purchase_lots = JSON.stringify(
      purchases.map(purchase =>
        emptyLot({
          date: purchase.date,
          shares: String(purchase.shares),
          price: String(purchase.price),
          fees: purchase.fees ? String(purchase.fees) : "",
        }),
      ),
    )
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
    return {
      purchases: [
        {
          date: form._purchase_date,
          shares: entry.shares,
          price: roundTo(entry.average_buy_price, 6),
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
  if (shares != null && purchaseTotals(purchases).shares > shares + 1e-9) {
    errors._purchase_lots = t(
      "management.manualPositions.holdings.purchases.exceeds",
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
}: HoldingFormTransactionsProps<Form>) {
  const { t, locale } = useI18n()
  const pt = t.management.manualPositions.holdings.purchases
  const set = (field: keyof HoldingTransactionFields, value: string) =>
    updateField(field as keyof Form, value)
  const lots = parseLots(form._purchase_lots)
  const purchases = lots ? lotsToPurchases(lots) : null
  const totals = purchases ? purchaseTotals(purchases) : null
  const drives = form._lots_drive_totals !== "0"
  const today = localDay()
  const formatAmount = (value: number | null | undefined) =>
    form.currency
      ? formatCurrency(value ?? 0, locale, form.currency)
      : (value ?? 0).toLocaleString(locale, { maximumFractionDigits: 2 })
  const formatShares = (value: number) =>
    value.toLocaleString(locale, { maximumFractionDigits: 6 })

  // while the purchases set the totals, the position follows them
  useEffect(() => {
    if (!lots || !drives || !totals || totals.shares <= 0) return
    const shares = formatNumberInput(totals.shares, {
      maximumFractionDigits: 6,
    })
    const invested = formatNumberInput(totals.invested, {
      maximumFractionDigits: 4,
    })
    const average = formatNumberInput(totals.average, {
      maximumFractionDigits: 4,
    })
    if (form.shares !== shares) set("shares", shares)
    if (form.initial_investment !== invested) {
      set("initial_investment", invested)
      set("_last_investment_field", "initial")
    }
    if (form.average_buy_price !== average) set("average_buy_price", average)
  }, [form._purchase_lots, drives])

  const setLots = (next: LotDraft[]) =>
    set("_purchase_lots", next.length > 0 ? JSON.stringify(next) : "")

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
          {form._purchase_date ? pt.oneDateHint : pt.noDateHint}
        </p>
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
              }),
              emptyLot(),
            ])
            set("_purchase_date", "")
          }}
        >
          + {pt.addAnother}
        </button>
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
        idPrefix="holding-purchase"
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
              {pt.totals
                .replace("{shares}", formatShares(totals.shares))
                .replace("{invested}", formatAmount(totals.invested))
                .replace("{price}", formatAmount(totals.average))}
            </p>
          </Sensitive>
          {drives ? (
            <button
              type="button"
              className="text-xs font-medium text-primary hover:underline"
              onClick={() => set("_lots_drive_totals", "0")}
              data-testid="holding-hold-more"
            >
              {pt.holdMore}
            </button>
          ) : heldShares != null && totals.shares < heldShares ? (
            <p
              className="text-xs text-muted-foreground"
              data-testid="holding-purchase-explained"
            >
              {pt.explained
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
}: HoldingFormTransactionsProps<Form>) {
  const { t, locale } = useI18n()
  const ht = t.management.manualPositions.holdings
  const sc = ht.shareChange
  const set = (field: keyof HoldingTransactionFields, value: string) =>
    updateField(field as keyof Form, value)
  const original = parseNumberInput(form._original_shares)
  const current = parseNumberInput(form.shares)
  const delta =
    original != null && current != null && current > 0
      ? roundTo(current - original, 6)
      : 0
  const originalValue = parseNumberInput(form._original_market_value)
  const unitPrice =
    original && originalValue ? roundTo(originalValue / original, 6) : null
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
    value.toLocaleString(locale, { maximumFractionDigits: 6 })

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

  const request = useMemo<TradeManualPositionRequest | null>(() => {
    if (
      delta === 0 ||
      change.kind !== "TRADE" ||
      !change.date ||
      change.price == null ||
      !form.entity_id
    )
      return null
    return {
      entity_id: form.entity_id,
      product_type: productType,
      entry_id: form._original_entry_id,
      kind: delta > 0 ? "BUY" : "SELL",
      date: change.date,
      shares: Math.abs(delta),
      price: change.price,
      fees: change.fees ?? 0,
    }
  }, [
    delta,
    change.kind,
    change.date,
    change.price,
    change.fees,
    form.entity_id,
    form._original_entry_id,
    productType,
  ])
  const preview = useTradePreview(request)
  const invalid = preview.invalid
    ? invalidTradeMessage(
        preview.invalid,
        ht.errors as Record<string, string>,
        locale,
        formatShares,
      )
    : ""

  useEffect(() => {
    if (form._share_change_error !== invalid)
      set("_share_change_error", invalid)
  }, [invalid])

  // what the trade leaves is what the holding will say
  const result = request ? preview.result : null
  useEffect(() => {
    if (!result) return
    set(
      "initial_investment",
      formatNumberInput(result.initial_investment, {
        maximumFractionDigits: 4,
      }),
    )
    set("_last_investment_field", "initial")
    if (result.average_buy_price != null) {
      set(
        "average_buy_price",
        formatNumberInput(result.average_buy_price, {
          maximumFractionDigits: 4,
        }),
      )
    }
    if (!trackingActive) {
      set(
        "market_value",
        formatNumberInput(result.market_value, { maximumFractionDigits: 4 }),
      )
    }
  }, [result])

  if (delta === 0) return null

  const option = (kind: "TRADE" | "CORRECTION", label: React.ReactNode) => (
    <label className="flex cursor-pointer items-start gap-2 text-sm">
      <input
        type="radio"
        className="mt-1"
        name="holding-share-change"
        checked={change.kind === kind}
        onChange={() => update({ kind })}
        data-testid={`holding-share-change-${kind.toLowerCase()}`}
      />
      <span>{label}</span>
    </label>
  )

  return (
    <div
      className="space-y-3 rounded-md border border-border bg-muted/30 p-3"
      data-testid="holding-share-change"
    >
      {option(
        "TRADE",
        <span className="font-medium">
          {(delta > 0 ? sc.increase : sc.decrease).replace(
            "{shares}",
            formatShares(Math.abs(delta)),
          )}
        </span>,
      )}
      {change.kind === "TRADE" && (
        <div className="space-y-2 pl-6">
          <div className="grid grid-cols-2 gap-2">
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
                {ht.trade.price}
              </Label>
              <DecimalInput
                id="holding-share-change-price"
                data-testid="holding-share-change-price"
                value={change.price ?? null}
                prefix={symbol}
                onValueChange={value => update({ price: value ?? undefined })}
              />
            </div>
          </div>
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
                className="h-8 text-xs"
                value={change.fees ?? null}
                prefix={symbol}
                onValueChange={value => update({ fees: value ?? undefined })}
              />
            </div>
          </div>
          <p
            className={cn(
              "text-xs",
              invalid
                ? "text-red-600 dark:text-red-400"
                : "text-muted-foreground",
            )}
            data-testid="holding-share-change-result"
          >
            {invalid ||
              (!result
                ? ht.trade.working
                : delta > 0
                  ? sc.buyResult
                      .replace(
                        "{invested}",
                        formatAmount(result.initial_investment),
                      )
                      .replace(
                        "{price}",
                        formatAmount(result.average_buy_price),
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
      {option("CORRECTION", sc.correction)}
      {change.kind === "CORRECTION" && (
        <p className="pl-6 text-xs text-muted-foreground">
          {sc.correctionHint}
        </p>
      )}
    </div>
  )
}
