import { useSyncExternalStore } from "react"

export const COUNT_VACANCY_KEY = "finanze.count-vacancy"

const listeners = new Set<() => void>()
let fallbackValue = false
// set while storage rejects writes, so reads must not trust what it holds
let writeFailed = false

function readPreference(): boolean {
  if (writeFailed) return fallbackValue
  try {
    return localStorage.getItem(COUNT_VACANCY_KEY) === "true"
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

export function setCountVacancy(next: boolean) {
  fallbackValue = next
  try {
    localStorage.setItem(COUNT_VACANCY_KEY, String(next))
    writeFailed = false
  } catch {
    // storage can be unavailable, the in-memory value keeps the session going
    writeFailed = true
  }
  listeners.forEach(listener => listener())
}

/** Whether rental figures count the vacancy rate, the same everywhere. */
export function useCountVacancy(): [boolean, (next: boolean) => void] {
  const value = useSyncExternalStore(subscribe, readPreference, readPreference)
  return [value, setCountVacancy]
}
