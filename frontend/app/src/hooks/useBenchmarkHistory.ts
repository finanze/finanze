import { useCallback, useEffect, useState } from "react"

import { getBenchmarkHistory } from "@/services/api"
import type {
  BenchmarkCurrency,
  BenchmarkHistory,
  BenchmarkId,
} from "@/types/benchmark"
import { isBenchmarkCurrency } from "@/utils/benchmarkComparison"

interface CacheEntry {
  data?: BenchmarkHistory
  fetchedAt?: number
  promise?: Promise<BenchmarkHistory>
}

const FRESH_TTL_MS = 6 * 60 * 60 * 1000
const STALE_TTL_MS = 5 * 60 * 1000

const cache = new Map<string, CacheEntry>()

function getCacheKey(
  id: BenchmarkId,
  currency: BenchmarkCurrency,
  from?: string,
  to?: string,
): string {
  return [id, currency, from ?? "", to ?? ""].join("|")
}

function isUsable(entry: CacheEntry | undefined): entry is CacheEntry & {
  data: BenchmarkHistory
} {
  if (!entry?.data || entry.fetchedAt == null) return false
  const ttl = entry.data.stale ? STALE_TTL_MS : FRESH_TTL_MS
  return Date.now() - entry.fetchedAt < ttl
}

// A full-history response also serves any narrower range, since the
// comparison only reads the benchmark points up to each portfolio date.
function readCached(
  id: BenchmarkId,
  currency: BenchmarkCurrency,
  from?: string,
  to?: string,
): BenchmarkHistory | null {
  const exact = cache.get(getCacheKey(id, currency, from, to))
  if (isUsable(exact)) return exact.data
  const full = cache.get(getCacheKey(id, currency))
  if (isUsable(full)) return full.data
  return null
}

function loadBenchmarkHistory(
  id: BenchmarkId,
  currency: BenchmarkCurrency,
  from?: string,
  to?: string,
): Promise<BenchmarkHistory> {
  const key = getCacheKey(id, currency, from, to)
  const existing = cache.get(key)
  if (existing?.promise) return existing.promise

  const promise = getBenchmarkHistory(id, currency, from, to).then(
    data => {
      cache.set(key, { data, fetchedAt: Date.now() })
      return data
    },
    error => {
      cache.delete(key)
      throw error
    },
  )
  cache.set(key, { ...existing, promise })
  return promise
}

export function clearBenchmarkHistoryCache() {
  cache.clear()
}

function getErrorCode(error: unknown): string {
  if (error && typeof error === "object" && "code" in error) {
    const code = (error as { code?: unknown }).code
    if (typeof code === "string") return code
  }
  return "UNEXPECTED_ERROR"
}

export interface BenchmarkHistoryState {
  data: BenchmarkHistory | null
  isLoading: boolean
  error: string | null
  retry: () => void
}

interface LoadedState {
  key: string | null
  data: BenchmarkHistory | null
  error: string | null
}

export function useBenchmarkHistory(
  id: BenchmarkId | null,
  currency: string,
  from?: string,
  to?: string,
): BenchmarkHistoryState {
  const benchmarkCurrency = isBenchmarkCurrency(currency) ? currency : null
  const key =
    id && benchmarkCurrency
      ? getCacheKey(id, benchmarkCurrency, from, to)
      : null
  const [retryVersion, setRetryVersion] = useState(0)
  const [state, setState] = useState<LoadedState>(() => ({
    key,
    data:
      id && benchmarkCurrency
        ? readCached(id, benchmarkCurrency, from, to)
        : null,
    error: null,
  }))

  useEffect(() => {
    if (!id || !benchmarkCurrency || !key) return

    const cached = readCached(id, benchmarkCurrency, from, to)
    if (cached) {
      setState({ key, data: cached, error: null })
      return
    }

    let cancelled = false
    setState({ key, data: null, error: null })
    loadBenchmarkHistory(id, benchmarkCurrency, from, to)
      .then(data => {
        if (!cancelled) setState({ key, data, error: null })
      })
      .catch(error => {
        if (!cancelled)
          setState({ key, data: null, error: getErrorCode(error) })
      })

    return () => {
      cancelled = true
    }
  }, [id, benchmarkCurrency, from, to, key, retryVersion])

  const retry = useCallback(() => setRetryVersion(version => version + 1), [])
  const isCurrent = key !== null && state.key === key

  return {
    data: isCurrent ? state.data : null,
    error: isCurrent ? state.error : null,
    isLoading:
      key !== null && (!isCurrent || (state.data == null && !state.error)),
    retry,
  }
}
