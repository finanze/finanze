import { useCallback, useState } from "react"

import { useI18n } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import type {
  HoldingProductType,
  HoldingTradeKind,
  ManualTransactionChanges,
} from "@/types/position"
import { useManualPositions } from "../ManualPositionsManager"
import { useTransactionChangesToast } from "../useTransactionChangesToast"
import { CompleteHistoryDialog } from "./CompleteHistoryDialog"
import { DeleteHoldingDialog } from "./DeleteHoldingDialog"
import { TradeHoldingDialog, type HoldingTarget } from "./TradeHoldingDialog"
import { useManualHoldingTransactions } from "./useManualHoldingTransactions"
import { holdingAssetKey } from "./holdingUtils"

export interface HoldingDraftLike {
  originalId?: string
  entityId: string
  entityName: string
  name: string
  isin?: string | null
  ticker?: string | null
  currency: string
  shares: number
  market_value?: number | null
  initial_investment?: number | null
}

/** Buy, sell, complete the history of and delete the hand-kept stocks or
 * funds of a page, with the dialogs for it. */
export function useManualHoldingActions(
  productType: HoldingProductType,
  // the manager of the holdings, when the page sits inside another one
  manager?: ReturnType<typeof useManualPositions>,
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

  const targetOf = useCallback(
    (draft: HoldingDraftLike): HoldingTarget | null =>
      draft.originalId
        ? {
            entityId: draft.entityId,
            entityName: draft.entityName,
            productType,
            entryId: draft.originalId,
            name: draft.name,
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
    ) => {
      showTransactionChanges(message, changes)
      refreshEntity(target.entityId)
      reload()
    },
    [refreshEntity, reload, showTransactionChanges],
  )

  const dialogs = (
    <>
      <TradeHoldingDialog
        target={trade?.target ?? null}
        kind={trade?.kind ?? "BUY"}
        onClose={() => setTrade(null)}
        onTraded={result => {
          if (!trade) return
          done(
            trade.target,
            result.kind === "BUY" ? ht.trade.bought : ht.trade.sold,
            result.transactions,
          )
        }}
      />
      <CompleteHistoryDialog
        target={history}
        onClose={() => setHistory(null)}
        onRecorded={changes => {
          if (history) done(history, ht.history.recorded, changes)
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
    transactionsOf: (entryId?: string) =>
      entryId ? (byEntry[entryId] ?? []) : undefined,
    // the transactions page filtered to this holding, complete and shareable
    transactionsLinkOf: (draft: HoldingDraftLike) => {
      const params = new URLSearchParams({
        entity: draft.entityId,
        holding: `${productType}:${holdingAssetKey(
          productType,
          draft.isin,
          draft.ticker,
          draft.name,
        )}`,
        holding_name: draft.name,
      })
      return `/transactions?${params.toString()}`
    },
    openTrade: (draft: HoldingDraftLike, kind: HoldingTradeKind) => {
      const target = targetOf(draft)
      if (target) setTrade({ target, kind })
    },
    openHistory: (draft: HoldingDraftLike) => setHistory(targetOf(draft)),
    openDelete: (draft: HoldingDraftLike) => {
      const target = targetOf(draft)
      if (target) setDeleting(target)
      return target !== null
    },
    dialogs,
  }
}
