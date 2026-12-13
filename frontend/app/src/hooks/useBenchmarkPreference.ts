import { useSyncExternalStore } from "react"

import { BENCHMARK_IDS, type BenchmarkId } from "@/types/benchmark"

export const BENCHMARK_PREFERENCE_KEY = "finanze.evolution-benchmark"

const listeners = new Set<() => void>()
let fallbackValue: BenchmarkId | null = null
// set while storage rejects writes, so reads must not trust what it holds
let writeFailed = false

function isBenchmarkId(value: unknown): value is BenchmarkId {
  return BENCHMARK_IDS.includes(value as BenchmarkId)
}

function readPreference(): BenchmarkId | null {
  if (writeFailed) return fallbackValue
  try {
    const raw = localStorage.getItem(BENCHMARK_PREFERENCE_KEY)
    return isBenchmarkId(raw) ? raw : null
  } catch {
    return fallbackValue
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function setBenchmarkPreference(next: BenchmarkId | null) {
  fallbackValue = next
  try {
    if (next) {
      localStorage.setItem(BENCHMARK_PREFERENCE_KEY, next)
    } else {
      localStorage.removeItem(BENCHMARK_PREFERENCE_KEY)
    }
    writeFailed = false
  } catch {
    // storage can be unavailable, the in-memory value keeps the session going
    writeFailed = true
  }
  listeners.forEach(listener => listener())
}

export function useBenchmarkPreference(): [
  BenchmarkId | null,
  (next: BenchmarkId | null) => void,
] {
  const value = useSyncExternalStore(subscribe, readPreference, readPreference)
  return [value, setBenchmarkPreference]
}
