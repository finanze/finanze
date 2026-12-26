import type {
  DividendSuggestion,
  ManualDividends,
  NewManualDividend,
  WithheldTax,
  WithholdingEstimate,
} from "@/types/position"
import { formatNumber } from "@/lib/formatters"
import { localDay } from "../depositDates"
import { holdingAssetKey, roundMoney } from "./holdingUtils"
import type { HoldingTarget } from "./TradeHoldingDialog"

/** What is about to be recorded of a dividend found, as the user leaves it. */
export interface DividendDraft {
  included: boolean
  date: string
  shares: number | null
  amount: number | null
  // withheld from this one alone, when it is not what the rest have
  rate?: number
}

export type DividendDrafts = Record<string, DividendDraft>

/** The dividends of an asset are counted for the whole entity, however many
 * times it holds it. */
export const dividendTargetKey = (target: HoldingTarget): string =>
  `${target.entityId}|${holdingAssetKey(target.productType, target)}`

export function uniqueDividendTargets(
  targets: HoldingTarget[],
): HoldingTarget[] {
  const seen = new Map<string, HoldingTarget>()
  for (const target of targets) {
    const key = dividendTargetKey(target)
    if (!seen.has(key)) seen.set(key, target)
  }
  return [...seen.values()]
}

export const draftOf = (suggestion: DividendSuggestion): DividendDraft => ({
  // a count nobody is sure of has to be looked at before it is recorded
  included: suggestion.certainty === "KNOWN",
  date: suggestion.date,
  shares: suggestion.shares,
  amount: suggestion.amount,
})

export const draftsOf = (result: ManualDividends): DividendDrafts =>
  Object.fromEntries(
    result.suggestions.map(suggestion => [
      suggestion.ex_date,
      draftOf(suggestion),
    ]),
  )

export type DraftProblem = "date" | "shares" | "amount"

export function draftProblem(draft: DividendDraft): DraftProblem | null {
  if (!draft.date || draft.date > localDay()) return "date"
  if (draft.shares == null || draft.shares <= 0) return "shares"
  if (draft.amount == null || draft.amount <= 0) return "amount"
  return null
}

export const isRate = (rate: number | null): boolean =>
  rate == null || (rate >= 0 && rate <= 100)

export const formatRate = (rate: number, locale: string): string =>
  formatNumber(rate / 100, locale, {
    style: "percent",
    maximumFractionDigits: 3,
  })

/** What is withheld from a dividend. */
export interface Withholding {
  // null when nobody knows it, which is not the same as nothing
  rate: number | null
  // where it comes from, when nobody has said it
  estimate?: WithholdingEstimate
}

/** What is known of the withholding of an asset. */
export interface AssetWithholding {
  // typed for it or for all of them, null to leave it unsaid
  typed?: number | null
  // from the last dividend recorded, which may have been as estimated
  last: number | null
  lastAsEstimated: boolean
  // which of the ways its entity may withhold is its own
  way?: number
  // nothing is estimated for a residence the user has not confirmed
  hasResidence: boolean
}

/** The ways it may have been withheld when only the user can tell which one. */
export const withholdingWays = (
  suggestion: DividendSuggestion,
  asset: AssetWithholding,
): WithholdingEstimate[] =>
  asset.hasResidence &&
  asset.typed === undefined &&
  (asset.last == null || asset.lastAsEstimated) &&
  suggestion.withholding.length > 1
    ? suggestion.withholding
    : []

/** Whether it still holds once the day of the dividend is corrected. */
const holdsOn = (day: string, { origin, residence }: WithholdingEstimate) =>
  [origin, residence].every(
    tax =>
      !tax ||
      ((!tax.since || tax.since <= day) && (!tax.until || day <= tax.until)),
  )

/** What was typed, or else what was withheld the last time, or else what the
 * entity is expected to withhold. */
export function withholdingOf(
  suggestion: DividendSuggestion,
  draft: DividendDraft | undefined,
  asset: AssetWithholding,
): Withholding {
  const typed = draft?.rate ?? asset.typed
  if (typed !== undefined) return { rate: typed }
  const isEstimated =
    asset.hasResidence && (asset.last == null || asset.lastAsEstimated)
  const { withholding } = suggestion
  const estimate = isEstimated
    ? withholding[withholding.length > 1 ? (asset.way ?? -1) : 0]
    : undefined
  if (!estimate) return { rate: asset.last }
  return holdsOn(draft?.date ?? suggestion.date, estimate)
    ? { rate: estimate.rate, estimate }
    : { rate: null }
}

/** The one they all have, or null when they differ. */
export const commonWithholding = (list: Withholding[]): Withholding | null =>
  new Set(list.map(({ rate }) => rate)).size === 1 ? list[0] : null

/** What each country withholds, the residence one from what the other left. */
export function withheldTaxes(
  amount: number,
  { origin, residence }: WithholdingEstimate,
  currency: string,
): { tax: WithheldTax; amount: number }[] {
  const atOrigin = roundMoney((amount * origin.rate) / 100, currency)
  const left = amount - atOrigin
  return [
    { tax: origin, amount: atOrigin },
    ...(residence
      ? [
          {
            tax: residence,
            amount: roundMoney((left * residence.rate) / 100, currency),
          },
        ]
      : []),
  ]
}

export function withheldFrom(
  amount: number | null,
  { rate, estimate }: Withholding,
  currency: string,
): number | null {
  if (amount == null || rate == null || !isRate(rate)) return null
  if (!estimate) return roundMoney((amount * rate) / 100, currency)
  return roundMoney(
    withheldTaxes(amount, estimate, currency).reduce(
      (sum, tax) => sum + tax.amount,
      0,
    ),
    currency,
  )
}

export interface DividendTotals {
  currency: string
  gross: number
  // null when it is not known for all of them
  withheld: number | null
}

/** What the included dividends add up to, in each currency they are paid in. */
export function dividendTotals(
  suggestions: DividendSuggestion[],
  drafts: DividendDrafts,
  asset: AssetWithholding,
): DividendTotals[] {
  const totals = new Map<string, DividendTotals>()
  for (const suggestion of suggestions) {
    const { ex_date, currency } = suggestion
    const draft = drafts[ex_date]
    if (!draft?.included) continue
    const total = totals.get(currency) ?? { currency, gross: 0, withheld: 0 }
    const withheld = withheldFrom(
      draft.amount,
      withholdingOf(suggestion, draft, asset),
      currency,
    )
    totals.set(currency, {
      currency,
      gross: roundMoney(total.gross + (draft.amount ?? 0), currency),
      withheld:
        total.withheld == null || withheld == null
          ? null
          : roundMoney(total.withheld + withheld, currency),
    })
  }
  return [...totals.values()]
}

export const newDividendOf = (
  suggestion: DividendSuggestion,
  draft: DividendDraft,
  asset: AssetWithholding,
): NewManualDividend => ({
  ex_date: suggestion.ex_date,
  date: draft.date,
  shares: draft.shares ?? 0,
  amount: draft.amount ?? 0,
  currency: suggestion.currency,
  retentions: withheldFrom(
    draft.amount,
    withholdingOf(suggestion, draft, asset),
    suggestion.currency,
  ),
  price: suggestion.price,
})

/** Runs ``task`` over the items, a few at a time. */
export async function forEachLimited<T>(
  items: T[],
  limit: number,
  task: (item: T) => Promise<void>,
): Promise<void> {
  const queue = [...items]
  const worker = async () => {
    for (let item = queue.shift(); item; item = queue.shift()) {
      await task(item)
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(limit, items.length) }, worker),
  )
}
