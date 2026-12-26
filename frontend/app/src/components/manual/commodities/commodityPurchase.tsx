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
  type CommodityPriceAnswer,
} from "@/types/position"
import { convertWeight } from "@/utils/financialDataUtils"
import { localDay } from "../depositDates"
import { roundTo } from "../holdings/holdingUtils"
import { samePrice } from "../holdings/priceSuggestion"

// the metal history starts in 2000; the year picker offers a little before
const FIRST_PURCHASE_YEAR = 1990
// what paying within this of spot reads as: the spot value itself
const AT_SPOT = 0.005
// beyond these, what was paid is more likely a weight or unit typed wrong
// than a dealer premium (small silver pieces with VAT can reach +100%)
const FAR_ABOVE_SPOT = 1.5
const FAR_BELOW_SPOT = -0.35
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
  // the price history could not be loaded: worth asking again later
  unavailable?: boolean
  // the first day with a price, when the day asked for has none
  historyFrom?: string | null
}

const UNAVAILABLE: CommodityPriceAnswer = {
  suggestion: null,
  available: false,
  history_from: null,
}

const cache = new Map<string, Promise<CommodityPriceAnswer>>()

function lookUp(
  type: CommodityType,
  date: string,
  currency: string,
): Promise<CommodityPriceAnswer> {
  const key = `${type}|${date}|${currency}`
  let pending = cache.get(key)
  if (!pending) {
    pending = getCommodityPrice({ type, date, currency })
      .catch(() => UNAVAILABLE)
      .then(answer => {
        // a history that could not be loaded is asked for again next time
        if (!answer.available) cache.delete(key)
        return answer
      })
    cache.set(key, pending)
  }
  return pending
}

/** A stored day (yyyy-MM-dd) as a local date, so it never shows the day
 * before west of UTC. */
export function localDate(day: string): Date {
  const [year, month, date] = day.split("-").map(Number)
  return new Date(year, month - 1, date)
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
    answer: CommodityPriceAnswer
  } | null>(null)
  const key = asksHistory ? `${type}|${date}|${ccy}` : ""

  useEffect(() => {
    if (!asksHistory || !type || !date) return
    let cancelled = false
    const timer = setTimeout(
      () => {
        lookUp(type, date, ccy).then(answer => {
          if (!cancelled) setResolved({ key, answer })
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
  const { suggestion, available, history_from } = resolved.answer
  if (!suggestion) {
    return {
      spot: null,
      loading: false,
      unavailable: !available,
      historyFrom: history_from,
    }
  }
  return {
    spot: {
      value: roundTo(ounces * suggestion.price, 2),
      quoteDate: suggestion.quote_date,
      isToday: false,
    },
    loading: false,
  }
}

/** The investment of a new piece while nobody touched it: the spot value of
 * the day while it was filled automatically, nothing once that no longer
 * applies. Returns undefined when the investment must stay as it is: once the
 * cost or the price was typed, even to empty it, it is never filled again. */
export function nextAutoInvestment({
  investment,
  filled,
  touched,
  spot,
}: {
  investment: number | null | undefined
  // what was filled automatically last, while the investment still shows it
  filled: number | null
  touched: boolean
  spot: SpotValue | null
}): number | null | undefined {
  if (touched) return undefined
  const untouched =
    investment == null || (filled != null && samePrice(investment, filled))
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
 * so it is a fact; only a cost far beyond any premium is pointed out. */
export function SpotValueHint({
  state,
  date,
  paid,
  autoFilled,
  currency,
  onUse,
  className,
}: {
  state: SpotValueState
  date?: string | null
  paid: number | null
  autoFilled: boolean
  currency: string
  onUse: (value: number) => void
  className?: string
}) {
  const { t, locale } = useI18n()
  const copy = t.commodityManagement.purchase
  const { spot, loading, unavailable, historyFrom } = state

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
  if (!spot) {
    let message: string | null = null
    if (unavailable) {
      message = copy.unavailable
    } else if (historyFrom && date && date < historyFrom) {
      message = copy.beforeHistory.replace(
        "{month}",
        formatDate(localDate(historyFrom), locale, {
          month: "long",
          year: "numeric",
        }),
      )
    } else if (historyFrom && date) {
      message = copy.noPrice
    }
    if (!message) return null
    return (
      <p
        className={cn("text-xs text-muted-foreground", className)}
        data-testid="commodity-spot-missing"
      >
        {message}
      </p>
    )
  }

  const when = spot.isToday
    ? copy.today
    : copy.onDate.replace(
        "{date}",
        formatDate(localDate(spot.quoteDate), locale),
      )
  const value = formatCurrency(spot.value, locale, currency)
  const premium = paid != null && paid > 0 ? paid / spot.value - 1 : null
  let text: string
  let offerUse = true
  const far =
    premium != null && (premium > FAR_ABOVE_SPOT || premium < FAR_BELOW_SPOT)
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
      useGrouping: true,
    }).format(Math.abs(premium))
    text = (premium > 0 ? copy.overSpot : copy.underSpot)
      .replace("{pct}", pct)
      .replace("{when}", when)
    if (far) text = `${text}. ${copy.checkWeight}`
  }

  return (
    <p
      className={cn(
        "text-xs",
        far ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground",
        className,
      )}
      data-testid="commodity-spot-hint"
      data-far={far ? "true" : undefined}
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
