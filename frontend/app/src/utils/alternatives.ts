import { DataSource } from "@/types"
import type { AlternativeEntry } from "@/types/historic"
import {
  AlternativeCategory,
  AlternativeState,
  AlternativeStructure,
  AlternativeValueSource,
  type AlternativeDetail,
  type AlternativeInfo,
  type AlternativeValuation,
} from "@/types/position"
import type { BaseInvestmentTx } from "@/types/transactions"

const CATEGORY_COLORS = new Map<string, string>([
  [AlternativeCategory.STARTUP, "#3b82f6"],
  [AlternativeCategory.AUDIOVISUAL, "#f97316"],
  [AlternativeCategory.ENERGY, "#10b981"],
  [AlternativeCategory.COLLECTIBLE, "#8b5cf6"],
])
const NAMED_CATEGORY_COLORS = ["#ec4899", "#a16207", "#0891b2", "#be123c"]
const OTHER_COLOR = "#6b7280"

const KNOWN_CATEGORIES = new Set<string>(Object.values(AlternativeCategory))

/** Whether it is one of the fixed ones and not a name given by the user. */
export const isKnownCategory = (category: string) =>
  KNOWN_CATEGORIES.has(category)

// "Farm land" and "farm land" are the same one
const categoryKey = (category: string) =>
  isKnownCategory(category) ? category : category.toLowerCase()

/** The color of each category. The ones named by the user take what is left of
 * the palette, those of the first group before the rest. */
export function categoryColors(
  ...groups: string[][]
): (category: string) => string {
  const named = groups.flatMap(group =>
    group
      .filter(category => !isKnownCategory(category))
      .map(categoryKey)
      .sort(),
  )
  const colors = new Map(CATEGORY_COLORS)
  ;[...new Set(named)].forEach((key, index) =>
    colors.set(key, NAMED_CATEGORY_COLORS[index] ?? OTHER_COLOR),
  )
  return category => colors.get(categoryKey(category)) ?? OTHER_COLOR
}

/** What is held of each category, from the most to the least. */
export function valueByCategory(
  holdings: { category: string; value: number }[],
): { category: string; value: number }[] {
  const totals = new Map<string, { category: string; value: number }>()
  holdings.forEach(({ category, value }) => {
    const key = categoryKey(category)
    const total = totals.get(key)
    totals.set(key, {
      category: total?.category ?? category,
      value: (total?.value ?? 0) + value,
    })
  })
  return [...totals.values()]
    .filter(({ value }) => value > 0)
    .sort((a, b) => b.value - a.value)
}

export interface AlternativeContribution {
  id: string
  date: string
  amount: number
}

/** An alternative investment the user still holds, as the page shows it.
 * Amounts come in its own currency. */
export interface AlternativeHolding {
  id: string
  key: string | null
  name: string
  entity: string
  entityId: string | null
  entityAccountId: string | null
  structure: AlternativeStructure
  category: string
  state: AlternativeState
  source: DataSource
  currency: string
  invested: number
  pending: number
  value: number
  /** Money that came back so far: capital, sales and interests. */
  collected: number
  valued: boolean
  valueDate: string | null
  start: string
  maturity: string | null
  interestRate: number | null
  expectedProfit: number | null
  info: AlternativeInfo | null
  valuations: AlternativeValuation[]
  payments: BaseInvestmentTx[]
  /** What was put in and when, the last first. */
  contributions: AlternativeContribution[]
  /** Whether the movement of its purchase exists already. */
  purchaseRecorded: boolean
}

export interface HoldingOwner {
  entity: string
  entityId: string | null
  entityAccountId: string | null
}

type HeldAlternative = Omit<AlternativeDetail, "id" | "source"> & {
  id?: string | null
  source?: DataSource | null
}

const PAYMENT_TX_TYPES = new Set<string>([
  "REPAYMENT",
  "SELL",
  "INTEREST",
  "DIVIDEND",
])

export const isStake = (holding: { structure: AlternativeStructure }) =>
  holding.structure === AlternativeStructure.EQUITY

const movementsKey = (
  entityId: string | null | undefined,
  accountId: string | null | undefined,
  name: string,
) => `${entityId ?? ""}|${accountId ?? ""}|${name.trim().toLowerCase()}`

/** What was paid back so far by each investment still held, whose record is
 * found by its own key when kept by hand and by its name otherwise. */
export function indexOngoingEntries(
  entries: AlternativeEntry[],
): Map<string, AlternativeEntry> {
  const index = new Map<string, AlternativeEntry>()
  entries.forEach(entry => {
    if (entry.effective_maturity) return
    index.set(
      entry.manual_key ??
        movementsKey(entry.entity.id, entry.entity_account_id, entry.name),
      entry,
    )
  })
  return index
}

export function findOngoingEntry(
  index: Map<string, AlternativeEntry>,
  detail: Pick<HeldAlternative, "key" | "name" | "source">,
  owner: HoldingOwner,
): AlternativeEntry | undefined {
  if (detail.source === DataSource.MANUAL) {
    return detail.key ? index.get(`alternative:${detail.key}`) : undefined
  }
  return index.get(
    movementsKey(owner.entityId, owner.entityAccountId, detail.name),
  )
}

/** Money that came back: the capital its movements or its pending amount tell,
 * whichever is more, and the interests, once fees and taxes are taken out. */
export function collectedOf(
  invested: number,
  pending: number,
  record?: Pick<AlternativeEntry, "returned" | "interests" | "net_return">,
): number {
  const recovered = Math.max(invested - pending, 0)
  if (!record) return recovered
  const capital = (record.returned ?? 0) - (record.interests ?? 0)
  const extras = (record.net_return ?? 0) - capital
  return Math.max(recovered, capital) + extras
}

/** The purchases of an investment. What they do not explain of its cost was
 * paid when it was made. */
function contributionsOf(
  detail: HeldAlternative,
  purchases: BaseInvestmentTx[],
  invested: number,
): AlternativeContribution[] {
  const known = purchases
    .filter(tx => tx.currency === detail.currency)
    .map(({ id, date, amount }) => ({ id, date, amount }))
  const rest = invested - known.reduce((total, { amount }) => total + amount, 0)
  if (rest > 0.005) known.push({ id: "", date: detail.start, amount: rest })
  return known.sort((a, b) => (a.date < b.date ? 1 : -1))
}

export function toAlternativeHolding(
  detail: HeldAlternative,
  owner: HoldingOwner,
  record?: AlternativeEntry,
): AlternativeHolding {
  const pending = detail.pending_amount ?? detail.amount
  const value = isStake(detail) ? (detail.market_value ?? pending) : pending
  const purchases = (record?.related_txs ?? []).filter(
    tx => tx.type === "INVESTMENT",
  )
  return {
    id: detail.id ?? "",
    key: detail.key ?? null,
    name: detail.name,
    ...owner,
    structure: detail.structure,
    category: detail.category,
    state: detail.state ?? AlternativeState.ACTIVE,
    source: detail.source ?? DataSource.REAL,
    currency: detail.currency,
    invested: detail.amount,
    pending,
    value,
    collected: collectedOf(detail.amount, pending, record),
    valued:
      isStake(detail) &&
      detail.value_source === AlternativeValueSource.VALUATION,
    valueDate: detail.value_date ?? null,
    start: detail.start,
    maturity: detail.maturity ?? null,
    interestRate: detail.interest_rate ?? null,
    expectedProfit:
      detail.profitability != null ? pending * detail.profitability : null,
    info: detail.info ?? null,
    valuations: [...(detail.valuations ?? [])].sort((a, b) =>
      a.date < b.date ? 1 : -1,
    ),
    payments: (record?.related_txs ?? [])
      .filter(tx => PAYMENT_TX_TYPES.has(tx.type))
      .sort((a, b) => (a.date < b.date ? 1 : -1)),
    contributions: contributionsOf(
      detail,
      purchases,
      // both change together, but the record is read a moment later
      record?.invested ?? detail.amount,
    ),
    purchaseRecorded: purchases.length > 0,
  }
}

export const gainOf = ({
  value,
  collected,
  invested,
}: Pick<AlternativeHolding, "value" | "collected" | "invested">) =>
  value + collected - invested

/** Times the invested money is worth, counting what already came back. */
export function multipleOf(
  value: number,
  collected: number,
  invested: number,
): number | null {
  return invested > 0 ? (value + collected) / invested : null
}

/** How many times the company is worth what it was when the stake was bought. */
export function companyMultiple(info?: AlternativeInfo | null): number | null {
  const before = info?.entry_company_value ?? 0
  const now = info?.company_value ?? 0
  if (before <= 0 || now <= 0 || before === now) return null
  return now / before
}

/** The state of a finished investment, named after how it ended. */
export function closedStateOf(
  entry: Pick<AlternativeEntry, "state" | "structure">,
): string | null {
  const stake = entry.structure === AlternativeStructure.EQUITY
  switch (entry.state) {
    case "COMPLETED":
      return stake ? AlternativeState.SOLD : AlternativeState.REPAID
    case "DEFAULTED":
      return stake ? AlternativeState.FAILED : "DEFAULTED"
    default:
      return entry.state ?? null
  }
}
