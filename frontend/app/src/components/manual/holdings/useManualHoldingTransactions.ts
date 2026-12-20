import { useCallback, useEffect, useState } from "react"

import { getManualHoldingTransactions } from "@/services/api"
import type {
  HoldingProductType,
  ManualHoldingTransactions,
} from "@/types/position"

/** The hand-entered transactions behind each hand-kept stock, fund or coin, and
 * whether its history can still be completed, by entry id. Reloads when
 * ``version`` changes. */
export function useManualHoldingTransactions(
  productType: HoldingProductType,
  version: unknown,
) {
  const [byEntry, setByEntry] = useState<
    Record<string, ManualHoldingTransactions>
  >({})

  const reload = useCallback(() => {
    let cancelled = false
    getManualHoldingTransactions(productType)
      .then(({ holdings }) => {
        if (cancelled) return
        setByEntry(
          Object.fromEntries(
            holdings.map(holding => [holding.entry_id, holding]),
          ),
        )
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [productType])

  useEffect(() => reload(), [reload, version])

  return { byEntry, reload }
}
