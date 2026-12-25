import {
  createContext,
  useContext,
  useState,
  type ReactNode,
  useEffect,
  useRef,
  useCallback,
} from "react"
import {
  EntityStatus,
  EditMode,
  AutoRefreshMode,
  AutoRefreshMaxOutdatedTime,
  DEFAULT_TRACKED_QUOTES_INTERVAL,
  DEFAULT_WALLET_DISCOVERY_INTERVAL,
  type Entity,
  type ExchangeRates,
  type ExternalIntegration,
  type FeatureFlags,
  type DataConfig,
  type AutoRefresh,
} from "@/types"
import {
  getEntities,
  getSettings,
  saveSettings,
  getExchangeRates,
  getExternalIntegrations,
  updateQuotesManualPositions,
  updateTrackedLoans,
} from "@/services/api"
import { waitForLazyInit } from "@/lib/mobile"
import { triggerHaptic } from "@/lib/capacitor/haptics"
import { reportError } from "@/lib/telemetry"
import { stripEmptySheetsGlobals } from "@/lib/settingsUtils"
import { useI18n } from "@/i18n"
import { useAuth } from "@/context/AuthContext"
import { WeightUnit } from "@/types/position"
import { LabelOrigin } from "@/types/transactions"
import type {
  ExternalLabelingSettings,
  LabelingSettings,
} from "@/types/labeling"
import type { AccountAssetConfig } from "@/types/accountExclusions"
import type { AIImportSettings, AISettings } from "@/types/ai"
import {
  getFeatureFlags,
  subscribeFeatureFlags,
} from "@/context/featureFlagsStore"

export interface AppSettings {
  export?: {
    sheets?: {
      [key: string]: any
    }
  }
  importing?: {
    sheets?: {
      [key: string]: any
    }
    ai?: AIImportSettings
  }
  general: {
    defaultCurrency: string
    defaultCommodityWeightUnit: string
    editMode: EditMode
    taxResidenceCountry?: string | null
  }
  assets: {
    accounts?: AccountAssetConfig
    crypto: {
      stablecoins: string[]
      hideUnknownTokens: boolean
    }
  }
  data?: DataConfig
  labeling?: LabelingSettings
  ai?: AISettings
}

export type SettingsKey = keyof AppSettings

export interface ExportState {
  isExporting: boolean
  lastExportTime: number | null
}

interface AppContextType {
  entities: Entity[]
  entitiesLoaded: boolean
  isLoadingEntities: boolean
  featureFlags: FeatureFlags
  toast: {
    message: React.ReactNode
    type: "success" | "error" | "warning" | "info" | null
    reportable: boolean
  } | null
  settings: AppSettings
  isLoadingSettings: boolean
  exchangeRates: ExchangeRates
  exchangeRatesLoading: boolean
  exchangeRatesError: string | null
  externalIntegrations: ExternalIntegration[]
  externalIntegrationsLoading: boolean
  exportState: ExportState
  setExportState: (
    state: ExportState | ((prev: ExportState) => ExportState),
  ) => void
  fetchEntities: () => Promise<void>
  updateEntityStatus: (entityId: string, status: EntityStatus) => void
  updateEntityLastFetch: (entityId: string, features: string[]) => void
  updateEntityVirtualFeatures: (entityId: string, features: string[]) => void
  updateEntityAccount: (
    entityId: string,
    accountId: string,
    accountName?: string | null,
  ) => void
  showToast: (
    message: React.ReactNode,
    type: "success" | "error" | "warning" | "info",
    options?: { reportable?: boolean; duration?: number },
  ) => void
  hideToast: () => void
  fetchSettings: (keys?: SettingsKey[]) => Promise<void>
  saveSettings: (
    settings: Partial<AppSettings>,
    options?: { silent?: boolean },
  ) => Promise<boolean>
  refreshExchangeRates: () => Promise<void>
  fetchExternalIntegrations: (force?: boolean) => Promise<void>
  setOnTrackedUpdateCompleted: (
    callback: ((entityIds: string[]) => Promise<void>) | null,
  ) => void
  runTrackedUpdatesIfNeeded: () => Promise<void>
}

const AppContext = createContext<AppContextType | undefined>(undefined)

// The control that saved the change may have just given its own feedback
const SUCCESS_HAPTIC_GAP_MS = 400

const defaultSettings: AppSettings = {
  export: {
    sheets: {},
  },
  importing: {
    sheets: {},
  },
  general: {
    defaultCurrency: "EUR",
    defaultCommodityWeightUnit: WeightUnit.GRAM,
    editMode: EditMode.QUICK,
  },
  assets: {
    accounts: { exclusions: [] },
    crypto: {
      stablecoins: [],
      hideUnknownTokens: false,
    },
  },
  data: {
    autoRefresh: {
      mode: AutoRefreshMode.OFF,
      max_outdated: AutoRefreshMaxOutdatedTime.TWELVE_HOURS,
      entities: [],
    },
    trackedQuotes: { interval: DEFAULT_TRACKED_QUOTES_INTERVAL },
    walletDiscovery: { interval: DEFAULT_WALLET_DISCOVERY_INTERVAL },
  },
}

const defaultAutoRefresh: AutoRefresh = {
  mode: AutoRefreshMode.OFF,
  max_outdated: AutoRefreshMaxOutdatedTime.TWELVE_HOURS,
  entities: [],
}

const defaultExternalLabeling: ExternalLabelingSettings = {
  enabled: false,
  providers: [],
  autoRun: true,
  minConfidence: 70,
  maxPerRun: 400,
  examples: {
    enabled: false,
    count: 20,
    origins: [LabelOrigin.MANUAL, LabelOrigin.RULE],
  },
  instructions: null,
}

const mergeSettingsWithDefaults = (
  incoming?: Partial<AppSettings>,
): AppSettings => {
  const mergedExportSheets = {
    ...(defaultSettings.export?.sheets ?? {}),
    ...(incoming?.export?.sheets ?? {}),
    globals: {
      ...(defaultSettings.export?.sheets?.globals ?? {}),
      ...(incoming?.export?.sheets?.globals ?? {}),
    },
  }

  const mergedImportingSheets = {
    ...(defaultSettings.importing?.sheets ?? {}),
    ...(incoming?.importing?.sheets ?? {}),
    globals: {
      ...(defaultSettings.importing?.sheets?.globals ?? {}),
      ...(incoming?.importing?.sheets?.globals ?? {}),
    },
  }

  const mergedAssets = {
    ...defaultSettings.assets,
    ...incoming?.assets,
    accounts: {
      exclusions: incoming?.assets?.accounts?.exclusions ?? [],
    },
    crypto: {
      ...defaultSettings.assets.crypto,
      ...incoming?.assets?.crypto,
      stablecoins:
        incoming?.assets?.crypto?.stablecoins ??
        defaultSettings.assets.crypto.stablecoins,
      hideUnknownTokens:
        incoming?.assets?.crypto?.hideUnknownTokens ??
        defaultSettings.assets.crypto.hideUnknownTokens,
    },
  }

  return {
    ...defaultSettings,
    ...incoming,
    general: {
      ...defaultSettings.general,
      ...(incoming?.general ?? {}),
    },
    export: defaultSettings.export
      ? {
          ...defaultSettings.export,
          ...(incoming?.export ?? {}),
          sheets: mergedExportSheets,
        }
      : incoming?.export,
    importing: defaultSettings.importing
      ? {
          ...defaultSettings.importing,
          ...(incoming?.importing ?? {}),
          sheets: mergedImportingSheets,
          ai: {
            providers: incoming?.importing?.ai?.providers ?? [],
            instructions: incoming?.importing?.ai?.instructions ?? null,
          },
        }
      : incoming?.importing,
    assets: mergedAssets,
    data: {
      autoRefresh: {
        ...defaultAutoRefresh,
        ...incoming?.data?.autoRefresh,
        entities: incoming?.data?.autoRefresh?.entities ?? [],
      },
      trackedQuotes: {
        interval:
          incoming?.data?.trackedQuotes?.interval ??
          DEFAULT_TRACKED_QUOTES_INTERVAL,
      },
      walletDiscovery: {
        interval:
          incoming?.data?.walletDiscovery?.interval ??
          DEFAULT_WALLET_DISCOVERY_INTERVAL,
      },
    },
    labeling: {
      external: {
        ...defaultExternalLabeling,
        ...incoming?.labeling?.external,
        examples: {
          ...defaultExternalLabeling.examples,
          ...incoming?.labeling?.external?.examples,
        },
      },
    },
    ai: { providers: incoming?.ai?.providers ?? [] },
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [entities, setEntities] = useState<Entity[]>([])
  const [entitiesLoaded, setEntitiesLoaded] = useState(false)
  const [isLoadingEntities, setIsLoadingEntities] = useState(false)
  const [featureFlags, setFeatureFlags] = useState<FeatureFlags>(() =>
    getFeatureFlags(),
  )
  const [toast, setToast] = useState<{
    message: React.ReactNode
    type: "success" | "error" | "warning" | "info" | null
    reportable: boolean
  } | null>(null)
  const [settings, setSettings] = useState<AppSettings>({ ...defaultSettings })
  const [isLoadingSettings, setIsLoadingSettings] = useState(false)
  const [exchangeRates, setExchangeRates] = useState<ExchangeRates>({})
  const [exchangeRatesLoading, setExchangeRatesLoading] = useState(false)
  const [exchangeRatesError, setExchangeRatesError] = useState<string | null>(
    null,
  )
  const [externalIntegrations, setExternalIntegrations] = useState<
    ExternalIntegration[]
  >([])
  const [externalIntegrationsLoading, setExternalIntegrationsLoading] =
    useState(false)
  const externalIntegrationsLoaded = useRef(false)
  const [exportState, setExportState] = useState<ExportState>({
    isExporting: false,
    lastExportTime: null,
  })

  const { t } = useI18n()
  const { isAuthenticated } = useAuth()

  useEffect(() => {
    return subscribeFeatureFlags(setFeatureFlags)
  }, [])

  const initialFetchDone = useRef(false)
  const exchangeRatesTimerRef = useRef<NodeJS.Timeout | null>(null)
  const toastTimerRef = useRef<NodeJS.Timeout | null>(null)
  const silentRatesInFlightRef = useRef<Promise<void> | null>(null)
  const onTrackedUpdateCompletedRef = useRef<
    ((entityIds: string[]) => Promise<void>) | null
  >(null)

  const LAST_UPDATE_LOANS_KEY = "lastUpdateLoansTime"
  const LOANS_UPDATE_INTERVAL_MS = 18 * 60 * 60 * 1000
  const EXCHANGE_RATES_REFRESH_INTERVAL_MS = 10 * 60 * 1000

  const showToast = useCallback(
    (
      message: React.ReactNode,
      type: "success" | "error" | "warning" | "info",
      // Expected outcomes such as form validation opt out of being reportable.
      options?: { reportable?: boolean; duration?: number },
    ) => {
      setToast({ message, type, reportable: options?.reportable ?? true })
      if (type === "error") triggerHaptic("error")
      if (type === "success") triggerHaptic("success", SUCCESS_HAPTIC_GAP_MS)
      if (toastTimerRef.current) {
        clearTimeout(toastTimerRef.current)
      }
      toastTimerRef.current = setTimeout(
        () => {
          toastTimerRef.current = null
          setToast(null)
        },
        options?.duration ?? (type === "success" ? 3000 : 5000),
      )
    },
    [],
  )

  const hideToast = useCallback(() => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current)
      toastTimerRef.current = null
    }
    setToast(null)
  }, [])

  const fetchExchangeRatesSilently = useCallback(async () => {
    if (!isAuthenticated) return

    if (silentRatesInFlightRef.current) {
      return silentRatesInFlightRef.current
    }

    const request = (async () => {
      try {
        setExchangeRatesError(null)
        const rates = await getExchangeRates(false)
        setExchangeRates(rates)
      } catch (error) {
        console.error("Error fetching exchange rates silently:", error)
      } finally {
        silentRatesInFlightRef.current = null
      }
    })()

    silentRatesInFlightRef.current = request
    return request
  }, [isAuthenticated])

  const startExchangeRatesTimer = useCallback(() => {
    if (exchangeRatesTimerRef.current) {
      clearInterval(exchangeRatesTimerRef.current)
    }

    exchangeRatesTimerRef.current = setInterval(() => {
      if (isAuthenticated) {
        fetchExchangeRatesSilently()
      }
    }, EXCHANGE_RATES_REFRESH_INTERVAL_MS)
  }, [fetchExchangeRatesSilently, isAuthenticated])

  const stopExchangeRatesTimer = useCallback(() => {
    if (exchangeRatesTimerRef.current) {
      clearInterval(exchangeRatesTimerRef.current)
      exchangeRatesTimerRef.current = null
    }
  }, [])

  const fetchExchangeRates = useCallback(async () => {
    if (!isAuthenticated) return

    try {
      setExchangeRatesLoading(true)
      setExchangeRatesError(null)
      const rates = await getExchangeRates(true)
      setExchangeRates(rates)

      if (!exchangeRatesTimerRef.current) {
        startExchangeRatesTimer()
      }

      waitForLazyInit().then(() => fetchExchangeRatesSilently())
    } catch (error) {
      console.error("Error fetching exchange rates:", error)
      setExchangeRatesError(t.common.fetchError)
    } finally {
      setExchangeRatesLoading(false)
    }
  }, [isAuthenticated, startExchangeRatesTimer, fetchExchangeRatesSilently, t])

  const refreshExchangeRates = useCallback(async () => {
    await fetchExchangeRates()
  }, [fetchExchangeRates])

  const fetchEntities = useCallback(async () => {
    if (!isAuthenticated) return

    try {
      setIsLoadingEntities(true)
      const data = await getEntities()
      setEntities(data.entities)
      setEntitiesLoaded(true)

      await fetchExchangeRates()
    } catch (error) {
      console.error("Error fetching entities:", error)
      showToast(t.common.fetchError, "error")
    } finally {
      setIsLoadingEntities(false)
    }
  }, [fetchExchangeRates, isAuthenticated, showToast, t])

  const fetchSettings = useCallback(
    async (keys?: SettingsKey[]) => {
      try {
        setIsLoadingSettings(true)
        const data = await getSettings(keys)
        setSettings(prev =>
          mergeSettingsWithDefaults(keys?.length ? { ...prev, ...data } : data),
        )
      } catch (error) {
        console.error("Error fetching settings:", error)
        showToast(t.settings.fetchError, "error")
      } finally {
        setIsLoadingSettings(false)
      }
    },
    [showToast, t],
  )

  const saveSettingsData = useCallback(
    async (
      settingsData: Partial<AppSettings>,
      options?: { silent?: boolean },
    ) => {
      try {
        await saveSettings(stripEmptySheetsGlobals(settingsData))
        setSettings(prev =>
          mergeSettingsWithDefaults({ ...prev, ...settingsData }),
        )
        if (!options?.silent) {
          showToast(t.settings.saveSuccess, "success")
        }
        return true
      } catch (error) {
        console.error("Error saving settings:", error)
        showToast(t.settings.saveError, "error")
        return false
      }
    },
    [showToast, t],
  )

  const updateEntityStatus = useCallback(
    (entityId: string, status: EntityStatus) => {
      setEntities(prevEntities =>
        prevEntities.map(entity =>
          entity.id === entityId
            ? {
                ...entity,
                status,
              }
            : entity,
        ),
      )
    },
    [],
  )

  const updateEntityLastFetch = useCallback(
    (entityId: string, features: string[]) => {
      const now = new Date().toISOString()
      setEntities(prevEntities =>
        prevEntities.map(entity =>
          entity.id === entityId
            ? {
                ...entity,
                last_fetch: {
                  ...entity.last_fetch,
                  ...Object.fromEntries(features.map(f => [f, now])),
                },
              }
            : entity,
        ),
      )
    },
    [],
  )

  const updateEntityVirtualFeatures = useCallback(
    (entityId: string, features: string[]) => {
      const now = new Date().toISOString()
      setEntities(prevEntities =>
        prevEntities.map(entity =>
          entity.id === entityId
            ? {
                ...entity,
                virtual_features: {
                  ...entity.virtual_features,
                  ...Object.fromEntries(features.map(f => [f, now])),
                },
              }
            : entity,
        ),
      )
    },
    [],
  )

  const updateEntityAccount = useCallback(
    (entityId: string, accountId: string, accountName?: string | null) => {
      setEntities(prevEntities =>
        prevEntities.map(entity => {
          if (entity.id !== entityId) return entity
          const existing = entity.accounts || []
          const existingAccount = existing.find(a => a.id === accountId)
          if (existingAccount) {
            if (
              accountName === undefined ||
              existingAccount.name === accountName
            ) {
              return entity
            }
            return {
              ...entity,
              accounts: existing.map(account =>
                account.id === accountId
                  ? { ...account, name: accountName }
                  : account,
              ),
            }
          }
          return {
            ...entity,
            accounts: [
              ...existing,
              {
                id: accountId,
                name: accountName ?? null,
                status: EntityStatus.CONNECTED,
              },
            ],
          }
        }),
      )
    },
    [],
  )

  const fetchExternalIntegrations = useCallback(async (force?: boolean) => {
    if (!force && externalIntegrationsLoaded.current) return
    try {
      setExternalIntegrationsLoading(true)
      const data = await getExternalIntegrations()
      setExternalIntegrations(data.integrations)
      externalIntegrationsLoaded.current = true
    } catch (error) {
      console.error("Error fetching external integrations:", error)
    } finally {
      setExternalIntegrationsLoading(false)
    }
  }, [])

  const setOnTrackedUpdateCompleted = useCallback(
    (callback: ((entityIds: string[]) => Promise<void>) | null) => {
      onTrackedUpdateCompletedRef.current = callback
    },
    [],
  )

  // The backend throttles this call with the interval stored in the settings
  const updateQuotesIfNeeded = useCallback(async () => {
    try {
      await fetchExchangeRatesSilently()
      const result = await updateQuotesManualPositions()
      if (result?.changed) {
        await onTrackedUpdateCompletedRef.current?.(result.changedEntities)
      }
    } catch (error) {
      console.error("Error updating manual positions quotes:", error)
      reportError(error, { phase: "update_tracked_quotes" })
    }
  }, [fetchExchangeRatesSilently])

  const updateLoansIfNeeded = useCallback(async () => {
    const now = Date.now()

    const lastCallTimeStr = localStorage.getItem(LAST_UPDATE_LOANS_KEY)
    const lastCallTime = lastCallTimeStr ? parseInt(lastCallTimeStr, 10) : null

    if (
      lastCallTime === null ||
      now - lastCallTime >= LOANS_UPDATE_INTERVAL_MS
    ) {
      try {
        const result = await updateTrackedLoans()
        localStorage.setItem(LAST_UPDATE_LOANS_KEY, now.toString())
        if (result?.changed) {
          await onTrackedUpdateCompletedRef.current?.(result.changedEntities)
        }
      } catch (error) {
        console.error("Error updating tracked loans:", error)
        reportError(error, { phase: "update_tracked_loans" })
      }
    }
  }, [LAST_UPDATE_LOANS_KEY, LOANS_UPDATE_INTERVAL_MS])

  const runTrackedUpdatesIfNeeded = useCallback(async () => {
    await waitForLazyInit()
    updateQuotesIfNeeded()
    updateLoansIfNeeded()
  }, [updateQuotesIfNeeded, updateLoansIfNeeded])

  useEffect(() => {
    if (isAuthenticated && !initialFetchDone.current) {
      fetchEntities()
      fetchSettings()
      initialFetchDone.current = true
    } else if (!isAuthenticated) {
      stopExchangeRatesTimer()
      setEntitiesLoaded(false)
      externalIntegrationsLoaded.current = false
      initialFetchDone.current = false
    }
  }, [fetchEntities, fetchSettings, isAuthenticated, stopExchangeRatesTimer])

  useEffect(() => {
    return () => {
      stopExchangeRatesTimer()
    }
  }, [stopExchangeRatesTimer])

  return (
    <AppContext.Provider
      value={{
        entities,
        entitiesLoaded,
        isLoadingEntities,
        featureFlags,
        toast,
        settings,
        isLoadingSettings,
        exchangeRates,
        exchangeRatesLoading,
        exchangeRatesError,
        externalIntegrations,
        externalIntegrationsLoading,
        exportState,
        setExportState,
        fetchEntities,
        updateEntityStatus,
        updateEntityLastFetch,
        updateEntityVirtualFeatures,
        updateEntityAccount,
        showToast,
        hideToast,
        fetchSettings,
        saveSettings: saveSettingsData,
        refreshExchangeRates,
        fetchExternalIntegrations,
        setOnTrackedUpdateCompleted,
        runTrackedUpdatesIfNeeded,
      }}
    >
      {children}
    </AppContext.Provider>
  )
}

export const useAppContext = () => {
  const context = useContext(AppContext)
  if (!context) {
    throw new Error("useAppContext must be used within an AppProvider")
  }
  return context
}
