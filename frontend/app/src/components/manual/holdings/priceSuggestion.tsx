import { useEffect, useState } from "react"
import { Loader2 } from "lucide-react"

import { useI18n } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { getInstrumentPrice } from "@/services/api"
import {
  ProductType,
  type HoldingProductType,
  type InstrumentPriceQuery,
  type InstrumentPriceSuggestion,
} from "@/types/position"
import { localDay } from "../depositDates"
import { formatUnitPrice, roundPrice } from "./holdingUtils"

/** What tells a stock, ETF, fund or coin apart, to look up its price. */
export interface PriceInstrument {
  productType: HoldingProductType
  currency: string
  isin?: string | null
  ticker?: string | null
  name?: string | null
  equityType?: string | null
  // a coin: who knows it, and by which id
  provider?: string | null
  providerId?: string | null
  // false while a ticker is still being typed: it is not looked up yet
  tickerSettled?: boolean
  // its price today, when the form knows it (picked from search or tracked)
  currentPrice?: number | null
}

export interface SuggestedPrice {
  suggestion: InstrumentPriceSuggestion | null
  loading: boolean
}

const ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/
// while an ISIN or ticker is being typed, wait for it to settle
const SETTLE_MS = 400
// how far a typed price can be from the close before it is pointed out
const FAR_FROM_CLOSE = 0.2

const cache = new Map<string, Promise<InstrumentPriceSuggestion | null>>()

/** Forgets the prices looked up so far. */
export function clearSuggestedPrices() {
  cache.clear()
}

function queryOf(
  instrument: PriceInstrument | null | undefined,
  date: string | null | undefined,
): InstrumentPriceQuery | null {
  const currency = instrument?.currency?.trim().toUpperCase()
  // today's price is the current one, which the form already has
  if (!instrument || !currency || !date || date >= localDay()) return null
  if (instrument.productType === ProductType.CRYPTO) {
    // never by symbol, which other coins share
    if (!instrument.provider || !instrument.providerId) return null
    return {
      product_type: instrument.productType,
      date,
      currency,
      provider: instrument.provider,
      provider_id: instrument.providerId,
    }
  }
  const isin = (instrument.isin ?? "").trim().toUpperCase()
  const ticker =
    instrument.productType === ProductType.STOCK_ETF
      ? (instrument.ticker ?? "").trim().toUpperCase()
      : ""
  const hasIsin = ISIN.test(isin)
  // never by name alone, nor by a ticker half typed: it could be another one
  if (!hasIsin && (!ticker || instrument.tickerSettled === false)) return null
  return {
    product_type: instrument.productType,
    date,
    currency,
    isin: hasIsin ? isin : null,
    // with an ISIN the ticker adds nothing, and would ask again as it changes
    ticker: hasIsin ? null : ticker,
    name: instrument.name?.trim() || null,
    equity_type: instrument.equityType || null,
  }
}

function lookUp(
  key: string,
  query: InstrumentPriceQuery,
): Promise<InstrumentPriceSuggestion | null> {
  let pending = cache.get(key)
  if (!pending) {
    pending = getInstrumentPrice(query).catch(() => {
      // a failed look-up is not remembered, nor reported
      cache.delete(key)
      return null
    })
    cache.set(key, pending)
  }
  return pending
}

const NONE: SuggestedPrice = { suggestion: null, loading: false }
const LOADING: SuggestedPrice = { suggestion: null, loading: true }

/** The close of ``instrument`` on each of ``dates``: nothing for today or
 * later, for an instrument nobody can tell apart, or when no trustworthy
 * price is known. Each instrument and day is asked once. */
export function useSuggestedPrices(
  instrument: PriceInstrument | null | undefined,
  dates: string[],
): Record<string, SuggestedPrice> {
  const queries = new Map<string, InstrumentPriceQuery>()
  const keyOf = new Map<string, string | null>()
  for (const date of dates) {
    const query = queryOf(instrument, date)
    const key = query ? JSON.stringify(query) : null
    keyOf.set(date, key)
    if (key && query) queries.set(key, query)
  }
  const signature = [...queries.keys()].sort().join("|")
  const [resolved, setResolved] = useState<
    Record<string, InstrumentPriceSuggestion | null>
  >({})

  useEffect(() => {
    let cancelled = false
    const timers: ReturnType<typeof setTimeout>[] = []
    for (const [key, query] of queries) {
      if (key in resolved) continue
      timers.push(
        setTimeout(
          () => {
            lookUp(key, query).then(suggestion => {
              if (!cancelled) {
                setResolved(previous => ({ ...previous, [key]: suggestion }))
              }
            })
          },
          cache.has(key) ? 0 : SETTLE_MS,
        ),
      )
    }
    return () => {
      cancelled = true
      timers.forEach(clearTimeout)
    }
    // the signature carries every query
  }, [signature])

  const result: Record<string, SuggestedPrice> = {}
  for (const [date, key] of keyOf) {
    result[date] = !key
      ? NONE
      : key in resolved
        ? { suggestion: resolved[key], loading: false }
        : LOADING
  }
  return result
}

/** The close of ``instrument`` on ``date``, as ``useSuggestedPrices``. */
export function useSuggestedPrice(
  instrument: PriceInstrument | null | undefined,
  date: string | null | undefined,
): SuggestedPrice {
  const prices = useSuggestedPrices(instrument, date ? [date] : [])
  return (date && prices[date]) || NONE
}

/** The suggested price as the forms take it. */
export const suggestedValue = (suggestion: InstrumentPriceSuggestion): number =>
  roundPrice(suggestion.price)

export const samePrice = (a: number | null | undefined, b: number | null) =>
  a != null &&
  b != null &&
  Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b))

/** Keeps a price in step with the close of its day while nobody typed it:
 * returns the price to show, given the one filled automatically before. */
export function nextAutoPrice({
  price,
  filled,
  date,
  todayPrice,
  suggestion,
}: {
  price: number | null
  // what was filled automatically last, if the price still shows it
  filled: number | null
  date: string
  todayPrice: number | null
  suggestion: InstrumentPriceSuggestion | null
}): number | null {
  const untouched = price == null || samePrice(price, filled)
  if (!untouched) return null
  const target =
    date >= localDay()
      ? todayPrice && roundPrice(todayPrice)
      : suggestion && suggestion.date === date
        ? suggestedValue(suggestion)
        : null
  if (target == null || samePrice(price, target)) return null
  return target
}

interface PriceSuggestionHintProps {
  state: SuggestedPrice
  price: number | null
  currency: string
  onUse: (price: number) => void
  testId: string
  className?: string
}

/** Under a price: where the suggested one comes from, or a tap to take it
 * when another one was typed, pointed out when it is far from the close. */
export function PriceSuggestionHint({
  state,
  price,
  currency,
  onUse,
  testId,
  className,
}: PriceSuggestionHintProps) {
  const { t, locale } = useI18n()
  const copy = t.management.manualPositions.holdings.price
  const { suggestion, loading } = state

  if (loading) {
    return (
      <p
        className={cn(
          "inline-flex items-center gap-1 text-xs text-muted-foreground",
          className,
        )}
        data-testid={`${testId}-loading`}
      >
        <Loader2 className="h-3 w-3 animate-spin" />
        {copy.lookingUp}
      </p>
    )
  }
  if (!suggestion) return null

  const value = suggestedValue(suggestion)
  const day = formatDate(suggestion.quote_date, locale)
  const closeText = suggestion.approximate ? copy.approximateOn : copy.closeOn
  if (samePrice(price, value)) {
    return (
      <p
        className={cn("text-xs text-muted-foreground", className)}
        data-testid={`${testId}-hint`}
      >
        {closeText.replace("{date}", day)}
      </p>
    )
  }
  const far =
    price != null &&
    price > 0 &&
    Math.abs(price - value) / value > FAR_FROM_CLOSE
  return (
    <p
      className={cn(
        "text-xs",
        far ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground",
        className,
      )}
      data-testid={`${testId}-hint`}
      data-far={far ? "true" : undefined}
    >
      {(far ? copy.farFromClose : closeText).replace("{date}", day)}
      {" · "}
      <button
        type="button"
        className="font-medium text-primary hover:underline"
        onClick={() => onUse(value)}
        data-testid={`${testId}-use`}
      >
        {copy.use.replace(
          "{price}",
          formatUnitPrice(value, locale, currency, 4),
        )}
      </button>
    </p>
  )
}
