import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"

import { AIFillDialog } from "@/components/exposure/AIFillDialog"
import { ManualDialog } from "@/components/manual/ManualDialog"
import { useI18n } from "@/i18n"
import { prepareAIImageUpload } from "@/lib/aiImageUpload"
import { waitForLazyInit } from "@/lib/mobile"
import { suggestInstrumentExposure } from "@/services/api"
import type {
  ExposureDimension,
  ExposureHolding,
  ExposureSuggestion,
  ExposureSuggestionRequest,
} from "@/types/instrumentExposure"
import { useAppContext } from "./AppContext"

export type SuggestionOptions = Omit<ExposureSuggestionRequest, "key">

export interface SuggestionError {
  code?: string
  reason?: string | null
}

export interface ExposureSuggestionItem {
  id: number
  holding: ExposureHolding
  /** What of it was asked for. */
  dimensions: ExposureDimension[]
  options: SuggestionOptions
  status: "waiting" | "asking" | "done" | "failed"
  suggestion?: ExposureSuggestion
  error?: SuggestionError
  /** Whether its editor is open to show the answer. */
  isWatched: boolean
}

export interface FillRequest {
  /** The ones marked at first, or all the incomplete ones. */
  keys?: string[]
}

interface ExposureSuggestionsContextType {
  items: ExposureSuggestionItem[]
  isRunning: boolean
  ask: (
    asked: { holding: ExposureHolding; dimensions: ExposureDimension[] }[],
    options: SuggestionOptions,
    isWatched?: boolean,
  ) => void
  /** Asks again for the ones that failed. */
  retry: () => void
  remove: (ids: number[]) => void
  /** Leaves its answer to be reviewed later, as its editor is closed. */
  unwatch: (key: string) => void
  /** Stops asking, and keeps what was answered. */
  stop: () => void
  openFill: (request?: FillRequest) => void
}

const AT_ONCE = 3
// These run on a computer of the user, which takes them one by one
const LOCAL_PROVIDERS = ["LOCAL_MODELS", "OPENAI_COMPATIBLE"]
// The next ones would fail for the same
const FAILS_FOR_ALL = new Set([
  "AI_NO_MODEL",
  "INVALID_CREDENTIALS",
  "REAUTHENTICATION_REQUIRED",
  "INSUFFICIENT_FUNDS",
  "RATE_LIMITED",
])
const READY_TOAST_DURATION_MS = 15000

const ExposureSuggestionsContext = createContext<
  ExposureSuggestionsContextType | undefined
>(undefined)

const isPending = ({ status }: ExposureSuggestionItem) =>
  status === "waiting" || status === "asking"

export function ExposureSuggestionsProvider({
  children,
}: {
  children: ReactNode
}) {
  const { t } = useI18n()
  const { settings, showToast, hideToast } = useAppContext()
  const [items, setItems] = useState<ExposureSuggestionItem[]>([])
  const [fill, setFill] = useState<FillRequest | null>(null)
  const itemsRef = useRef(items)
  const lastId = useRef(0)
  const announced = useRef(new Set<number>())
  const isMounted = useRef(true)
  useEffect(() => {
    isMounted.current = true
    return () => {
      isMounted.current = false
    }
  }, [])

  const update = useCallback(
    (change: (items: ExposureSuggestionItem[]) => ExposureSuggestionItem[]) => {
      itemsRef.current = change(itemsRef.current)
      setItems(itemsRef.current)
    },
    [],
  )
  const patch = useCallback(
    (id: number, changes: Partial<ExposureSuggestionItem>) =>
      update(current =>
        current.map(item => (item.id === id ? { ...item, ...changes } : item)),
      ),
    [update],
  )

  const openFill = useCallback(
    (request: FillRequest = {}) => {
      hideToast()
      setFill(request)
    },
    [hideToast],
  )

  const latest = useRef({ t, settings, showToast, isOpen: false })
  latest.current = { t, settings, showToast, isOpen: fill !== null }

  const announce = useCallback(() => {
    const { t, showToast, isOpen } = latest.current
    const ready = itemsRef.current.filter(
      ({ id, isWatched }) => !isWatched && !announced.current.has(id),
    )
    ready.forEach(({ id }) => announced.current.add(id))
    if (isOpen || ready.length === 0) return
    const copy = t.exposure.ai
    const found = ready.some(({ status }) => status === "done")
    showToast(
      <span className="flex items-center gap-3">
        <span>{found ? copy.ready : copy.allFailed}</span>
        <button
          type="button"
          data-testid="exposure-suggestions-review"
          className="shrink-0 rounded-md border border-current px-2 py-0.5 text-xs font-medium"
          onClick={() => openFill()}
        >
          {copy.review}
        </button>
      </span>,
      found ? "info" : "warning",
      { reportable: false, duration: READY_TOAST_DURATION_MS },
    )
  }, [openFill])

  const pumpRef = useRef<() => void>(() => {})
  const run = useCallback(
    async ({ id, holding, options }: ExposureSuggestionItem) => {
      patch(id, { status: "asking" })
      let outcome: Partial<ExposureSuggestionItem>
      try {
        await waitForLazyInit()
        outcome = {
          status: "done",
          suggestion: await suggestInstrumentExposure({
            ...options,
            key: holding.key,
            document:
              options.document &&
              (await prepareAIImageUpload(options.document)),
          }),
        }
      } catch (error) {
        console.error("Error asking an AI for an instrument:", error)
        const { code, data } = error as {
          code?: string
          data?: { reason?: string | null }
        }
        outcome = { status: "failed", error: { code, reason: data?.reason } }
      }
      // the user logged out
      if (!isMounted.current) return
      if (!itemsRef.current.some(item => item.id === id)) {
        // it was stopped, and leaves its place to another
        pumpRef.current()
        return
      }
      patch(id, outcome)
      const { error } = outcome
      if (
        error &&
        [error.code, error.reason].some(code => FAILS_FOR_ALL.has(code ?? ""))
      ) {
        update(current =>
          current.map(item =>
            item.status === "waiting" && item.options === options
              ? { ...item, status: "failed", error }
              : item,
          ),
        )
      }
      if (itemsRef.current.some(isPending)) pumpRef.current()
      else announce()
    },
    [announce, patch, update],
  )

  const pump = useCallback(() => {
    const [next] = itemsRef.current.filter(({ status }) => status === "waiting")
    if (!next) return
    const provider = (
      next.options.model ?? latest.current.settings.ai?.providers[0]
    )?.provider
    const limit = LOCAL_PROVIDERS.includes(provider ?? "") ? 1 : AT_ONCE
    const asking = itemsRef.current.filter(({ status }) => status === "asking")
    if (asking.length >= limit) return
    void run(next)
    pumpRef.current()
  }, [run])
  pumpRef.current = pump

  const ask = useCallback<ExposureSuggestionsContextType["ask"]>(
    (asked, options, isWatched = false) => {
      const keys = new Set(asked.map(({ holding }) => holding.key))
      update(current => [
        ...current.filter(({ holding }) => !keys.has(holding.key)),
        ...asked.map(({ holding, dimensions }): ExposureSuggestionItem => ({
          id: ++lastId.current,
          holding,
          dimensions,
          options,
          status: "waiting",
          isWatched,
        })),
      ])
      pumpRef.current()
    },
    [update],
  )

  const retry = useCallback(() => {
    update(current =>
      current.map(item =>
        item.status === "failed"
          ? {
              ...item,
              id: ++lastId.current,
              status: "waiting",
              error: undefined,
            }
          : item,
      ),
    )
    pumpRef.current()
  }, [update])

  const remove = useCallback(
    (ids: number[]) =>
      update(current => current.filter(({ id }) => !ids.includes(id))),
    [update],
  )

  const unwatch = useCallback(
    (key: string) =>
      update(current =>
        current.flatMap(item => {
          if (item.holding.key !== key || !item.isWatched) return item
          return isPending(item) ? { ...item, isWatched: false } : []
        }),
      ),
    [update],
  )

  const stop = useCallback(
    () => update(current => current.filter(item => !isPending(item))),
    [update],
  )

  const value = useMemo<ExposureSuggestionsContextType>(
    () => ({
      items,
      isRunning: items.some(isPending),
      ask,
      retry,
      remove,
      unwatch,
      stop,
      openFill,
    }),
    [items, ask, retry, remove, unwatch, stop, openFill],
  )

  return (
    <ExposureSuggestionsContext.Provider value={value}>
      {children}
      <ManualDialog open={fill !== null} onClose={() => setFill(null)}>
        {fill && (
          <AIFillDialog initialKeys={fill.keys} onClose={() => setFill(null)} />
        )}
      </ManualDialog>
    </ExposureSuggestionsContext.Provider>
  )
}

export function useExposureSuggestions() {
  const context = useContext(ExposureSuggestionsContext)
  if (!context) {
    throw new Error(
      "useExposureSuggestions must be used within an ExposureSuggestionsProvider",
    )
  }
  return context
}
