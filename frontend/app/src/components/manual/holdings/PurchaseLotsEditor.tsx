import { useEffect, useState } from "react"
import { Trash2 } from "lucide-react"

import { useI18n } from "@/i18n"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { cn, getCurrencySymbol } from "@/lib/utils"
import {
  ProductType,
  type HoldingProductType,
  type ManualPurchasePayload,
} from "@/types/position"
import { generateLocalId, parseNumberInput } from "@/utils/manualData"
import { localDay } from "../depositDates"
import {
  priceInput,
  quantityInput,
  roundMoney,
  roundPrice,
  roundQuantity,
} from "./holdingUtils"
import {
  PriceSuggestionHint,
  suggestedValue,
  useSuggestedPrices,
  type PriceInstrument,
  type SuggestedPrice,
} from "./priceSuggestion"

/** A purchase being typed: plain strings, like the rest of the form. */
export interface LotDraft {
  key: string
  date: string
  shares: string
  price: string
  fees: string
  // the price filled in from the close of the day, while it still shows
  suggested?: string
  // an amount typed instead of shares, which the shares then follow
  amount?: string
  // received without paying for it (coins only)
  received?: boolean
}

export const emptyLot = (overrides: Partial<LotDraft> = {}): LotDraft => ({
  key: generateLocalId(),
  date: "",
  shares: "",
  price: "",
  fees: "",
  ...overrides,
})

const isBlank = (lot: LotDraft) =>
  !lot.date && !lot.shares.trim() && !lot.price.trim() && !lot.fees.trim()

/** The purchases the lots describe, or null while any of them is incomplete.
 * Untouched rows are ignored. */
export function lotsToPurchases(
  lots: LotDraft[],
): ManualPurchasePayload[] | null {
  const purchases: ManualPurchasePayload[] = []
  for (const lot of lots) {
    if (isBlank(lot)) continue
    const shares = parseNumberInput(lot.shares)
    const price = parseNumberInput(lot.price)
    if (lot.received) {
      // nothing was paid: its price only tells what it was worth, if known
      if (!lot.date || shares == null || shares <= 0) return null
      if (price != null && price < 0) return null
      purchases.push({
        date: lot.date,
        shares,
        price: price ?? 0,
        received: true,
      })
      continue
    }
    const fees = parseNumberInput(lot.fees) ?? 0
    if (
      !lot.date ||
      shares == null ||
      shares <= 0 ||
      price == null ||
      price < 0
    )
      return null
    if (fees < 0) return null
    const amount = parseNumberInput(lot.amount ?? "")
    purchases.push({
      date: lot.date,
      shares,
      price,
      ...(fees > 0 ? { fees } : {}),
      // an amount typed is what was paid, kept as it is
      ...(amount != null && amount >= 0 ? { amount } : {}),
    })
  }
  return purchases
}

export interface PurchaseTotals {
  shares: number
  invested: number
  average: number | null
}

export function purchaseTotals(
  purchases: ManualPurchasePayload[],
  currency?: string | null,
  productType: HoldingProductType = ProductType.STOCK_ETF,
): PurchaseTotals {
  const shares = purchases.reduce((sum, p) => sum + p.shares, 0)
  // each purchase costs what the backend records for it
  const invested = roundMoney(
    purchases.reduce(
      (sum, p) =>
        p.received
          ? sum
          : sum +
            (p.amount ?? roundMoney(p.shares * p.price, currency)) +
            (p.fees ?? 0),
      0,
    ),
    currency,
  )
  return {
    shares: roundQuantity(shares, productType),
    invested,
    average: shares > 0 ? roundPrice(invested / shares, 6) : null,
  }
}

interface PurchaseLotsEditorProps {
  lots: LotDraft[]
  onChange: (lots: LotDraft[]) => void
  currency: string
  productType: HoldingProductType
  idPrefix: string
  // a message under a lot, by its key
  lotErrors?: Record<string, string>
  // what the shares of this asset are called
  sharesLabel?: string
  // the asset, to suggest the close of each purchase day
  instrument?: PriceInstrument | null
  // on phones, rows span the padding of the card around them
  bleed?: boolean
}

const NO_PRICE: SuggestedPrice = { suggestion: null, loading: false }

/** The lot with a new price, and the shares an amount typed buys at it. */
function withPrice(
  lot: LotDraft,
  price: string,
  productType: HoldingProductType,
): LotDraft {
  const amount = parseNumberInput(lot.amount ?? "")
  const value = parseNumberInput(price)
  return {
    ...lot,
    price,
    ...(amount != null && value != null && value > 0
      ? {
          shares: quantityInput(amount / value, productType),
        }
      : {}),
  }
}

/** The lots with the close of their day as the price nobody typed, and
 * today's price, when known, for those bought today. */
function withSuggestedPrices(
  lots: LotDraft[],
  prices: Record<string, SuggestedPrice>,
  currentPrice: number | null,
  productType: HoldingProductType,
): LotDraft[] | null {
  let changed = false
  const today = localDay()
  const next = lots.map(lot => {
    const filled = Boolean(lot.suggested) && lot.price === lot.suggested
    if (!lot.date || (lot.price.trim() !== "" && !filled)) return lot
    const state = prices[lot.date] ?? NO_PRICE
    const known = state.loading
      ? null
      : lot.date >= today
        ? currentPrice
        : state.suggestion
          ? suggestedValue(state.suggestion)
          : null
    if (known == null) {
      // a day without a close, or not known yet, takes back what another
      // day's close filled in: it would be recorded with the wrong price
      if (!filled) return lot
      changed = true
      return { ...lot, price: "", suggested: "" }
    }
    const value = priceInput(known)
    if (lot.price === value && lot.suggested === value) return lot
    changed = true
    return withPrice({ ...lot, suggested: value }, value, productType)
  })
  return changed ? next : null
}

export function PurchaseLotsEditor({
  lots,
  onChange,
  currency,
  productType,
  idPrefix,
  lotErrors,
  sharesLabel,
  instrument,
  bleed = false,
}: PurchaseLotsEditorProps) {
  const { t } = useI18n()
  const pt = t.management.manualPositions.holdings.purchases
  const symbol = currency ? getCurrencySymbol(currency) : undefined
  // fees stay out of the way until asked for, like in the trade dialog
  const [feesShown, setFeesShown] = useState<Set<string>>(() => new Set())

  const update = (key: string, changes: Partial<LotDraft>) =>
    onChange(lots.map(lot => (lot.key === key ? { ...lot, ...changes } : lot)))
  const replace = (key: string, next: LotDraft) =>
    onChange(lots.map(lot => (lot.key === key ? next : lot)))

  const prices = useSuggestedPrices(
    instrument,
    lots.map(lot => lot.date).filter(Boolean),
  )
  const pricesSignature = JSON.stringify(
    Object.entries(prices).map(([date, state]) => [
      date,
      state.loading,
      state.suggestion?.price ?? null,
    ]),
  )
  const lotsSignature = lots
    .map(lot => `${lot.key}:${lot.date}:${lot.price}:${lot.suggested ?? ""}`)
    .join("|")
  // the close of each purchase day stands in for a price nobody typed
  const currentPrice = instrument?.currentPrice ?? null
  useEffect(() => {
    const next = withSuggestedPrices(lots, prices, currentPrice, productType)
    if (next) onChange(next)
  }, [lotsSignature, pricesSignature, currentPrice])

  return (
    <div
      className={cn(
        bleed
          ? "-mx-6 border-t border-border/70 sm:mx-0 sm:space-y-3 sm:border-t-0"
          : "space-y-3",
      )}
      data-testid={`${idPrefix}-lots`}
    >
      {lots.map((lot, index) => {
        const shares = parseNumberInput(lot.shares)
        const price = parseNumberInput(lot.price)
        const typedAmount = parseNumberInput(lot.amount ?? "")
        const amount =
          typedAmount ??
          (shares != null && price != null
            ? roundMoney(shares * price, currency)
            : null)
        const id = `${idPrefix}-lot-${index}`
        return (
          <div
            key={lot.key}
            className={cn(
              "space-y-2 border-border/70",
              bleed
                ? "border-b px-6 py-3 sm:rounded-md sm:border sm:p-3"
                : "rounded-md border p-3",
            )}
            data-testid={id}
          >
            <div className="grid grid-cols-2 gap-2 md:grid-cols-[1.3fr_1fr_1fr_1fr] md:items-end">
              <div className="col-span-2 space-y-1 md:col-span-1">
                <div className="flex h-5 items-center justify-between gap-2">
                  <Label htmlFor={`${id}-date`} className="text-xs">
                    {t.management.manualPositions.holdings.purchases.date}
                  </Label>
                  {/* a single purchase has nothing to remove */}
                  {lots.length > 1 && (
                    <button
                      type="button"
                      onClick={() =>
                        onChange(lots.filter(item => item.key !== lot.key))
                      }
                      className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-red-500/10 hover:text-red-600"
                      aria-label={pt.remove}
                      title={pt.remove}
                      data-testid={`${id}-remove`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
                <DatePicker
                  id={`${id}-date`}
                  value={lot.date}
                  onChange={value => update(lot.key, { date: value })}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor={`${id}-shares`} className="text-xs">
                  {sharesLabel ?? pt.shares}
                </Label>
                <DecimalInput
                  id={`${id}-shares`}
                  data-testid={`${id}-shares`}
                  value={lot.shares}
                  onStringChange={value =>
                    update(lot.key, { shares: value, amount: "" })
                  }
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor={`${id}-price`} className="text-xs">
                  {lot.received ? pt.receivedPrice : pt.price}
                  {lot.received && (
                    <span className="ml-1 font-normal text-muted-foreground">
                      ({t.common.optional})
                    </span>
                  )}
                </Label>
                <DecimalInput
                  id={`${id}-price`}
                  data-testid={`${id}-price`}
                  value={lot.price}
                  prefix={symbol}
                  onStringChange={value =>
                    replace(lot.key, withPrice(lot, value, productType))
                  }
                />
              </div>
              {/* under the price it explains on phones, its own row on wider
                  screens */}
              <PriceSuggestionHint
                state={(lot.date && prices[lot.date]) || NO_PRICE}
                price={price}
                currency={currency}
                onUse={value => {
                  const typed = priceInput(value)
                  replace(
                    lot.key,
                    withPrice({ ...lot, suggested: typed }, typed, productType),
                  )
                }}
                testId={`${id}-price-suggestion`}
                className="col-span-2 md:order-last md:col-span-4"
              />
              {!lot.received && (
                <div className="space-y-1">
                  <Label htmlFor={`${id}-amount`} className="text-xs">
                    {pt.amount}
                  </Label>
                  <DecimalInput
                    id={`${id}-amount`}
                    data-testid={`${id}-amount`}
                    value={amount}
                    prefix={symbol}
                    onValueChange={value => {
                      const typed = value == null ? "" : String(value)
                      if (value == null || price == null || price <= 0) {
                        update(lot.key, { amount: typed })
                        return
                      }
                      update(lot.key, {
                        amount: typed,
                        shares: quantityInput(value / price, productType),
                      })
                    }}
                  />
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              {lot.received ? null : feesShown.has(lot.key) ||
                lot.fees.trim() ? (
                <div className="flex items-center gap-2">
                  <Label
                    htmlFor={`${id}-fees`}
                    className="shrink-0 text-xs text-muted-foreground"
                  >
                    {pt.fees}
                  </Label>
                  <div className="w-32">
                    <DecimalInput
                      id={`${id}-fees`}
                      data-testid={`${id}-fees`}
                      className="h-8 text-xs"
                      value={lot.fees}
                      prefix={symbol}
                      onStringChange={value => update(lot.key, { fees: value })}
                    />
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  className="text-xs font-medium text-primary hover:underline"
                  onClick={() => setFeesShown(new Set(feesShown).add(lot.key))}
                  data-testid={`${id}-add-fees`}
                >
                  + {t.management.manualPositions.holdings.trade.addFees}
                </button>
              )}
              {productType === ProductType.CRYPTO && (
                <div className="flex items-center gap-2">
                  <Switch
                    id={`${id}-received`}
                    data-testid={`${id}-received`}
                    checked={Boolean(lot.received)}
                    onCheckedChange={received =>
                      // nothing was paid, so nothing typed as paid is kept
                      update(lot.key, {
                        received,
                        ...(received ? { amount: "", fees: "" } : {}),
                      })
                    }
                  />
                  <Label
                    htmlFor={`${id}-received`}
                    className="cursor-pointer text-xs"
                  >
                    {pt.received}
                  </Label>
                </div>
              )}
            </div>
            {lotErrors?.[lot.key] && (
              <p className="text-xs text-red-600 dark:text-red-400">
                {lotErrors[lot.key]}
              </p>
            )}
          </div>
        )
      })}
    </div>
  )
}
