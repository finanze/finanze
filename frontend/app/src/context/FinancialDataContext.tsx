import {
  createContext,
  useContext,
  useState,
  useEffect,
  useRef,
  useCallback,
  type ReactNode,
} from "react"
import {
  getPositions,
  getContributions,
  getAllPeriodicFlows,
  getAllPendingFlows,
  getTransactions,
} from "@/services/api"
import { EntitiesPosition, PositionQueryRequest } from "@/types/position"
import {
  EntityContributions,
  ContributionQueryRequest,
} from "@/types/contributions"
import { PeriodicFlow, PendingFlow } from "@/types"
import { TransactionsResult } from "@/types/transactions"
import { useAppContext } from "./AppContext"
import { useEntityWorkflow } from "./EntityWorkflowContext"
import { useCloud } from "./CloudContext"
import { triggerLazyInit } from "@/lib/mobile"
import { EntityType } from "@/types"
import { getAllRealEstate } from "@/services/api"
import type { RealEstate } from "@/types"
import { BackupMode } from "@/types"

interface FinancialDataContextType {
  positionsData: EntitiesPosition | null
  contributions: EntityContributions | null
  periodicFlows: PeriodicFlow[]
  pendingFlows: PendingFlow[]
  isLoading: boolean
  isInitialLoading: boolean
  error: string | null
  refreshData: () => Promise<void>
  refreshEntity: (entityId: string) => Promise<void>
  refreshFlows: () => Promise<void>
  refreshFlowsIfStale: (maxAgeMs?: number) => Promise<void>
  invalidateFlowsCache: () => void
  refreshPendingFlows: () => Promise<void>
  ensureContributions: () => Promise<void>
  ensurePeriodicFlows: () => Promise<void>
  realEstateList: RealEstate[]
  refreshRealEstate: () => Promise<void>
  cachedLastTransactions: TransactionsResult | null
  fetchCachedTransactions: () => Promise<void>
  invalidateTransactionsCache: () => void
  /** False while a backup can still be imported at the start. */
  backgroundUpdatesReady: boolean
}

const FinancialDataContext = createContext<
  FinancialDataContextType | undefined
>(undefined)

export function FinancialDataProvider({ children }: { children: ReactNode }) {
  const [positionsData, setPositionsData] = useState<EntitiesPosition | null>(
    null,
  )
  const [contributions, setContributions] =
    useState<EntityContributions | null>(null)
  const [periodicFlows, setPeriodicFlows] = useState<PeriodicFlow[]>([])
  const [pendingFlows, setPendingFlows] = useState<PendingFlow[]>([])
  const flowsLastFetchedAt = useRef<number>(0)
  const [realEstateList, setRealEstateList] = useState<RealEstate[]>([])
  const [cachedLastTransactions, setCachedLastTransactions] =
    useState<TransactionsResult | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isInitialLoading, setIsInitialLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const initialFetchDone = useRef(false)
  const contributionsLoaded = useRef(false)
  const contributionsInFlight = useRef<Promise<void> | null>(null)
  const periodicFlowsLoaded = useRef(false)
  const periodicFlowsInFlight = useRef<Promise<void> | null>(null)
  const realEstateFetchInFlight = useRef<Promise<void> | null>(null)
  const {
    entities,
    entitiesLoaded,
    updateEntityLastFetch,
    exchangeRates,
    exchangeRatesLoading,
    setOnTrackedUpdateCompleted,
    runTrackedUpdatesIfNeeded,
  } = useAppContext()
  const { setOnScrapeCompleted, setOnEntityDisconnected } = useEntityWorkflow()
  const { backupMode, isInitialized: cloudInitialized } = useCloud()
  const trackedUpdatesTriggeredRef = useRef(false)
  const [backupSyncSettled, setBackupSyncSettled] = useState(false)
  const backgroundUpdatesReady =
    cloudInitialized && (backupMode !== BackupMode.AUTO || backupSyncSettled)

  const fetchFinancialData = useCallback(async () => {
    setIsLoading(true)
    setError(null)

    try {
      const [positionsResponse, pendingFlowsData] = await Promise.all([
        getPositions(),
        getAllPendingFlows(),
      ])

      setPositionsData(positionsResponse)
      setPendingFlows(pendingFlowsData)
    } catch (err) {
      console.error("Error fetching financial data:", err)
      setError("Failed to load financial data. Please try again.")
    } finally {
      setIsLoading(false)
      setIsInitialLoading(false)
      triggerLazyInit()
    }
  }, [])

  const fetchAllFinancialData = useCallback(async () => {
    setIsLoading(true)
    setError(null)

    try {
      const [
        positionsResponse,
        contributionsData,
        periodicFlowsData,
        pendingFlowsData,
      ] = await Promise.all([
        getPositions(),
        getContributions(),
        getAllPeriodicFlows(),
        getAllPendingFlows(),
      ])

      setPositionsData(positionsResponse)
      setContributions(contributionsData)
      setPeriodicFlows(periodicFlowsData)
      setPendingFlows(pendingFlowsData)
      flowsLastFetchedAt.current = Date.now()
      contributionsLoaded.current = true
      periodicFlowsLoaded.current = true
    } catch (err) {
      console.error("Error fetching financial data:", err)
      setError("Failed to load financial data. Please try again.")
    } finally {
      setIsLoading(false)
      setIsInitialLoading(false)
      triggerLazyInit()
    }
  }, [])

  const refreshFlows = useCallback(async () => {
    try {
      const [periodicFlowsData, pendingFlowsData] = await Promise.all([
        getAllPeriodicFlows(),
        getAllPendingFlows(),
      ])
      setPeriodicFlows(periodicFlowsData)
      setPendingFlows(pendingFlowsData)
      flowsLastFetchedAt.current = Date.now()
      periodicFlowsLoaded.current = true
    } catch (err) {
      console.error("Error refreshing flows:", err)
      setError("Failed to refresh flows. Please try again.")
    }
  }, [])

  const invalidateFlowsCache = useCallback(() => {
    flowsLastFetchedAt.current = 0
  }, [])

  const refreshFlowsIfStale = useCallback(async (maxAgeMs = 15_000) => {
    if (Date.now() - flowsLastFetchedAt.current > maxAgeMs) {
      try {
        const data = await getAllPeriodicFlows()
        setPeriodicFlows(data)
        flowsLastFetchedAt.current = Date.now()
        periodicFlowsLoaded.current = true
      } catch (err) {
        console.error("Error refreshing periodic flows:", err)
      }
    }
  }, [])

  const refreshPendingFlows = useCallback(async () => {
    try {
      const pendingFlowsData = await getAllPendingFlows()
      setPendingFlows(pendingFlowsData)
    } catch (err) {
      console.error("Error refreshing pending flows:", err)
      setError("Failed to refresh flows. Please try again.")
    }
  }, [])

  const ensureContributions = useCallback(async () => {
    if (contributionsLoaded.current) return
    if (contributionsInFlight.current) return contributionsInFlight.current
    const p = (async () => {
      try {
        const data = await getContributions()
        setContributions(data)
        contributionsLoaded.current = true
      } catch (err) {
        console.error("Error fetching contributions:", err)
      } finally {
        contributionsInFlight.current = null
      }
    })()
    contributionsInFlight.current = p
    return p
  }, [])

  const ensurePeriodicFlows = useCallback(async () => {
    if (periodicFlowsLoaded.current) return
    if (periodicFlowsInFlight.current) return periodicFlowsInFlight.current
    const p = (async () => {
      try {
        const data = await getAllPeriodicFlows()
        setPeriodicFlows(data)
        periodicFlowsLoaded.current = true
        flowsLastFetchedAt.current = Date.now()
      } catch (err) {
        console.error("Error fetching periodic flows:", err)
      } finally {
        periodicFlowsInFlight.current = null
      }
    })()
    periodicFlowsInFlight.current = p
    return p
  }, [])

  const refreshRealEstate = useCallback(async () => {
    if (realEstateFetchInFlight.current) {
      return realEstateFetchInFlight.current
    }
    const p = (async () => {
      try {
        const list = await getAllRealEstate()
        setRealEstateList(list)
      } catch (err) {
        console.error("Error refreshing real estate:", err)
        setError("Failed to refresh real estate. Please try again.")
      } finally {
        realEstateFetchInFlight.current = null
      }
    })()
    realEstateFetchInFlight.current = p
    return p
  }, [])

  const fetchCachedTransactions = useCallback(async () => {
    try {
      const result = await getTransactions({
        limit: 8,
      })
      setCachedLastTransactions(result)
    } catch (err) {
      console.error("Error fetching cached transactions:", err)
    }
  }, [])

  const invalidateTransactionsCache = useCallback(() => {
    setCachedLastTransactions(null)
  }, [])

  const refreshEntity = useCallback(
    async (entityId: string) => {
      setError(null)

      try {
        console.log(`Refreshing financial data for entity: ${entityId}`)

        let queryParams: { entities: string[] }

        if (entityId === "crypto") {
          const cryptoEntities =
            entities?.filter(
              entity => entity.type === EntityType.CRYPTO_WALLET,
            ) || []

          if (cryptoEntities.length === 0) {
            console.log("No crypto entities found")
            return
          }

          queryParams = { entities: cryptoEntities.map(entity => entity.id) }
          console.log(
            `Refreshing crypto entities: ${cryptoEntities.map(e => e.name).join(", ")}`,
          )
        } else {
          queryParams = { entities: [entityId] }
        }

        const [positionsResponse, contributionsData] = await Promise.all([
          getPositions(queryParams as PositionQueryRequest),
          getContributions(queryParams as ContributionQueryRequest),
        ])

        // Update only the specific entity's data in the existing state
        setPositionsData(prevPositions => {
          if (!prevPositions) return positionsResponse

          const updatedPositions = { ...prevPositions.positions }
          // Remove entries for queried entities that are no longer in the response
          for (const eid of queryParams.entities) {
            if (!(eid in positionsResponse.positions)) {
              delete updatedPositions[eid]
            }
          }
          // Merge in new data
          Object.assign(updatedPositions, positionsResponse.positions)

          return {
            ...prevPositions,
            positions: updatedPositions,
          }
        })

        setContributions(prevContributions => {
          if (!prevContributions) return contributionsData

          const updated = { ...prevContributions }
          // Remove entries for queried entities no longer in the response
          for (const eid of queryParams.entities) {
            if (!(eid in contributionsData)) {
              delete updated[eid]
            }
          }
          return {
            ...updated,
            ...contributionsData,
          }
        })

        console.log(
          `Successfully refreshed ${entityId === "crypto" ? "crypto entities" : `entity ${entityId}`}`,
        )

        // Invalidate cached transactions since new data may be available
        invalidateTransactionsCache()
      } catch (err) {
        console.error(
          `Error refreshing ${entityId === "crypto" ? "crypto entities" : `entity ${entityId}`}:`,
          err,
        )
        setError(`Failed to refresh entity. Please try again.`)
      }
    },
    [entities, invalidateTransactionsCache, updateEntityLastFetch],
  )

  const refreshEntitiesPositions = useCallback(
    async (entityIds: string[]) => {
      setError(null)

      try {
        const resolvedIds = new Set<string>()
        for (const entityId of entityIds) {
          if (entityId === "crypto") {
            const cryptoEntities =
              entities?.filter(
                entity => entity.type === EntityType.CRYPTO_WALLET,
              ) || []
            cryptoEntities.forEach(entity => resolvedIds.add(entity.id))
          } else {
            resolvedIds.add(entityId)
          }
        }

        if (resolvedIds.size === 0) {
          return
        }

        const queryParams = { entities: Array.from(resolvedIds) }

        const positionsResponse = await getPositions(
          queryParams as PositionQueryRequest,
        )

        setPositionsData(prevPositions => {
          if (!prevPositions) return positionsResponse

          const updatedPositions = { ...prevPositions.positions }
          for (const eid of queryParams.entities) {
            if (!(eid in positionsResponse.positions)) {
              delete updatedPositions[eid]
            }
          }
          Object.assign(updatedPositions, positionsResponse.positions)

          return {
            ...prevPositions,
            positions: updatedPositions,
          }
        })
      } catch (err) {
        console.error("Error refreshing tracked entities positions:", err)
        setError(`Failed to refresh entity. Please try again.`)
      }
    },
    [entities],
  )

  useEffect(() => {
    // Only fetch financial data if entities are loaded, exchange rates are not loading and are available
    // and we haven't done the initial fetch yet
    if (
      entitiesLoaded &&
      !exchangeRatesLoading &&
      exchangeRates &&
      !initialFetchDone.current
    ) {
      fetchFinancialData()
      // Also fetch real estate list so dashboard distributions have it available
      refreshRealEstate()
      initialFetchDone.current = true
    } else if (!entitiesLoaded) {
      // Reset the flag when entities are not loaded (user logged out)
      initialFetchDone.current = false
      contributionsLoaded.current = false
      periodicFlowsLoaded.current = false
    }
  }, [entitiesLoaded, exchangeRatesLoading, exchangeRates, refreshRealEstate])

  // Register the refreshEntity callback with AppContext
  useEffect(() => {
    setOnScrapeCompleted(refreshEntity)
    return () => {
      setOnScrapeCompleted(null)
    }
  }, [refreshEntity, setOnScrapeCompleted])

  // Refresh all financial data when an entity is disconnected
  useEffect(() => {
    setOnEntityDisconnected(fetchAllFinancialData)
    return () => {
      setOnEntityDisconnected(null)
    }
  }, [fetchAllFinancialData, setOnEntityDisconnected])

  // Refresh only the affected entities after a tracked quotes/loans update
  useEffect(() => {
    setOnTrackedUpdateCompleted(refreshEntitiesPositions)
    return () => {
      setOnTrackedUpdateCompleted(null)
    }
  }, [refreshEntitiesPositions, setOnTrackedUpdateCompleted])

  // Track when the backup auto-sync cycle has settled so tracked updates can
  // run without racing the backup import. Any settle event is enough: on a
  // clean sync it fires after the import completes; on conflict it fires
  // before any import runs (none happens), so there is never a concurrent
  // write to the shared DB from the mobile background worker. We still run
  // tracked updates on conflict — they are cheap, throttled local refreshes,
  // and the DB is already in a conflict state.
  useEffect(() => {
    const handler = () => {
      setBackupSyncSettled(true)
    }
    window.addEventListener("backup-auto-sync-complete", handler)
    return () => {
      window.removeEventListener("backup-auto-sync-complete", handler)
    }
  }, [])

  // Trigger the throttled tracked quotes/loans updates once, gated on:
  //  - cloud auth initialization finished (so backupMode is trustworthy)
  //  - in AUTO backup mode, the auto-sync cycle has settled
  useEffect(() => {
    if (trackedUpdatesTriggeredRef.current || !backgroundUpdatesReady) return

    trackedUpdatesTriggeredRef.current = true
    void runTrackedUpdatesIfNeeded()
  }, [backgroundUpdatesReady, runTrackedUpdatesIfNeeded])

  return (
    <FinancialDataContext.Provider
      value={{
        positionsData,
        contributions,
        periodicFlows,
        pendingFlows,
        isLoading,
        isInitialLoading,
        error,
        refreshData: fetchAllFinancialData,
        refreshEntity,
        refreshFlows,
        refreshFlowsIfStale,
        invalidateFlowsCache,
        refreshPendingFlows,
        ensureContributions,
        ensurePeriodicFlows,
        realEstateList,
        refreshRealEstate,
        cachedLastTransactions,
        fetchCachedTransactions,
        invalidateTransactionsCache,
        backgroundUpdatesReady,
      }}
    >
      {children}
    </FinancialDataContext.Provider>
  )
}

export const useFinancialData = () => {
  const context = useContext(FinancialDataContext)
  if (!context) {
    throw new Error(
      "useFinancialData must be used within a FinancialDataProvider",
    )
  }
  return context
}
