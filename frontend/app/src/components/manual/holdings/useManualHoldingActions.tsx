import { useCallback, useEffect, useState } from "react"

import { useI18n } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import {
  ProductType,
  type HoldingProductType,
  type HoldingTradeKind,
  type EntitiesPosition,
  type ManualTransactionChanges,
  type SavedEntryIds,
} from "@/types/position"
import { DataSource } from "@/types"
import { useManualPositions } from "../ManualPositionsManager"
import { useTransactionChangesToast } from "../useTransactionChangesToast"
import { CompleteHistoryDialog } from "./CompleteHistoryDialog"
import { DeleteHoldingDialog } from "./DeleteHoldingDialog"
import { FindDividendsDialog } from "./FindDividendsDialog"
import { TradeHoldingDialog, type HoldingTarget } from "./TradeHoldingDialog"
import { useManualHoldingTransactions } from "./useManualHoldingTransactions"
import { canSplit, holdingAssetKey } from "./holdingUtils"

export interface HoldingDraftLike {
  originalId?: string
  entityId: string
  entityName: string
  name: string
  isin?: string | null
  ticker?: string | null
  // STOCK or ETF, for stocks
  type?: string | null
  // of a fund or an ETF
  issuer?: string | null
  // coins
  symbol?: string | null
  contract_address?: string | null
  provider?: string | null
  providerId?: string | null
  // what its trades are in, as its values here
  currency: string
  shares: number
  market_value?: number | null
  initial_investment?: number | null
}

interface HoldingEntryLike {
  id: string
  name: string
  isin?: string | null
  ticker?: string | null
}

/** The targets once one of them was saved, which gives a new id to it and to
 * the others of its entity. */
function withChanged(
  targets: HoldingTarget[],
  target: HoldingTarget,
  entryIds: SavedEntryIds = {},
) {
  const saved = (other: HoldingTarget) => ({
    ...other,
    entryId: entryIds[other.entryId] ?? other.entryId,
  })
  return { targets: targets.map(saved), changed: saved(target) }
}

/** The target with the id it has now: a save made elsewhere, as when the quotes
 * are updated, gives new ones to every holding of the entity. */
function withCurrentId(
  target: HoldingTarget,
  positionsData: EntitiesPosition | null,
): HoldingTarget {
  const entries = (positionsData?.positions[target.entityId] ?? [])
    .filter(position => position.source === DataSource.MANUAL)
    .flatMap(({ products }) => {
      const product = products[target.productType] as
        { entries?: HoldingEntryLike[] } | undefined
      return product?.entries ?? []
    })
  if (entries.some(({ id }) => id === target.entryId)) return target
  const key = holdingAssetKey(target.productType, target)
  const saved = entries.find(
    entry => holdingAssetKey(target.productType, entry) === key,
  )
  return saved ? { ...target, entryId: saved.id } : target
}

/** Buy, sell, complete the history of and delete the hand-kept stocks, funds
 * or coins of a page, and find their dividends, with the dialogs for it. */
export function useManualHoldingActions(
  productType: HoldingProductType,
  // the manager of the holdings, when the page sits inside another one
  manager?: ReturnType<typeof useManualPositions>,
  // a save gives the holding a new id; the page moves what it keeps by id
  onEntryMoved?: (from: string, to: string) => void,
) {
  const { t } = useI18n()
  const { positionsData, refreshEntity } = useFinancialData()
  const showTransactionChanges = useTransactionChangesToast()
  const ambient = useManualPositions()
  const { removeByOriginalId, isEditMode, isQuickMode, hasLocalChanges } =
    manager ?? ambient
  const ht = t.management.manualPositions.holdings
  // trades work on the saved holding, so unsaved edits have to go first
  const blocked = isEditMode && !isQuickMode && hasLocalChanges
  const { byEntry, reload } = useManualHoldingTransactions(
    productType,
    positionsData,
  )

  const [trade, setTrade] = useState<{
    target: HoldingTarget
    kind: HoldingTradeKind
  } | null>(null)
  const [history, setHistory] = useState<HoldingTarget | null>(null)
  const [deleting, setDeleting] = useState<HoldingTarget | null>(null)
  const [dividends, setDividends] = useState<{
    targets: HoldingTarget[]
    changed: HoldingTarget | null
  } | null>(null)

  useEffect(() => {
    setDividends(current => {
      if (!current) return current
      const targets = current.targets.map(target =>
        withCurrentId(target, positionsData),
      )
      return targets.every((target, i) => target === current.targets[i])
        ? current
        : { ...current, targets }
    })
  }, [positionsData])

  const targetOf = useCallback(
    (draft: HoldingDraftLike): HoldingTarget | null =>
      draft.originalId
        ? {
            entityId: draft.entityId,
            entityName: draft.entityName,
            productType,
            entryId: draft.originalId,
            name: draft.name,
            isin: draft.isin ?? null,
            ticker: draft.ticker ?? null,
            equityType:
              productType === ProductType.STOCK_ETF
                ? (draft.type ?? null)
                : null,
            issuer: draft.issuer ?? null,
            symbol: draft.symbol ?? null,
            contractAddress: draft.contract_address ?? null,
            provider: draft.provider ?? null,
            providerId: draft.providerId ?? null,
            currency: draft.currency,
            shares: Number(draft.shares) || 0,
            marketValue: Number(draft.market_value ?? 0),
            initialInvestment: Number(draft.initial_investment ?? 0),
          }
        : null,
    [productType],
  )

  const done = useCallback(
    (
      target: HoldingTarget,
      message: string,
      changes: ManualTransactionChanges,
      entryId?: string | null,
    ) => {
      if (entryId && entryId !== target.entryId) {
        onEntryMoved?.(target.entryId, entryId)
      }
      showTransactionChanges(message, changes)
      refreshEntity(target.entityId)
      reload()
    },
    [onEntryMoved, refreshEntity, reload, showTransactionChanges],
  )

  const dialogs = (
    <>
      <FindDividendsDialog
        targets={dividends?.targets ?? null}
        changed={dividends?.changed ?? null}
        onClose={() => setDividends(null)}
        onCompleteHistory={setHistory}
        onRecorded={(targets, changes) => {
          showTransactionChanges(ht.dividends.recorded, changes)
          new Set(targets.map(target => target.entityId)).forEach(entityId =>
            refreshEntity(entityId),
          )
          reload()
        }}
        onSplitApplied={(target, { entry_ids, transactions }) => {
          done(
            target,
            ht.splits.applied,
            transactions,
            entry_ids[target.entryId],
          )
          setDividends(
            current =>
              current && withChanged(current.targets, target, entry_ids),
          )
        }}
      />
      <TradeHoldingDialog
        target={trade?.target ?? null}
        kind={trade?.kind ?? "BUY"}
        onClose={() => setTrade(null)}
        onTraded={result => {
          if (!trade) return
          done(
            trade.target,
            result.kind === "REWARD"
              ? ht.trade.rewarded
              : result.kind === "BUY"
                ? ht.trade.bought
                : ht.trade.sold,
            result.transactions,
            result.entry_id,
          )
        }}
      />
      <CompleteHistoryDialog
        target={history}
        onClose={() => setHistory(null)}
        onRecorded={result => {
          if (history) {
            done(
              history,
              ht.history.recorded,
              result.transactions,
              result.entry_id,
            )
            setDividends(
              current =>
                current &&
                withChanged(current.targets, history, result.entry_ids),
            )
          }
        }}
      />
      <DeleteHoldingDialog
        target={deleting}
        canSell={!blocked}
        onClose={() => setDeleting(null)}
        onSold={result => {
          if (deleting) done(deleting, ht.trade.sold, result.transactions)
        }}
        onDelete={discardTransactions => {
          const target = deleting
          setDeleting(null)
          if (!target) return
          removeByOriginalId(target.entryId, {
            discardTransactions,
            addedByMistake: true,
          })
        }}
      />
    </>
  )

  return {
    blocked,
    findsSplits: canSplit(productType),
    transactionsOf: (entryId?: string) =>
      entryId ? (byEntry[entryId]?.transaction_ids ?? []) : undefined,
    // false once every share is explained and nothing is left to fill in
    canCompleteHistoryOf: (entryId?: string) =>
      entryId ? byEntry[entryId]?.can_complete_history : undefined,
    // the transactions page filtered to this holding, complete and shareable
    transactionsLinkOf: (draft: HoldingDraftLike) => {
      const params = new URLSearchParams({
        entity: draft.entityId,
        holding: `${productType}:${holdingAssetKey(productType, {
          name: draft.name,
          isin: draft.isin,
          ticker: draft.ticker,
          symbol: draft.symbol,
          contractAddress: draft.contract_address,
        })}`,
        holding_name: draft.name,
      })
      return `/transactions?${params.toString()}`
    },
    openTrade: (draft: HoldingDraftLike, kind: HoldingTradeKind) => {
      const target = targetOf(draft)
      if (target) setTrade({ target, kind })
    },
    openHistory: (draft: HoldingDraftLike) => setHistory(targetOf(draft)),
    openDividends: (drafts: HoldingDraftLike[]) => {
      const targets = drafts.map(targetOf).filter(target => target !== null)
      if (targets.length > 0) setDividends({ targets, changed: null })
    },
    openDelete: (draft: HoldingDraftLike) => {
      const target = targetOf(draft)
      if (target) setDeleting(target)
      return target !== null
    },
    dialogs,
  }
}
