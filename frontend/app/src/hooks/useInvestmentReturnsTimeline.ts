import { useCallback, useEffect, useState } from "react"

import { getGainsTimeline } from "@/services/api"
import type { GainsTimeline } from "@/types/gainsTimeline"
import { ProductType } from "@/types/position"

interface CacheEntry {
  currency: string
  source: unknown
  timeline?: GainsTimeline
  promise?: Promise<GainsTimeline>
}

// The full history is costly to build, so it is kept for the session and only
// refreshed when the positions it was computed from change.
let cacheEntry: CacheEntry | null = null

function readCached(currency: string, source: unknown): GainsTimeline | null {
  if (cacheEntry?.currency !== currency || cacheEntry.source !== source) {
    return null
  }
  return cacheEntry.timeline ?? null
}

function loadReturnsTimeline(
  currency: string,
  source: unknown,
): Promise<GainsTimeline> {
  if (
    cacheEntry?.currency === currency &&
    cacheEntry.source === source &&
    cacheEntry.promise
  ) {
    return cacheEntry.promise
  }

  const entry: CacheEntry = { currency, source }
  entry.promise = getGainsTimeline({
    assets: [
      { product_type: ProductType.STOCK_ETF },
      { product_type: ProductType.FUND },
    ],
    base_currency: currency,
    calculation_mode: "HYBRID",
  }).then(
    timeline => {
      if (cacheEntry === entry) {
        entry.timeline = timeline
        entry.promise = undefined
      }
      return timeline
    },
    error => {
      if (cacheEntry === entry) cacheEntry = null
      throw error
    },
  )
  cacheEntry = entry
  return entry.promise
}

export function clearInvestmentReturnsCache() {
  cacheEntry = null
}

interface ReturnsState {
  currency: string
  source: unknown
  timeline: GainsTimeline | null
  loading: boolean
  failed: boolean
}

export interface InvestmentReturnsTimelineState {
  timeline: GainsTimeline | null
  isLoading: boolean
  hasError: boolean
  retry: () => void
}

/**
 * Full gains history of stocks, ETFs and funds, requested only once `enabled`
 * becomes true. `source` identifies the positions it reflects.
 */
export function useInvestmentReturnsTimeline(
  enabled: boolean,
  currency: string,
  source: unknown,
): InvestmentReturnsTimelineState {
  const [retryVersion, setRetryVersion] = useState(0)
  const [state, setState] = useState<ReturnsState | null>(() => {
    const cached = readCached(currency, source)
    return cached
      ? { currency, source, timeline: cached, loading: false, failed: false }
      : null
  })

  useEffect(() => {
    if (!enabled) return

    const cached = readCached(currency, source)
    if (cached) {
      setState({
        currency,
        source,
        timeline: cached,
        loading: false,
        failed: false,
      })
      return
    }

    let cancelled = false
    // keeps showing the previous history while a refreshed one loads
    setState(previous => ({
      currency,
      source,
      timeline: previous?.currency === currency ? previous.timeline : null,
      loading: true,
      failed: false,
    }))
    loadReturnsTimeline(currency, source)
      .then(timeline => {
        if (cancelled) return
        setState({ currency, source, timeline, loading: false, failed: false })
      })
      .catch(() => {
        if (cancelled) return
        setState(previous => ({
          currency,
          source,
          timeline: previous?.currency === currency ? previous.timeline : null,
          loading: false,
          failed: true,
        }))
      })

    return () => {
      cancelled = true
    }
  }, [enabled, currency, source, retryVersion])

  const retry = useCallback(() => setRetryVersion(version => version + 1), [])
  const isCurrent = state?.currency === currency && state.source === source

  return {
    timeline: state?.currency === currency ? state.timeline : null,
    isLoading: enabled && (!isCurrent || Boolean(state?.loading)),
    hasError: enabled && isCurrent && Boolean(state?.failed),
    retry,
  }
}
