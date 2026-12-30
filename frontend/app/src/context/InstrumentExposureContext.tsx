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

import {
  getPortfolioExposure,
  setInstrumentExposure,
  updateInstrumentProfiles,
} from "@/services/api"
import { useI18n } from "@/i18n"
import { waitForLazyInit } from "@/lib/mobile"
import { reportError } from "@/lib/telemetry"
import type {
  ExposureHolding,
  InstrumentProfilesUpdate,
  SetInstrumentExposureRequest,
} from "@/types/instrumentExposure"
import {
  heldInstrumentKeys,
  type ExposureByKey,
} from "@/utils/instrumentExposure"
import { useAppContext } from "./AppContext"
import { useFinancialData } from "./FinancialDataContext"

interface InstrumentExposureContextType {
  /** Null until they are loaded. */
  holdings: ExposureHolding[] | null
  byKey: ExposureByKey
  failed: boolean
  load: () => void
  refresh: () => Promise<void>
  canUpdate: boolean
  isUpdatingAll: boolean
  /** Looks for all of them again, without waiting for its time, and tells what
   * it found. */
  updateAll: () => Promise<void>
  /** Looks for one of them again and gives back what it found. */
  updateOne: (key: string) => Promise<InstrumentProfilesUpdate>
  saveExposures: (requests: SetInstrumentExposureRequest[]) => Promise<void>
}

const InstrumentExposureContext = createContext<
  InstrumentExposureContextType | undefined
>(undefined)

export function InstrumentExposureProvider({
  children,
}: {
  children: ReactNode
}) {
  const { positionsData, backgroundUpdatesReady } = useFinancialData()
  const { settings, showToast } = useAppContext()
  const currency = settings.general.defaultCurrency
  const { t } = useI18n()
  const [holdings, setHoldings] = useState<ExposureHolding[] | null>(null)
  const [failed, setFailed] = useState(false)
  // Nothing is asked until something shows it
  const [wanted, setWanted] = useState(false)
  const lastRequest = useRef(0)

  const refresh = useCallback(async () => {
    const request = ++lastRequest.current
    try {
      const exposure = await getPortfolioExposure(currency)
      if (request !== lastRequest.current) return
      setHoldings(exposure.holdings)
      setFailed(false)
    } catch (error) {
      console.error("Error fetching the exposure of the portfolio:", error)
      if (request === lastRequest.current) setFailed(true)
    }
  }, [currency])

  useEffect(() => {
    if (wanted && positionsData) void refresh()
  }, [wanted, positionsData, refresh])

  const wantedRef = useRef(wanted)
  wantedRef.current = wanted
  const refreshRef = useRef(refresh)
  refreshRef.current = refresh

  // Looks for what is not known yet of what is held: once at the start, which
  // also renews what is old, and again when something new appears
  const lookedFor = useRef<Set<string> | null>(null)
  const updating = useRef<Promise<void>>(Promise.resolve())
  useEffect(() => {
    if (!backgroundUpdatesReady || !positionsData) return
    const keys = heldInstrumentKeys(positionsData)
    if (keys.every(key => lookedFor.current?.has(key))) return
    lookedFor.current = new Set([...(lookedFor.current ?? []), ...keys])

    updating.current = updating.current.then(async () => {
      try {
        await waitForLazyInit()
        const { updated } = await updateInstrumentProfiles()
        if (updated > 0 && wantedRef.current) await refreshRef.current()
      } catch (error) {
        console.error("Error updating the profiles of the instruments:", error)
        reportError(error, { phase: "update_instrument_profiles" })
      }
    })
  }, [backgroundUpdatesReady, positionsData])

  const [asked, setAsked] = useState<"all" | "one" | null>(null)
  const canUpdate = backgroundUpdatesReady && asked === null
  // It goes on when the settings are left, but not when the user logs out
  const isMounted = useRef(true)
  useEffect(() => {
    isMounted.current = true
    return () => {
      isMounted.current = false
    }
  }, [])

  const updateNow = useCallback(async (key?: string) => {
    setAsked(key ? "one" : "all")
    // The backend does one at a time
    const update = updating.current.then(async () => {
      await waitForLazyInit()
      return updateInstrumentProfiles(key ? { key } : { force: true })
    })
    updating.current = update.then(
      () => {},
      () => {},
    )
    try {
      const result = await update
      if (isMounted.current) await refreshRef.current()
      return result
    } catch (error) {
      if (isMounted.current) {
        console.error("Error updating the instruments again:", error)
        reportError(error, { phase: "update_instrument_profiles" })
      }
      throw error
    } finally {
      setAsked(null)
    }
  }, [])

  const updateAll = useCallback(async () => {
    if (!canUpdate) return
    const copy = t.exposure.update
    let text: string
    let kind: "success" | "warning" | "error" = "success"
    try {
      const { updated, unanswered } = await updateNow()
      const found =
        updated === 1
          ? copy.foundOne
          : updated > 1
            ? copy.found.replace("{count}", String(updated))
            : null
      text = found ?? copy.nothingNew
      if (unanswered > 0) {
        text = [found, copy.unanswered].filter(Boolean).join(". ")
        kind = "warning"
      }
    } catch {
      text = copy.error
      kind = "error"
    }
    if (isMounted.current) showToast(text, kind)
  }, [canUpdate, updateNow, showToast, t])

  const load = useCallback(() => setWanted(true), [])

  const saveExposures = useCallback(
    async (requests: SetInstrumentExposureRequest[]) => {
      try {
        for (const request of requests) await setInstrumentExposure(request)
      } finally {
        await refresh()
      }
    },
    [refresh],
  )

  const value = useMemo<InstrumentExposureContextType>(
    () => ({
      holdings,
      byKey: new Map(holdings?.map(holding => [holding.key, holding])),
      failed,
      load,
      refresh,
      canUpdate,
      isUpdatingAll: asked === "all",
      updateAll,
      updateOne: updateNow,
      saveExposures,
    }),
    [
      holdings,
      failed,
      load,
      refresh,
      canUpdate,
      asked,
      updateAll,
      updateNow,
      saveExposures,
    ],
  )

  return (
    <InstrumentExposureContext.Provider value={value}>
      {children}
    </InstrumentExposureContext.Provider>
  )
}

export function useInstrumentExposure(enabled = true) {
  const context = useContext(InstrumentExposureContext)
  if (!context) {
    throw new Error(
      "useInstrumentExposure must be used within an InstrumentExposureProvider",
    )
  }
  const { load } = context
  useEffect(() => {
    if (enabled) load()
  }, [enabled, load])
  return context
}
