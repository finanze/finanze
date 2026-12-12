import { useEffect, useRef, useState } from "react"

import { tradeManualPosition } from "@/services/api"
import { DataSource } from "@/types"
import {
  ProductType,
  type EntitiesPosition,
  type HoldingProductType,
  type InvalidTrade,
  type TradeManualPositionRequest,
  type TradeManualPositionResponse,
} from "@/types/position"
import { formatDate } from "@/lib/formatters"

export const isHoldingProductType = (
  productType: ProductType,
): productType is HoldingProductType =>
  productType === ProductType.STOCK_ETF || productType === ProductType.FUND

/** The key the backend follows an asset by: ISIN, then ticker (stocks), then
 * name. */
export function holdingAssetKey(
  productType: ProductType,
  isin?: string | null,
  ticker?: string | null,
  name?: string | null,
): string {
  const cleanIsin = (isin ?? "").trim()
  if (cleanIsin) return cleanIsin
  if (productType === ProductType.STOCK_ETF) {
    const cleanTicker = (ticker ?? "").trim()
    if (cleanTicker) return cleanTicker
  }
  return name ?? ""
}

/** The reason the backend refused a trade, if that is what failed. */
export function invalidTradeOf(error: unknown): InvalidTrade | null {
  const data = (error as { data?: unknown; code?: string } | null)?.data as
    (InvalidTrade & { code?: string }) | undefined
  if (data && data.code === "INVALID_TRADE" && data.reason) {
    return { reason: data.reason, date: data.date, limit: data.limit }
  }
  return null
}

/** How shares of a stock or ETF, or of a fund, are called. */
export interface UnitWords {
  label: string
  one: string
  other: string
}

export function unitWords(
  units: { stock: UnitWords; fund: UnitWords },
  productType: ProductType,
): UnitWords {
  return productType === ProductType.FUND ? units.fund : units.stock
}

/** Fills the "{units}" and "{unit}" of a holding text with its words. */
export function withUnits(text: string, words: UnitWords): string {
  return text.replaceAll("{units}", words.other).replaceAll("{unit}", words.one)
}

export function invalidTradeMessage(
  invalid: InvalidTrade,
  messages: Record<string, string>,
  locale: string,
  formatShares: (value: number) => string,
  words?: UnitWords,
): string {
  const template = messages[invalid.reason] ?? messages.generic ?? ""
  const text = template
    .replace("{date}", invalid.date ? formatDate(invalid.date, locale) : "")
    .replace(
      "{limit}",
      invalid.limit != null ? formatShares(Number(invalid.limit)) : "",
    )
  return words ? withUnits(text, words) : text
}

export const roundTo = (value: number, digits: number) => {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

/** The decimals amounts of ``currency`` are kept with: its ISO 4217 minor
 * unit, two when unknown. */
export function currencyDecimals(currency?: string | null): number {
  try {
    return (
      new Intl.NumberFormat("en", {
        style: "currency",
        currency: currency?.trim() || "EUR",
      }).resolvedOptions().maximumFractionDigits ?? 2
    )
  } catch {
    return 2
  }
}

/** ``value`` as an amount of ``currency``, halves away from zero as the
 * backend rounds them. */
export function roundMoney(value: number, currency?: string | null): number {
  const factor = 10 ** currencyDecimals(currency)
  // toFixed drops the binary noise that would turn 1.005 into 1.00
  const rounded =
    Math.round(Number((Math.abs(value) * factor).toFixed(6))) / factor
  return value < 0 ? -rounded : rounded
}

export interface TradePreviewState {
  result: TradeManualPositionResponse | null
  invalid: InvalidTrade | null
  failed: boolean
  loading: boolean
}

/** Works a trade out on the backend while it is being typed, so what is shown
 * is exactly what saving it stores. */
export function useTradePreview(
  request: TradeManualPositionRequest | null,
  delay = 300,
): TradePreviewState {
  const [state, setState] = useState<TradePreviewState>({
    result: null,
    invalid: null,
    failed: false,
    loading: false,
  })
  const key = request ? JSON.stringify(request) : null
  const latest = useRef(key)

  useEffect(() => {
    latest.current = key
    if (!key) {
      setState({ result: null, invalid: null, failed: false, loading: false })
      return
    }
    setState(current => ({ ...current, loading: true }))
    const timer = setTimeout(() => {
      tradeManualPosition({ ...JSON.parse(key), preview: true })
        .then(result => {
          if (latest.current === key) {
            setState({ result, invalid: null, failed: false, loading: false })
          }
        })
        .catch(error => {
          if (latest.current !== key) return
          const invalid = invalidTradeOf(error)
          setState({
            result: null,
            invalid,
            failed: invalid === null,
            loading: false,
          })
        })
    }, delay)
    return () => clearTimeout(timer)
  }, [key, delay])

  return state
}

export interface ManualHoldingMatch {
  entryId: string
  name: string
  shares: number
}

/** The stock or fund the entity keeps by hand that a transaction of this
 * asset belongs to, when exactly one does (as the backend decides). */
export function findManualHolding(
  positionsData: EntitiesPosition | null | undefined,
  entityId: string,
  productType: ProductType,
  isin?: string | null,
  ticker?: string | null,
  name?: string | null,
): ManualHoldingMatch | null {
  if (!entityId || !isHoldingProductType(productType)) return null
  const key = holdingAssetKey(productType, isin, ticker, name)
  if (!key) return null
  const matches: ManualHoldingMatch[] = []
  for (const position of positionsData?.positions?.[entityId] ?? []) {
    if (position.source !== DataSource.MANUAL) continue
    const entries =
      (
        position.products?.[productType] as
          | {
              entries?: {
                id?: string
                name: string
                isin?: string
                ticker?: string
                shares: number
              }[]
            }
          | undefined
      )?.entries ?? []
    for (const entry of entries) {
      if (
        entry.id &&
        holdingAssetKey(productType, entry.isin, entry.ticker, entry.name) ===
          key
      ) {
        matches.push({
          entryId: entry.id,
          name: entry.name,
          shares: Number(entry.shares) || 0,
        })
      }
    }
  }
  return matches.length === 1 ? matches[0] : null
}
