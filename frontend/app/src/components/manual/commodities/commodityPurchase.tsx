import { useEffect, useState } from "react"
import { CalendarPlus, Loader2 } from "lucide-react"

import { DatePicker } from "@/components/ui/DatePicker"
import { Label } from "@/components/ui/Label"
import { useAppContext } from "@/context/AppContext"
import { useI18n } from "@/i18n"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { getCommodityPrice } from "@/services/api"
import {
  COMMODITY_SYMBOLS,
  CommodityType,
  WeightUnit,
  type CommodityPriceSuggestion,
} from "@/types/position"
import { convertWeight } from "@/utils/financialDataUtils"
import { localDay } from "../depositDates"
import { roundTo } from "../holdings/holdingUtils"
import { samePrice } from "../holdings/priceSuggestion"

// the metal history starts in 2000; the year picker offers a little before
const FIRST_PURCHASE_YEAR = 1990
// what paying within this of spot reads as: the spot value itself
const AT_SPOT = 0.005
// a date being picked does not ask for every day it passes through
const SETTLE_MS = 250

export interface SpotValue {
  // what the weight was worth that day, in the currency asked for
  value: number
  // the trading day whose price was used, or today
  quoteDate: string
  isToday: boolean
}

export interface SpotValueState {
  spot: SpotValue | null
  loading: boolean
}

const cache = new Map<string, Promise<CommodityPriceSuggestion | null>>()

function lookUp(
  type: CommodityType,
  date: string,
  currency: string,
): Promise<CommodityPriceSuggestion | null> {
  const key = `${type}|${date}|${currency}`
  let pending = cache.get(key)
  if (!pending) {
    pending = getCommodityPrice({ type, date, currency }).catch(() => {
      // a failed look-up is not remembered, nor reported
      cache.delete(key)
      return null
    })
    cache.set(key, pending)
  }
  return pending
}

/** What ``amount`` of the metal was worth at spot on ``date``: the published
 * close of that day (or the last before it), today's price for today. */
export function useSpotValue({
  type,
  date,
  amount,
  unit,
  currency,
}: {
  type: CommodityType | null | undefined
  date: string | null | undefined
  amount: number | null | undefined
  unit: WeightUnit | null | undefined
  currency: string | null | undefined
}): SpotValueState {
  const { exchangeRates } = useAppContext()
  const today = localDay()
  const ccy = currency?.trim().toUpperCase() || ""
  const ounces =
    amount && amount > 0 && unit
      ? convertWeight(amount, unit, WeightUnit.TROY_OUNCE)
      : 0
  const asksHistory = Boolean(type && date && ccy && date < today)
  const [resolved, setResolved] = useState<{
    key: string
    suggestion: CommodityPriceSuggestion | null
  } | null>(null)
  const key = asksHistory ? `${type}|${date}|${ccy}` : ""

  useEffect(() => {
    if (!asksHistory || !type || !date) return
    let cancelled = false
    const timer = setTimeout(
      () => {
        lookUp(type, date, ccy).then(suggestion => {
          if (!cancelled) setResolved({ key, suggestion })
        })
      },
      cache.has(key) ? 0 : SETTLE_MS,
    )
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [key])

  if (!type || !date || !ccy || date > today || ounces <= 0) {
    return { spot: null, loading: false }
  }
  if (date === today) {
    const rate = exchangeRates?.[ccy]?.[COMMODITY_SYMBOLS[type]]
    if (!rate || rate <= 0) return { spot: null, loading: false }
    return {
      spot: {
        value: roundTo(ounces / rate, 2),
        quoteDate: today,
        isToday: true,
      },
      loading: false,
    }
  }
  if (resolved?.key !== key) return { spot: null, loading: true }
  const suggestion = resolved.suggestion
  if (!suggestion) return { spot: null, loading: false }
  return {
    spot: {
      value: roundTo(ounces * suggestion.price, 2),
      quoteDate: suggestion.quote_date,
      isToday: false,
    },
    loading: false,
  }
}

/** The investment to show while nobody typed one: the spot value of the day
 * while it was filled automatically, nothing once that no longer applies.
 * Returns undefined when the investment must stay as it is. */
export function nextAutoInvestment({
  investment,
  averagePrice,
  filled,
  spot,
}: {
  investment: number | null | undefined
  averagePrice: number | null | undefined
  // what was filled automatically last, while the investment still shows it
  filled: number | null
  spot: SpotValue | null
}): number | null | undefined {
  const untouched =
    (investment == null && averagePrice == null) ||
    (filled != null && samePrice(investment, filled))
  if (!untouched) return undefined
  const target = spot ? spot.value : null
  if (target === (investment ?? null) || samePrice(investment, target)) {
    return undefined
  }
  return target
}

export function PurchaseDateField({
  id,
  value,
  onChange,
  defaultOpen,
}: {
  id: string
  value: string | null | undefined
  onChange: (value: string | null) => void
  defaultOpen?: boolean
}) {
  const { t } = useI18n()
  const copy = t.commodityManagement.purchase
  const [editing, setEditing] = useState(Boolean(defaultOpen))
  const today = localDay()

  if (!value && !editing) {
    return (
      <button
        type="button"
        id={id}
        className="group flex w-full items-start gap-2 rounded-md py-1 text-left text-sm"
        onClick={() => setEditing(true)}
        data-testid="commodity-add-purchase-date"
      >
        <CalendarPlus className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <span>
          <span className="font-medium text-primary group-hover:underline">
            {copy.add}
          </span>{" "}
          <span className="text-muted-foreground">{copy.addBenefit}</span>
        </span>
      </button>
    )
  }

  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="flex items-baseline gap-1.5">
        {copy.date}
        <span className="text-xs font-normal text-muted-foreground">
          {copy.optional}
        </span>
      </Label>
      <DatePicker
        id={id}
        value={value ?? ""}
        onChange={next => {
          onChange(next || null)
          if (!next) setEditing(false)
        }}
        maxDate={today}
        fromYear={FIRST_PURCHASE_YEAR}
        defaultOpen={editing && !value}
        placeholder={copy.pick}
      />
      <p className="text-xs text-muted-foreground">{copy.hint}</p>
    </div>
  )
}

/** Under the investment: the spot value of the purchase day, and how what
 * was paid compares with it. Paying over spot is normal for coins and bars,
 * so it is a fact, never a warning. */
export function SpotValueHint({
  state,
  paid,
  autoFilled,
  currency,
  onUse,
  className,
}: {
  state: SpotValueState
  paid: number | null
  autoFilled: boolean
  currency: string
  onUse: (value: number) => void
  className?: string
}) {
  const { t, locale } = useI18n()
  const copy = t.commodityManagement.purchase
  const { spot, loading } = state

  if (loading) {
    return (
      <p
        className={cn(
          "inline-flex items-center gap-1 text-xs text-muted-foreground",
          className,
        )}
        data-testid="commodity-spot-loading"
      >
        <Loader2 className="h-3 w-3 animate-spin" />
        {copy.lookingUp}
      </p>
    )
  }
  if (!spot) return null

  const when = spot.isToday
    ? copy.today
    : copy.onDate.replace("{date}", formatDate(spot.quoteDate, locale))
  const value = formatCurrency(spot.value, locale, currency)
  const premium = paid != null && paid > 0 ? paid / spot.value - 1 : null
  let text: string
  let offerUse = true
  if (autoFilled) {
    text = copy.spotFilled.replace("{when}", when)
    offerUse = false
  } else if (premium == null) {
    text = copy.spotOn.replace("{when}", when)
  } else if (Math.abs(premium) < AT_SPOT) {
    text = copy.atSpot.replace("{when}", when)
    offerUse = false
  } else {
    const pct = new Intl.NumberFormat(locale, {
      style: "percent",
      maximumFractionDigits: Math.abs(premium) < 0.1 ? 1 : 0,
    }).format(Math.abs(premium))
    text = (premium > 0 ? copy.overSpot : copy.underSpot)
      .replace("{pct}", pct)
      .replace("{when}", when)
  }

  return (
    <p
      className={cn("text-xs text-muted-foreground", className)}
      data-testid="commodity-spot-hint"
    >
      {text}
      {offerUse && (
        <>
          {" · "}
          <button
            type="button"
            className="font-medium text-primary hover:underline"
            onClick={() => onUse(spot.value)}
            data-testid="commodity-spot-use"
          >
            {copy.use.replace("{value}", value)}
          </button>
        </>
      )}
    </p>
  )
}
