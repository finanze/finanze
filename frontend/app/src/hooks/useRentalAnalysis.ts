import { useEffect, useMemo } from "react"

import { useSessionState } from "@/context/CalculationsContext"
import { calculateRental } from "@/services/api"
import type { RentalAnalysis, RentalCalculationRequest } from "@/types/rental"

const TYPING_PAUSE_MS = 250

interface Result {
  body: string
  analysis: RentalAnalysis | null
}

export interface RentalFigures {
  /** Undefined until the first answer arrives, null when it failed. */
  analysis: RentalAnalysis | null | undefined
  isUpdating: boolean
}

const calculate = async (body: string): Promise<Result> => {
  try {
    return { body, analysis: await calculateRental(JSON.parse(body)) }
  } catch (error) {
    console.error("Error calculating the rental:", error)
    return { body, analysis: null }
  }
}

/**
 * Figures of the rentals that are still being typed, by id. The last ones stay
 * on screen while the next ones arrive, and `isUpdating` tells they no longer
 * match. A rental without request has no figures. With a session key they are
 * still there after leaving the page.
 */
export function useRentalAnalyses(
  requests: Record<string, RentalCalculationRequest | null>,
  sessionKey: string | null = null,
): Record<string, RentalFigures> {
  const wanted = JSON.stringify(
    Object.entries(requests).flatMap(([id, request]) =>
      request ? [[id, JSON.stringify(request)]] : [],
    ),
  )
  const [results, setResults] = useSessionState<Record<string, Result>>(
    sessionKey,
    {},
  )

  useEffect(() => {
    const bodies: [string, string][] = JSON.parse(wanted)
    setResults(previous =>
      Object.keys(previous).every(id => bodies.some(([key]) => key === id))
        ? previous
        : Object.fromEntries(
            bodies.flatMap(([id]) =>
              previous[id] ? [[id, previous[id]]] : [],
            ),
          ),
    )

    const pending = bodies.filter(([id, body]) => results[id]?.body !== body)
    if (pending.length === 0) return

    let cancelled = false
    const timer = setTimeout(async () => {
      const answers = await Promise.all(
        pending.map(async ([id, body]) => [id, await calculate(body)]),
      )
      if (!cancelled) {
        setResults(previous => ({
          ...previous,
          ...Object.fromEntries(answers),
        }))
      }
    }, TYPING_PAUSE_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [wanted])

  return useMemo(
    () =>
      Object.fromEntries(
        (JSON.parse(wanted) as [string, string][]).map(([id, body]) => [
          id,
          {
            analysis: results[id]?.analysis,
            isUpdating: results[id]?.body !== body,
          },
        ]),
      ),
    [wanted, results],
  )
}

/** Figures of a single rental, `initial` until the first ones arrive. */
export function useRentalAnalysis(
  request: RentalCalculationRequest | null,
  initial?: RentalAnalysis | null,
): {
  analysis: RentalAnalysis | null
  isUpdating: boolean
} {
  const figures = useRentalAnalyses({ rental: request }).rental
  return {
    analysis:
      (figures?.analysis === undefined ? initial : figures.analysis) ?? null,
    isUpdating: figures?.isUpdating ?? false,
  }
}
