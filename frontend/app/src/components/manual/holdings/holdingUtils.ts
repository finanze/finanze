import { useEffect, useRef, useState } from "react"

import { tradeManualPosition } from "@/services/api"
import { DataSource } from "@/types"
import {
  ProductType,
  type CryptoCurrencyPosition,
  type EntitiesPosition,
  type HoldingProductType,
  type InvalidTrade,
  type SplitSuggestion,
  type TradeManualPositionRequest,
  type TradeManualPositionResponse,
} from "@/types/position"
import { formatCurrency, formatDate, formatNumber } from "@/lib/formatters"
import { formatNumberInput } from "@/utils/manualData"

export const isHoldingProductType = (
  productType: ProductType,
): productType is HoldingProductType =>
  productType === ProductType.STOCK_ETF ||
  productType === ProductType.FUND ||
  productType === ProductType.CRYPTO

/** What tells an asset kept by hand apart from the others. */
export interface HoldingIdentity {
  name?: string | null
  isin?: string | null
  ticker?: string | null
  // coins
  symbol?: string | null
  contractAddress?: string | null
}

/** The key the backend follows an asset by: ISIN, then ticker (stocks), then
 * name; for coins, contract, then symbol, then name. */
export function holdingAssetKey(
  productType: ProductType,
  { name, isin, ticker, symbol, contractAddress }: HoldingIdentity,
): string {
  if (productType === ProductType.CRYPTO) {
    const contract = (contractAddress ?? "").trim()
    if (contract) {
      return /^0x/i.test(contract) ? contract.toLowerCase() : contract
    }
    // only ASCII letters change case, as in the queries of the backend
    if (symbol) return symbol.replace(/[a-z]+/g, text => text.toUpperCase())
    return name ?? ""
  }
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

/** How shares of a stock or ETF, of a fund, or units of a coin are called. */
export interface UnitWords {
  label: string
  one: string
  other: string
}

export function unitWords(
  units: { stock: UnitWords; fund: UnitWords; crypto?: UnitWords },
  productType: ProductType,
  symbol?: string | null,
): UnitWords {
  if (productType === ProductType.CRYPTO && units.crypto) {
    // a coin is counted by its symbol: 0.5 BTC
    const code = symbol?.trim().toUpperCase()
    return code ? { ...units.crypto, one: code, other: code } : units.crypto
  }
  return productType === ProductType.FUND ? units.fund : units.stock
}

/** Fills the "{units}" and "{unit}" of a holding text with its words. */
export function withUnits(text: string, words: UnitWords): string {
  return text
    .replaceAll("{units}", () => words.other)
    .replaceAll("{unit}", () => words.one)
}

/** Only the shares of stocks and ETFs are looked up for splits. */
export const canSplit = (productType: ProductType): boolean =>
  productType === ProductType.STOCK_ETF

export const splitName = (
  split: SplitSuggestion,
  copy: { split: string; reverse: string },
  locale: string,
): string =>
  (split.new > split.old ? copy.split : copy.reverse)
    .replace("{new}", `${split.new}`)
    .replace("{old}", `${split.old}`)
    .replace("{date}", formatDate(split.date, locale))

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

/** Why the backend refused something told of an investment, if it says so. */
export function refusalMessage(
  error: unknown,
  messages: Record<string, string>,
  locale: string,
): string | null {
  const invalid = invalidTradeOf(error)
  return invalid ? invalidTradeMessage(invalid, messages, locale, String) : null
}

export const roundTo = (value: number, digits: number) => {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

/** The decimals the count of an asset is worked out with. */
export const quantityDecimals = (productType: ProductType): number =>
  productType === ProductType.CRYPTO ? 8 : 6

export const roundQuantity = (value: number, productType: ProductType) =>
  roundTo(value, quantityDecimals(productType))

export const formatQuantity = (
  value: number,
  locale: string,
  productType: ProductType,
): string =>
  formatNumber(value, locale, {
    maximumFractionDigits: quantityDecimals(productType),
  })

/** A count as the forms keep it. */
export const quantityInput = (
  value: number,
  productType: ProductType,
): string =>
  formatNumberInput(value, {
    maximumFractionDigits: quantityDecimals(productType),
  })

// zeros after the decimal point before the first digit that counts
const leadingZeros = (value: number) =>
  Math.max(0, -Math.floor(Math.log10(Math.abs(value))) - 1)

const isTiny = (value: number) => value !== 0 && Math.abs(value) < 1

/** A price per unit with the digits worth keeping: a coin can be worth far
 * less than a cent. */
export const roundPrice = (value: number, digits = 4): number =>
  isTiny(value) ? Number(value.toPrecision(8)) : roundTo(value, digits)

/** A price per unit as the forms keep it. */
export const priceInput = (value: number | null | undefined): string =>
  value == null
    ? ""
    : formatNumberInput(roundPrice(value), {
        maximumFractionDigits: isTiny(value)
          ? Math.min(20, leadingZeros(value) + 8)
          : 4,
      })

/** A price per unit to read, never shown as zero when it is not. */
export const formatUnitPrice = (
  value: number,
  locale: string,
  currency: string,
  digits = 2,
): string =>
  formatCurrency(value, locale, currency, undefined, {
    maximumFractionDigits: isTiny(value)
      ? Math.min(20, Math.max(digits, leadingZeros(value) + 4))
      : digits,
  })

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

type HeldEntry = HoldingIdentity & { id?: string; shares: number }

/** The entries of a product, coins taken out of their wallets. */
function heldEntries(
  productType: HoldingProductType,
  product: unknown,
): HeldEntry[] {
  if (productType !== ProductType.CRYPTO) {
    return (product as { entries?: HeldEntry[] } | undefined)?.entries ?? []
  }
  const wallets =
    (
      product as
        { entries?: { assets?: CryptoCurrencyPosition[] | null }[] } | undefined
    )?.entries ?? []
  return wallets.flatMap(wallet =>
    (wallet.assets ?? []).map(asset => ({
      id: asset.id,
      name: asset.name,
      symbol: asset.symbol,
      contractAddress: asset.contract_address,
      shares: asset.amount,
    })),
  )
}

/** The stock, fund or coin the entity keeps by hand that a transaction of this
 * asset belongs to, when exactly one does (as the backend decides). */
export function findManualHolding(
  positionsData: EntitiesPosition | null | undefined,
  entityId: string,
  productType: ProductType,
  asset: HoldingIdentity,
): ManualHoldingMatch | null {
  if (!entityId || !isHoldingProductType(productType)) return null
  const key = holdingAssetKey(productType, asset)
  if (!key) return null
  const matches: ManualHoldingMatch[] = []
  for (const position of positionsData?.positions?.[entityId] ?? []) {
    if (position.source !== DataSource.MANUAL) continue
    const entries = heldEntries(productType, position.products?.[productType])
    for (const entry of entries) {
      if (entry.id && holdingAssetKey(productType, entry) === key) {
        matches.push({
          entryId: entry.id,
          name: entry.name || entry.symbol || "",
          shares: Number(entry.shares) || 0,
        })
      }
    }
  }
  return matches.length === 1 ? matches[0] : null
}
