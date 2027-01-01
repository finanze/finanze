import { useEffect, useState } from "react"
import { useFinancialData } from "@/context/FinancialDataContext"
import { getHistoric } from "@/services/api"
import type { ProductType } from "@/types/position"

interface UseCompletedToggleOptions {
  productType: ProductType
  selectedEntities: string[]
  hasActive: boolean
  isVisible: boolean
}

/** Whether a page shows the button of its completed investments: always, unless
 * there is nothing active nor completed. */
export function useCompletedToggle({
  productType,
  selectedEntities,
  hasActive,
  isVisible,
}: UseCompletedToggleOptions): boolean {
  const { positionsData } = useFinancialData()
  const [hasCompleted, setHasCompleted] = useState(false)

  useEffect(() => {
    if (hasActive) return
    let cancelled = false

    // the ones without an end are still active, and they come last
    getHistoric({
      product_types: [productType],
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
      limit: 1,
      sort_by: "maturity",
      sort_order: "desc",
    })
      .then(({ entries }) =>
        entries.some(entry => Boolean(entry.effective_maturity)),
      )
      .catch(error => {
        console.error("Failed to look for completed investments", error)
        // the list itself tells the error and lets the user retry
        return true
      })
      .then(found => {
        if (!cancelled) setHasCompleted(found)
      })

    return () => {
      cancelled = true
    }
    // closing or undoing an investment changes the positions
  }, [productType, selectedEntities, hasActive, positionsData])

  return hasActive || hasCompleted || isVisible
}
