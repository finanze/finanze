import type { ReactNode } from "react"
import { Coins, History, Minus, Plus, ReceiptText } from "lucide-react"
import { useNavigate } from "react-router-dom"

import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"

// as tall and round as the edit and delete buttons that share the row
export const HOLDING_BADGE_CLASS =
  "inline-flex h-7 items-center gap-1 rounded-full border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:bg-background"

interface HoldingRowActionsProps {
  transactionIds: string[] | undefined
  // the transactions page filtered to this holding
  transactionsLink: string
  // hidden when every share is explained and nothing is left to fill in
  canCompleteHistory?: boolean
  // trades need the saved holding, so pending edits block them
  blocked: boolean
  onBuy: () => void
  onSell: () => void
  onCompleteHistory: () => void
  // only what can pay dividends has it
  onFindDividends?: () => void
  // whether it looks for its splits too
  findsSplits?: boolean
  // the edit and delete buttons, kept at the end of the same row
  trailing?: ReactNode
}

export function HoldingRowActions({
  transactionIds,
  transactionsLink,
  canCompleteHistory,
  blocked,
  onBuy,
  onSell,
  onCompleteHistory,
  onFindDividends,
  findsSplits,
  trailing,
}: HoldingRowActionsProps) {
  const { t } = useI18n()
  const navigate = useNavigate()
  const at = t.management.manualPositions.holdings.actions
  const count = transactionIds?.length ?? 0
  const transactionsLabel =
    count === 0
      ? at.noTransactions
      : count === 1
        ? at.transactionsSingle
        : at.transactionsPlural.replace("{count}", String(count))
  const blockedTitle = blocked
    ? t.management.manualPositions.holdings.trade.saveFirst
    : undefined

  return (
    <div
      className="flex flex-wrap items-center gap-1.5"
      data-no-expand
      data-testid="holding-row-actions"
    >
      <button
        type="button"
        className={HOLDING_BADGE_CLASS}
        onClick={onBuy}
        disabled={blocked}
        title={blockedTitle}
        data-testid="holding-buy"
      >
        <Plus className="h-3.5 w-3.5" />
        {at.buy}
      </button>
      <button
        type="button"
        className={HOLDING_BADGE_CLASS}
        onClick={onSell}
        disabled={blocked}
        title={blockedTitle}
        data-testid="holding-sell"
      >
        <Minus className="h-3.5 w-3.5" />
        {at.sell}
      </button>
      {canCompleteHistory !== false && (
        <button
          type="button"
          className={HOLDING_BADGE_CLASS}
          onClick={onCompleteHistory}
          disabled={blocked}
          title={blockedTitle}
          data-testid="holding-history"
        >
          <History className="h-3.5 w-3.5" />
          {at.history}
        </button>
      )}
      {onFindDividends && (
        <button
          type="button"
          className={HOLDING_BADGE_CLASS}
          onClick={onFindDividends}
          disabled={blocked}
          title={blockedTitle}
          data-testid="holding-dividends"
        >
          <Coins className="h-3.5 w-3.5" />
          {findsSplits ? at.dividendsAndSplits : at.dividends}
        </button>
      )}
      {transactionIds !== undefined && (
        <button
          type="button"
          className={cn(
            HOLDING_BADGE_CLASS,
            "disabled:cursor-default disabled:text-muted-foreground disabled:opacity-100",
          )}
          onClick={() => navigate(transactionsLink)}
          disabled={count === 0}
          // the count alone keeps the row short, the label says what it is
          aria-label={transactionsLabel}
          title={transactionsLabel}
          data-testid="holding-transactions"
        >
          <ReceiptText className="h-3.5 w-3.5" />
          <span aria-hidden="true">{count}</span>
        </button>
      )}
      {trailing && (
        <div className="ml-auto flex items-center gap-0.5">{trailing}</div>
      )}
    </div>
  )
}
