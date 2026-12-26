import { useEffect, useState } from "react"

import { calculateRental } from "@/services/api"
import type { RentalAnalysis, RentalCalculationRequest } from "@/types/rental"

const TYPING_PAUSE_MS = 250

/**
 * Figures of a rental that is still being typed. The last ones stay on screen
 * while the next ones arrive, and `isUpdating` tells they no longer match.
 */
export function useRentalAnalysis(
  request: RentalCalculationRequest | null,
  initial?: RentalAnalysis | null,
): {
  analysis: RentalAnalysis | null
  isUpdating: boolean
} {
  const body = request ? JSON.stringify(request) : null
  const [result, setResult] = useState<{
    body: string
    analysis: RentalAnalysis | null
  } | null>(null)

  useEffect(() => {
    if (!body) {
      setResult(null)
      return
    }
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const analysis = await calculateRental(JSON.parse(body))
        if (!cancelled) setResult({ body, analysis })
      } catch (error) {
        console.error("Error calculating the rental:", error)
        if (!cancelled) setResult({ body, analysis: null })
      }
    }, TYPING_PAUSE_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [body])

  return {
    analysis: (result ? result.analysis : initial) ?? null,
    isUpdating: body !== null && result?.body !== body,
  }
}
