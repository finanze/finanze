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
import { waitForLazyInit } from "@/lib/mobile"
import { reportError } from "@/lib/telemetry"
import type {
  ExposureHolding,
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
  const currency = useAppContext().settings.general.defaultCurrency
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
      saveExposures,
    }),
    [holdings, failed, load, refresh, saveExposures],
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
