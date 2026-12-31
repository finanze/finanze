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

export const ALTERNATIVE_CATEGORY_COLORS: Record<AlternativeCategory, string> =
  {
    [AlternativeCategory.STARTUP]: "#3b82f6",
    [AlternativeCategory.AUDIOVISUAL]: "#f97316",
    [AlternativeCategory.ENERGY]: "#10b981",
    [AlternativeCategory.COLLECTIBLE]: "#8b5cf6",
    [AlternativeCategory.OTHER]: "#6b7280",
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
  category: AlternativeCategory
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

export function toAlternativeHolding(
  detail: HeldAlternative,
  owner: HoldingOwner,
  record?: AlternativeEntry,
): AlternativeHolding {
  const pending = detail.pending_amount ?? detail.amount
  const value = isStake(detail) ? (detail.market_value ?? pending) : pending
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
    purchaseRecorded: (record?.related_txs ?? []).some(
      tx => tx.type === "INVESTMENT",
    ),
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
