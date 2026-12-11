import { useCallback, useEffect, useState } from "react"

import { getManualHoldingTransactions } from "@/services/api"
import type { HoldingProductType } from "@/types/position"

/** The hand-entered transactions behind each hand-kept stock or fund, by
 * entry id. Reloads when ``version`` changes. */
export function useManualHoldingTransactions(
  productType: HoldingProductType,
  version: unknown,
) {
  const [byEntry, setByEntry] = useState<Record<string, string[]>>({})

  const reload = useCallback(() => {
    let cancelled = false
    getManualHoldingTransactions(productType)
      .then(({ holdings }) => {
        if (cancelled) return
        setByEntry(
          Object.fromEntries(
            holdings.map(holding => [
              holding.entry_id,
              holding.transaction_ids,
            ]),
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
