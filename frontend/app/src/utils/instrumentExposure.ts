import type { EntitiesPosition } from "@/types/position"
import { ProductType } from "@/types/position"
import {
  REGIONS,
  SECTORS,
  UNKNOWN_EXPOSURE,
  type ExposureCode,
  type ExposureDimension,
  type ExposureHolding,
  type ExposureWeights,
  type InstrumentExposure,
} from "@/types/instrumentExposure"

/** A holding of the user as the pages have it, after their filters. */
export interface ExposurePosition {
  name: string
  symbol?: string | null
  isin?: string | null
  value: number
}

export interface ExposureSlice {
  code: ExposureCode
  value: number
  percentage: number
}

export interface ExposurePart {
  key: string
  name: string
  /** What of the holding is in the slice. */
  value: number
  percentage: number
}

export type ExposureByKey = ReadonlyMap<string, ExposureHolding>

// One for each sector, so it keeps it whatever is filtered. In this order the
// ones that use to be next to each other are told apart, also when color blind
const SECTOR_COLORS = [
  "#257de0",
  "#f47230",
  "#00b894",
  "#f2a600",
  "#ee7fac",
  "#008a17",
  "#6a4ce2",
  "#ec4647",
  "#2fb5dc",
  "#b0307a",
  "#84b816",
]
const UNKNOWN_COLOR = "hsl(var(--muted-foreground) / 0.3)"

const COLORS = new Map<string, string>([
  ...SECTORS.map((code, i) => [code, SECTOR_COLORS[i]] as const),
  ["FIXED_INCOME", "#64748b"],
  ["CASH", "#94a3b8"],
  ["COMMODITY", "#a68a5b"],
  ["CRYPTO", "#8f7a9e"],
  ["OTHER", "#a8a29e"],
])

/** The color of anything but a region, which has the one of its share. */
export const exposureColor = (code: string): string =>
  COLORS.get(code) ?? UNKNOWN_COLOR

// From each of these percentages on, a region has the next color. Against a
// dark background the largest ones are the lightest
const SHARE_STEPS = [5, 10, 20, 50]
const SHARE_COLORS = [
  "text-[#b7d3f6] dark:text-[#1c4a86]",
  "text-[#86b6ef] dark:text-[#256abf]",
  "text-[#5598e7] dark:text-[#3987e5]",
  "text-[#2a78d6] dark:text-[#86b6ef]",
  "text-[#184f95] dark:text-[#cde2fb]",
]

/** The class with the color of a region on the map and in its legend. */
export const regionShareColor = (percentage: number): string =>
  SHARE_COLORS[SHARE_STEPS.filter(step => percentage >= step).length]

/** What the shares of an instrument can be in. */
export const SHARE_CODES: Record<ExposureDimension, readonly ExposureCode[]> = {
  REGION: REGIONS,
  SECTOR: SECTORS,
}

// Mirrors the backend instrument_key
export function exposureKey({
  isin,
  symbol,
  name,
}: Omit<ExposurePosition, "value">): string {
  return (isin || symbol || name || "").trim().toUpperCase()
}

/** The keys of all the stocks, ETFs and funds held. */
export function heldInstrumentKeys(
  positionsData: EntitiesPosition | null,
): string[] {
  const keys = new Set<string>()
  for (const position of Object.values(positionsData?.positions ?? {}).flat()) {
    for (const type of [ProductType.STOCK_ETF, ProductType.FUND] as const) {
      const product = position.products[type]
      if (!product || !("entries" in product)) continue
      for (const entry of product.entries) {
        const symbol = "ticker" in entry ? (entry.ticker as string) : null
        const key = exposureKey({ ...entry, symbol })
        if (key) keys.add(key)
      }
    }
  }
  return [...keys]
}

export const exposureOf = (
  holding: Pick<ExposureHolding, "region" | "sector"> | undefined,
  dimension: ExposureDimension,
): InstrumentExposure | null =>
  (dimension === "REGION" ? holding?.region : holding?.sector) ?? null

export const sumWeights = (weights: ExposureWeights) =>
  Object.values(weights).reduce((sum, weight) => sum + weight, 0)

/** Largest first and with two decimals, which still add up to the same. */
export function roundedWeights(
  weights: ExposureWeights,
): [ExposureCode, number][] {
  const round = (value: number) => Math.round(value * 100) / 100
  const rows = (Object.entries(weights) as [ExposureCode, number][])
    .sort(([, a], [, b]) => b - a)
    .map(([code, weight]): [ExposureCode, number] => [code, round(weight)])
  if (rows.length > 0) {
    const lost = sumWeights(weights) - rows.reduce((sum, [, w]) => sum + w, 0)
    rows[0][1] = round(rows[0][1] + lost)
  }
  return rows.filter(([, weight]) => weight > 0)
}

function weightsWithUnknown(
  position: ExposurePosition,
  byKey: ExposureByKey,
  dimension: ExposureDimension,
): [ExposureCode, number][] {
  const weights =
    exposureOf(byKey.get(exposureKey(position)), dimension)?.weights ?? {}
  const left = 100 - sumWeights(weights)
  return [
    ...(Object.entries(weights) as [ExposureCode, number][]),
    // less than that is what is lost by rounding
    ...(left > 0.005
      ? [[UNKNOWN_EXPOSURE, left] as [ExposureCode, number]]
      : []),
  ]
}

/** What the holdings add up to in each region or sector, largest first and
 * what is not known last. */
export function distributeExposure(
  positions: ExposurePosition[],
  byKey: ExposureByKey,
  dimension: ExposureDimension,
): ExposureSlice[] {
  const values = new Map<ExposureCode, number>()
  let total = 0
  for (const position of positions) {
    if (!(position.value > 0)) continue
    total += position.value
    for (const [code, weight] of weightsWithUnknown(
      position,
      byKey,
      dimension,
    )) {
      values.set(
        code,
        (values.get(code) ?? 0) + (position.value * weight) / 100,
      )
    }
  }
  return [...values]
    .map(([code, value]) => ({
      code,
      value,
      percentage: (value / total) * 100,
    }))
    .sort(
      (a, b) =>
        Number(a.code === UNKNOWN_EXPOSURE) -
          Number(b.code === UNKNOWN_EXPOSURE) || b.value - a.value,
    )
}

/** The holdings a slice is made of, with what each one puts in it. */
export function exposureParts(
  code: ExposureCode,
  positions: ExposurePosition[],
  byKey: ExposureByKey,
  dimension: ExposureDimension,
): ExposurePart[] {
  const parts = new Map<string, ExposurePart>()
  for (const position of positions) {
    if (!(position.value > 0)) continue
    const weight = weightsWithUnknown(position, byKey, dimension).find(
      ([weighed]) => weighed === code,
    )?.[1]
    if (!weight) continue
    const key = exposureKey(position)
    const value = (position.value * weight) / 100
    const known = parts.get(key)
    if (known) known.value += value
    else {
      parts.set(key, {
        key,
        name: position.name,
        value,
        percentage: weight,
      })
    }
  }
  return [...parts.values()].sort((a, b) => b.value - a.value)
}

export const DIMENSIONS: readonly ExposureDimension[] = ["REGION", "SECTOR"]

// Mirrors the backend: with less than that there is something left to look for
const COMPLETE_FROM = 90

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()

/** Whether it has all the words, in its name, ticker or code. */
export function holdingMatches(
  { name, ticker, code }: ExposureHolding,
  search: string,
): boolean {
  const text = plain([name, ticker, code].filter(Boolean).join(" "))
  return plain(search)
    .split(/\s+/)
    .every(word => text.includes(word))
}

/** What there is little or nothing known of. */
export const incompleteDimensions = (
  holding: ExposureHolding,
): ExposureDimension[] =>
  DIMENSIONS.filter(
    dimension =>
      sumWeights(exposureOf(holding, dimension)?.weights ?? {}) < COMPLETE_FROM,
  )

/** Whether the user, or an AI in their name, said it instead of a source. */
export const isChosen = (exposure: InstrumentExposure | null): boolean =>
  exposure !== null && (exposure.manual || exposure.source === "AI")
