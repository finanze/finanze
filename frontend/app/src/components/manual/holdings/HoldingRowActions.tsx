import { History, Minus, Plus, ReceiptText } from "lucide-react"
import { useNavigate } from "react-router-dom"

import { useI18n } from "@/i18n"
import { Button } from "@/components/ui/Button"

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
}

export function HoldingRowActions({
  transactionIds,
  transactionsLink,
  canCompleteHistory,
  blocked,
  onBuy,
  onSell,
  onCompleteHistory,
}: HoldingRowActionsProps) {
  const { t } = useI18n()
  const navigate = useNavigate()
  const at = t.management.manualPositions.holdings.actions
  const count = transactionIds?.length ?? 0
  const blockedTitle = blocked
    ? t.management.manualPositions.holdings.trade.saveFirst
    : undefined

  return (
    <div
      className="flex flex-wrap items-center gap-x-3 gap-y-2"
      data-no-expand
      data-testid="holding-row-actions"
    >
      <Button
        size="sm"
        variant="outline"
        className="h-8 gap-1"
        onClick={onBuy}
        disabled={blocked}
        title={blockedTitle}
        data-testid="holding-buy"
      >
        <Plus className="h-3.5 w-3.5" />
        {at.buy}
      </Button>
      <Button
        size="sm"
        variant="outline"
        className="h-8 gap-1"
        onClick={onSell}
        disabled={blocked}
        title={blockedTitle}
        data-testid="holding-sell"
      >
        <Minus className="h-3.5 w-3.5" />
        {at.sell}
      </Button>
      {canCompleteHistory !== false && (
        <button
          type="button"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline disabled:cursor-not-allowed disabled:opacity-60"
          onClick={onCompleteHistory}
          disabled={blocked}
          title={blockedTitle}
          data-testid="holding-history"
        >
          <History className="h-3.5 w-3.5" />
          {at.history}
        </button>
      )}
      {transactionIds !== undefined && (
        <button
          type="button"
          className="inline-flex items-center gap-1 text-xs text-primary hover:underline disabled:cursor-default disabled:text-muted-foreground disabled:no-underline"
          onClick={() => navigate(transactionsLink)}
          disabled={count === 0}
          data-testid="holding-transactions"
        >
          <ReceiptText className="h-3.5 w-3.5" />
          {count === 0
            ? at.noTransactions
            : count === 1
              ? at.transactionsSingle
              : at.transactionsPlural.replace("{count}", String(count))}
        </button>
      )}
    </div>
  )
}
