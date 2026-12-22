import { useCallback } from "react"
import { useNavigate } from "react-router-dom"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import type { ManualTransactionChanges } from "@/types/position"

const ACTION_TOAST_DURATION_MS = 8000

// more ids than these make an address too long to be asked for
const MAX_LINKED_IDS = 100

export function transactionsLink(ids: string[]): string {
  if (ids.length > MAX_LINKED_IDS) return "/transactions"
  const params = new URLSearchParams()
  ids.forEach(id => params.append("id", id))
  return `/transactions?${params.toString()}`
}

/** Confirms a save that also changed transactions, with a shortcut to them. */
export function useTransactionChangesToast() {
  const { t } = useI18n()
  const { showToast } = useAppContext()
  const navigate = useNavigate()

  return useCallback(
    (message: string, changes: ManualTransactionChanges | null | undefined) => {
      const tt = t.management.manualPositions.toasts
      const visible = [...(changes?.created ?? []), ...(changes?.updated ?? [])]
      const parts = [
        [changes?.created.length ?? 0, tt.transactionsCreated],
        [changes?.updated.length ?? 0, tt.transactionsUpdated],
        [changes?.deleted.length ?? 0, tt.transactionsDeleted],
      ] as const
      const details = parts
        .filter(([count]) => count > 0)
        .map(([count, labels]) =>
          (count === 1 ? labels.single : labels.plural).replace(
            "{count}",
            String(count),
          ),
        )
      if (details.length === 0) {
        showToast(message, "success")
        return
      }
      showToast(
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            {message.replace(/\.\s*$/, "")} · {details.join(" · ")}
          </span>
          {visible.length > 0 && (
            <button
              type="button"
              data-testid="toast-view-transactions"
              className="rounded-md border border-current px-2 py-0.5 text-xs font-medium"
              onClick={() => navigate(transactionsLink(visible))}
            >
              {tt.viewTransactions}
            </button>
          )}
        </span>,
        "success",
        { duration: ACTION_TOAST_DURATION_MS },
      )
    },
    [navigate, showToast, t],
  )
}
