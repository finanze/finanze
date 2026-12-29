import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react"

import {
  createSavedCalculation,
  deleteSavedCalculation,
  getSavedCalculations,
  updateSavedCalculation,
} from "@/services/api"
import type {
  SavedCalculation,
  SavedCalculationRequest,
} from "@/types/savedCalculation"

type LoadStatus = "loading" | "ready" | "failed"

interface CalculationsContextType {
  session: Map<string, unknown>
  saved: SavedCalculation[]
  status: LoadStatus
  refresh: () => Promise<void>
  save: (
    request: SavedCalculationRequest,
    id?: string,
  ) => Promise<SavedCalculation>
  remove: (id: string) => Promise<void>
}

const CalculationsContext = createContext<CalculationsContextType | undefined>(
  undefined,
)

/**
 * The saved calculations, and what is being typed in the calculators while the
 * app is open. Nothing of the latter is written anywhere, and it goes away when
 * the user logs out, as this does.
 */
export function CalculationsProvider({ children }: { children: ReactNode }) {
  const [session] = useState(() => new Map<string, unknown>())
  const [saved, setSaved] = useState<SavedCalculation[]>([])
  const [status, setStatus] = useState<LoadStatus>("loading")
  // Bumped by every local change, so a response requested before it is dropped
  const changesRef = useRef(0)

  const refresh = useCallback(async () => {
    const changes = changesRef.current
    setStatus(previous => (previous === "failed" ? "loading" : previous))
    try {
      const response = await getSavedCalculations()
      if (changes === changesRef.current) setSaved(response)
      setStatus("ready")
    } catch (error) {
      console.error("Error fetching the saved calculations:", error)
      setStatus(previous => (previous === "ready" ? previous : "failed"))
    }
  }, [])

  const save = useCallback(
    async (request: SavedCalculationRequest, id?: string) => {
      const stored = await (id
        ? updateSavedCalculation(id, request)
        : createSavedCalculation(request))
      changesRef.current += 1
      setSaved(previous => [
        ...previous.filter(c => c.id !== stored.id),
        stored,
      ])
      return stored
    },
    [],
  )

  const remove = useCallback(async (id: string) => {
    await deleteSavedCalculation(id)
    changesRef.current += 1
    setSaved(previous => previous.filter(c => c.id !== id))
  }, [])

  const value = useMemo(
    () => ({ session, saved, status, refresh, save, remove }),
    [session, saved, status, refresh, save, remove],
  )

  return (
    <CalculationsContext.Provider value={value}>
      {children}
    </CalculationsContext.Provider>
  )
}

export function useCalculations() {
  const context = useContext(CalculationsContext)
  if (context === undefined) {
    throw new Error(
      "useCalculations must be used within a CalculationsProvider",
    )
  }
  return context
}

/**
 * A state that is still there after leaving the page and coming back. Without
 * a key it is like any other.
 */
export function useSessionState<T>(
  key: string | null,
  initial: T | (() => T),
): [T, Dispatch<SetStateAction<T>>] {
  const session = useContext(CalculationsContext)?.session
  const [value, setValue] = useState<T>(() =>
    key !== null && session?.has(key)
      ? (session.get(key) as T)
      : initial instanceof Function
        ? initial()
        : initial,
  )

  useEffect(() => {
    if (key !== null) session?.set(key, value)
  }, [session, key, value])

  return [value, setValue]
}
