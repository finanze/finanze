import { useEffect, useMemo } from "react"

import { useSessionState } from "@/context/CalculationsContext"

const TYPING_PAUSE_MS = 250

interface Result<Analysis> {
  body: string
  analysis: Analysis | null
}

export interface CalculationFigures<Analysis> {
  /** Undefined until the first answer arrives, null when it failed. */
  analysis: Analysis | null | undefined
  isUpdating: boolean
}

/**
 * Figures of what is still being typed, by id. The last ones stay on screen
 * while the next ones arrive, and `isUpdating` tells they no longer match. Where
 * there is no request there are no figures. With a session key they are still
 * there after leaving the page.
 */
export function useCalculationFigures<Request, Analysis>(
  requests: Record<string, Request | null>,
  calculate: (request: Request) => Promise<Analysis>,
  sessionKey: string | null = null,
): Record<string, CalculationFigures<Analysis>> {
  const wanted = JSON.stringify(
    Object.entries(requests).flatMap(([id, request]) =>
      request ? [[id, JSON.stringify(request)]] : [],
    ),
  )
  const [results, setResults] = useSessionState<
    Record<string, Result<Analysis>>
  >(sessionKey, {})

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

    const answer = async (body: string): Promise<Result<Analysis>> => {
      try {
        return { body, analysis: await calculate(JSON.parse(body)) }
      } catch (error) {
        console.error("Error calculating:", error)
        return { body, analysis: null }
      }
    }

    let cancelled = false
    const timer = setTimeout(async () => {
      const answers = await Promise.all(
        pending.map(async ([id, body]) => [id, await answer(body)]),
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
