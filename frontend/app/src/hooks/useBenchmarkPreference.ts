import { useSyncExternalStore } from "react"

import { BENCHMARK_IDS, type BenchmarkId } from "@/types/benchmark"

export const BENCHMARK_PREFERENCE_KEY = "finanze.evolution-benchmark"

const listeners = new Set<() => void>()
let fallbackValue: BenchmarkId | null = null

function isBenchmarkId(value: unknown): value is BenchmarkId {
  return BENCHMARK_IDS.includes(value as BenchmarkId)
}

function readPreference(): BenchmarkId | null {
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
  } catch {
    // storage can be unavailable, the in-memory value keeps the session going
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
