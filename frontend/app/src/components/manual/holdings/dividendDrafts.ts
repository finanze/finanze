import type {
  DividendSuggestion,
  ManualDividends,
  NewManualDividend,
} from "@/types/position"
import { localDay } from "../depositDates"
import { holdingAssetKey, roundMoney } from "./holdingUtils"
import type { HoldingTarget } from "./TradeHoldingDialog"

/** What is about to be recorded of a dividend found, as the user leaves it. */
export interface DividendDraft {
  included: boolean
  date: string
  shares: number | null
  amount: number | null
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

export const withheldFrom = (
  amount: number | null,
  rate: number | null,
  currency: string,
): number =>
  amount != null && rate != null && isRate(rate)
    ? roundMoney((amount * rate) / 100, currency)
    : 0

export interface DividendTotals {
  currency: string
  gross: number
  withheld: number
}

/** What the included dividends add up to, in each currency they are paid in. */
export function dividendTotals(
  suggestions: DividendSuggestion[],
  drafts: DividendDrafts,
  rate: number | null,
): DividendTotals[] {
  const totals = new Map<string, DividendTotals>()
  for (const { ex_date, currency } of suggestions) {
    const draft = drafts[ex_date]
    if (!draft?.included) continue
    const total = totals.get(currency) ?? { currency, gross: 0, withheld: 0 }
    totals.set(currency, {
      currency,
      gross: roundMoney(total.gross + (draft.amount ?? 0), currency),
      withheld: roundMoney(
        total.withheld + withheldFrom(draft.amount, rate, currency),
        currency,
      ),
    })
  }
  return [...totals.values()]
}

export const newDividendOf = (
  suggestion: DividendSuggestion,
  draft: DividendDraft,
  rate: number | null,
): NewManualDividend => ({
  ex_date: suggestion.ex_date,
  date: draft.date,
  shares: draft.shares ?? 0,
  amount: draft.amount ?? 0,
  currency: suggestion.currency,
  retentions: withheldFrom(draft.amount, rate, suggestion.currency),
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
