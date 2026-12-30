import type { Locale, Translations } from "@/i18n"
import {
  formatDate,
  formatPercentage,
  formatPercentTick,
} from "@/lib/formatters"
import type {
  ExposureCode,
  ExposureHolding,
  ExposureSource,
  ExposureWeights,
  InstrumentExposure,
} from "@/types/instrumentExposure"
import { sumWeights } from "@/utils/instrumentExposure"

const SOURCE_NAMES: Partial<Record<ExposureSource, string>> = {
  FINANCE_DATABASE: "FinanceDatabase",
  YAHOO: "Yahoo Finance",
  FINECT: "Finect",
  FINANCIAL_TIMES: "Financial Times",
  EXTRAETF: "extraETF",
  JUSTETF: "justETF",
}

const SMALLEST_SHARE = 0.01

/** A percentage that never reads as zero for something that is there. */
export const shareText = (percentage: number, locale: Locale) =>
  percentage > 0 && percentage < SMALLEST_SHARE
    ? `< ${formatPercentage(SMALLEST_SHARE, locale)}`
    : formatPercentage(percentage, locale)

export const kindLabel = (t: Translations, { kind }: ExposureHolding) =>
  kind === "STOCK" || kind === "ETF"
    ? t.enums.equityType[kind]
    : t.enums.fundType[kind]

export function sourceText(
  t: Translations,
  locale: Locale,
  exposure: InstrumentExposure,
): string {
  const { manual, ENTITY, found } = t.exposure.sources
  if (exposure.source === "MANUAL") return manual
  if (exposure.source === "ENTITY") return ENTITY
  return found
    .replace("{source}", SOURCE_NAMES[exposure.source] ?? exposure.source)
    .replace("{date}", formatDate(exposure.updated_at, locale))
}

/** Its largest part and how many others there are, or null when unknown. */
export function weightsText(
  t: Translations,
  locale: Locale,
  weights: ExposureWeights | undefined,
): string | null {
  const parts = Object.entries(weights ?? {}).sort(([, a], [, b]) => b - a) as [
    ExposureCode,
    number,
  ][]
  if (parts.length === 0) return null
  const [[code, weight]] = parts
  const name = t.exposure.codes[code]
  if (parts.length === 1 && sumWeights(weights ?? {}) >= 99.5) return name
  const others = parts.length > 1 ? ` +${parts.length - 1}` : ""
  const rounded = Math.min(Math.round(weight), 99) / 100
  return `${name} ${formatPercentTick(rounded, locale)}${others}`
}
