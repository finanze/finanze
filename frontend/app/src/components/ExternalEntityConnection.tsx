import { useState, useEffect, useCallback, useRef } from "react"
import { motion, AnimatePresence, useReducedMotion } from "framer-motion"
import type { PluginListenerHandle } from "@capacitor/core"
import { useAppContext } from "@/context/AppContext"
import { useEntityWorkflow } from "@/context/EntityWorkflowContext"
import { useDetectedCountry } from "@/hooks/useDetectedCountry"
import { useI18n } from "@/i18n"
import { Button } from "@/components/ui/Button"
import { Input } from "@/components/ui/Input"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Card } from "@/components/ui/Card"
import { AdaptiveLogo } from "@/components/ui/AdaptiveLogo"
import { Badge } from "@/components/ui/Badge"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import {
  ENABLE_BANKING_PANEL_URL,
  EnableBankingGuide,
  type EnableBankingProblem,
} from "@/components/EnableBankingGuide"
import { CountryFlag } from "@/components/CountryFlag"
import {
  Search,
  Landmark,
  Check,
  X,
  ChevronDown,
  User,
  Briefcase,
} from "lucide-react"
import {
  Entity,
  ExternalEntityConnectionResult,
  ExternalEntityPsuType,
  ExternalEntitySetupResponseCode,
  ExternalIntegrationType,
  ExternalIntegrationStatus,
} from "@/types"
import {
  getExternalEntityCandidates,
  connectExternalEntity,
  completeExternalEntityConnection,
  getImageUrl,
  disconnectExternalEntity,
} from "@/services/api"
import { AVAILABLE_COUNTRIES, isBankCountry } from "@/constants/countries"
import { isNativeMobile, isWeb } from "@/lib/platform"
import {
  INTEGRATION_OAUTH_PARAM,
  closeExternalAuthBrowser,
  openExternalAuthLink,
} from "@/lib/externalAuth"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"
import { cn } from "@/lib/utils"
import { getIntegrationName } from "@/lib/integrations"

export const ENABLE_BANKING_PROVIDER = "ENABLE_BANKING"

const NO_ACCOUNTS_CODE = "EXTERNAL_ENTITY_NO_ACCOUNTS"
const REDIRECT_NOT_ALLOWED_CODE = "EXTERNAL_PROVIDER_REDIRECT_NOT_ALLOWED"
const MAX_REASON_LENGTH = 200
const REASON_TOAST_DURATION_MS = 12000

function shortenReason(reason: string | null): string | null {
  const text = reason?.trim()
  if (!text) return null
  return text.length > MAX_REASON_LENGTH
    ? `${text.slice(0, MAX_REASON_LENGTH)}…`
    : text
}

function buildWebCompletionUrl(): string | undefined {
  if (!isWeb()) return undefined
  return `${window.location.origin}${window.location.pathname}#/entities`
}

interface ExternalCandidate {
  id: string
  name: string
  bic: string
  icon?: string | null
  psu_types?: string[] | null
}

function listSupportedPsuTypes(
  psuTypes?: string[] | null,
): ExternalEntityPsuType[] {
  return Object.values(ExternalEntityPsuType).filter(type =>
    psuTypes?.includes(type),
  )
}

export function useExternalEntityConnection() {
  const {
    entities,
    fetchEntities,
    showToast,
    externalIntegrations,
    fetchExternalIntegrations,
    settings,
  } = useAppContext()
  const { setView } = useEntityWorkflow()
  const { t } = useI18n()
  const detectedCountry = useDetectedCountry()

  const [showAddExternalEntity, setShowAddExternalEntity] = useState(false)
  const [selectedProvider, setSelectedProvider] = useState<string | null>(null)
  const [selectedCountry, setSelectedCountry] = useState<string | null>(null)
  const [candidatesLoading, setCandidatesLoading] = useState(false)
  const candidatesRequestRef = useRef(0)
  const [candidatesError, setCandidatesError] = useState<string | null>(null)
  const [candidatesNoLinkedAccounts, setCandidatesNoLinkedAccounts] =
    useState(false)
  const [externalCandidates, setExternalCandidates] = useState<
    ExternalCandidate[]
  >([])
  const [connectingInstitutionId, setConnectingInstitutionId] = useState<
    string | null
  >(null)
  const [showCompleteExternalModal, setShowCompleteExternalModal] =
    useState(false)
  const [externalLink, setExternalLink] = useState<string | null>(null)
  // External entity id returned by connect endpoint (used to complete)
  const [externalEntityId, setExternalEntityId] = useState<string | null>(null)
  // Provider of the pending completion (used to tailor the modal actions)
  const [externalCompleteProvider, setExternalCompleteProvider] = useState<
    string | null
  >(null)
  const [completingConnection, setCompletingConnection] = useState(false)
  const [providerProblem, setProviderProblem] =
    useState<EnableBankingProblem | null>(null)
  const rejectedConnectionRef = useRef<(() => Promise<void>) | null>(null)
  const [retryingLink, setRetryingLink] = useState(false)
  const [alreadyLinked, setAlreadyLinked] = useState(false)
  const [candidateIcons, setCandidateIcons] = useState<Record<string, string>>(
    {},
  )
  const [institutionSearch, setInstitutionSearch] = useState("")
  const [ebConfirmInstitutionId, setEbConfirmInstitutionId] = useState<
    string | null
  >(null)
  const [ebConfirmPsuType, setEbConfirmPsuType] =
    useState<ExternalEntityPsuType | null>(null)
  const [expandedPsuInstitutionId, setExpandedPsuInstitutionId] = useState<
    string | null
  >(null)
  // Linking existing externally provided entity
  const [linkingExternalEntityId, setLinkingExternalEntityId] = useState<
    string | null
  >(null)

  useEffect(() => {
    fetchExternalIntegrations()
  }, [fetchExternalIntegrations])

  const enabledEntityProviders = externalIntegrations.filter(
    integ =>
      integ.type === ExternalIntegrationType.ENTITY_PROVIDER &&
      integ.status === ExternalIntegrationStatus.ON &&
      integ.available,
  )

  const hasProviderIntegration = enabledEntityProviders.length > 0

  const hasAvailableEntityProvider = externalIntegrations.some(
    integ =>
      integ.type === ExternalIntegrationType.ENTITY_PROVIDER && integ.available,
  )

  const taxResidenceCountry =
    settings.general.taxResidenceCountry ?? detectedCountry?.code
  const defaultCountry =
    taxResidenceCountry && isBankCountry(taxResidenceCountry)
      ? taxResidenceCountry
      : null

  const startCountrySelection = (provider: string | null) => {
    setSelectedProvider(provider)
    setAlreadyLinked(false)
    if (provider && defaultCountry) {
      void fetchCandidates(defaultCountry, provider)
    } else {
      handleChangeCountry()
    }
  }

  const openAddExternalEntity = () => {
    setShowAddExternalEntity(true)
    startCountrySelection(
      enabledEntityProviders.length === 1 ? enabledEntityProviders[0].id : null,
    )
  }

  const closeAddExternalEntity = () => {
    setShowAddExternalEntity(false)
    setEbConfirmInstitutionId(null)
    setExpandedPsuInstitutionId(null)
  }

  const handleSelectProvider = (providerId: string) => {
    startCountrySelection(providerId)
  }

  const fetchCandidates = async (
    country: string,
    provider: string | null = selectedProvider,
  ) => {
    const request = ++candidatesRequestRef.current
    const isStale = () => request !== candidatesRequestRef.current
    setSelectedCountry(country)
    setCandidatesLoading(true)
    setCandidatesError(null)
    setCandidatesNoLinkedAccounts(false)
    setExternalCandidates([])
    setInstitutionSearch("")
    setExpandedPsuInstitutionId(null)
    try {
      const res = await getExternalEntityCandidates(country, provider)
      if (isStale()) return
      const sorted = [...(res.entities || [])].sort((a, b) =>
        a.name.localeCompare(b.name),
      )
      setExternalCandidates(sorted)
    } catch (e: any) {
      if (isStale()) return
      if (e?.code === "EXTERNAL_PROVIDER_APP_NOT_LINKED") {
        setCandidatesNoLinkedAccounts(true)
      } else {
        setCandidatesError(e?.message || "error")
      }
    } finally {
      if (!isStale()) setCandidatesLoading(false)
    }
  }

  const handleChangeCountry = () => {
    candidatesRequestRef.current += 1
    setCandidatesLoading(false)
    setSelectedCountry(null)
    setExternalCandidates([])
    setCandidatesError(null)
    setCandidatesNoLinkedAccounts(false)
    setInstitutionSearch("")
  }

  const openCompletion = async (
    id: string,
    link: string,
    provider: string | null,
  ) => {
    setExternalEntityId(id)
    setExternalCompleteProvider(provider)
    setExternalLink(link)
    setProviderProblem(null)
    setShowCompleteExternalModal(true)
    await openExternalAuthLink(link)
  }

  const showConnectionError = (
    error: any,
    connectAgain: () => Promise<void>,
  ) => {
    if (error?.code !== REDIRECT_NOT_ALLOWED_CODE) {
      showToast(t.entities.externalLinkError, "error")
      return
    }
    rejectedConnectionRef.current = connectAgain
    setProviderProblem("redirectUrl")
    setShowCompleteExternalModal(true)
  }

  const requestEntityLink = async (
    id: string,
    provider: string | null,
    relink: boolean,
  ) => {
    const result: ExternalEntityConnectionResult = await connectExternalEntity({
      external_entity_id: id,
      ...(relink ? { relink } : {}),
      completion_url: buildWebCompletionUrl(),
    })
    if (result.code === ExternalEntitySetupResponseCode.ALREADY_LINKED) {
      setShowCompleteExternalModal(false)
      await fetchEntities()
    } else if (
      result.code === ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK &&
      result.link &&
      result.id
    ) {
      await openCompletion(result.id, result.link, provider)
    }
  }

  const linkExistingEntity = async (
    id: string,
    provider: string | null,
    relink = false,
  ) => {
    try {
      await requestEntityLink(id, provider, relink)
    } catch (error) {
      showConnectionError(error, () => linkExistingEntity(id, provider, relink))
    }
  }

  const handleConnectExternalEntity = async (
    institutionId: string,
    psuType?: ExternalEntityPsuType | null,
  ) => {
    setConnectingInstitutionId(institutionId)
    setAlreadyLinked(false)
    try {
      const result: ExternalEntityConnectionResult =
        await connectExternalEntity({
          institution_id: institutionId,
          provider: selectedProvider,
          completion_url: buildWebCompletionUrl(),
          ...(psuType ? { psu_type: psuType } : {}),
        })
      if (result.code === ExternalEntitySetupResponseCode.ALREADY_LINKED) {
        setAlreadyLinked(true)
        setShowCompleteExternalModal(false)
        await fetchEntities()
      } else if (
        result.code === ExternalEntitySetupResponseCode.CONTINUE_WITH_LINK &&
        result.link &&
        result.id
      ) {
        setShowAddExternalEntity(false)
        await openCompletion(result.id, result.link, selectedProvider)
      }
    } catch (error) {
      showConnectionError(error, () =>
        handleConnectExternalEntity(institutionId, psuType),
      )
    } finally {
      setConnectingInstitutionId(null)
    }
  }

  const continueInstitutionSelection = (
    institutionId: string,
    psuType: ExternalEntityPsuType | null,
  ) => {
    if (selectedProvider === ENABLE_BANKING_PROVIDER) {
      setEbConfirmPsuType(psuType)
      setEbConfirmInstitutionId(institutionId)
      return
    }
    handleConnectExternalEntity(institutionId, psuType)
  }

  const handleSelectInstitution = (candidate: ExternalCandidate) => {
    const psuTypes = listSupportedPsuTypes(candidate.psu_types)
    if (psuTypes.length > 1) {
      setExpandedPsuInstitutionId(prev =>
        prev === candidate.id ? null : candidate.id,
      )
      return
    }
    setExpandedPsuInstitutionId(null)
    continueInstitutionSelection(
      candidate.id,
      psuTypes.length === 1 ? psuTypes[0] : null,
    )
  }

  const handlePsuTypeSelected = (
    institutionId: string,
    psuType: ExternalEntityPsuType,
  ) => {
    setExpandedPsuInstitutionId(null)
    continueInstitutionSelection(institutionId, psuType)
  }

  // Continue link for externally provided entities that require login
  const handleContinueExternalEntityLink = async (entity: Entity) => {
    if (!entity.external_entity_id) return
    setLinkingExternalEntityId(entity.id)
    try {
      await linkExistingEntity(
        entity.external_entity_id,
        entity.provider ?? null,
      )
    } finally {
      setLinkingExternalEntityId(null)
    }
  }

  const handleDisconnectExternalProvided = async (entity: Entity) => {
    if (!entity.external_entity_id) return
    try {
      await disconnectExternalEntity(entity.external_entity_id)
      await fetchEntities()
    } catch {
      // ignore
    }
  }

  const handleRelinkExternalProvided = async (entity: Entity) => {
    if (!entity.external_entity_id) return
    setLinkingExternalEntityId(entity.id)
    try {
      await linkExistingEntity(
        entity.external_entity_id,
        entity.provider ?? null,
        true,
      )
    } finally {
      setLinkingExternalEntityId(null)
    }
  }

  const linkedBank = entities.find(
    entity =>
      !!externalEntityId && entity.external_entity_id === externalEntityId,
  )

  const handleRetryExternalLink = async () => {
    setRetryingLink(true)
    try {
      if (providerProblem === "redirectUrl") {
        await rejectedConnectionRef.current?.()
      } else if (externalEntityId) {
        await linkExistingEntity(
          externalEntityId,
          linkedBank?.provider ?? ENABLE_BANKING_PROVIDER,
        )
      }
    } finally {
      setRetryingLink(false)
    }
  }

  const showCompletionError = useCallback(
    async (error: any, entityId: string) => {
      if (error?.code !== NO_ACCOUNTS_CODE) {
        showToast(t.entities.externalLinkError, "error")
        return
      }
      setExternalEntityId(entityId)
      setProviderProblem("sharedAccounts")
      setShowCompleteExternalModal(true)
      await fetchEntities()
    },
    [fetchEntities, showToast, t],
  )

  const handleCompleteExternalConnection = async () => {
    if (!externalEntityId) return
    setCompletingConnection(true)
    try {
      await completeExternalEntityConnection(externalEntityId)
      await fetchEntities()
      setView("entities")
      setShowCompleteExternalModal(false)
    } catch (error) {
      await showCompletionError(error, externalEntityId)
    } finally {
      setCompletingConnection(false)
    }
  }

  const handleExternalCompleteUrl = useCallback(
    async (url: string) => {
      if (!url.startsWith("finanze://external/complete")) return
      let code: string | null
      let state: string | null
      let error: string | null
      let reason: string | null
      try {
        const urlObj = new URL(url)
        code = urlObj.searchParams.get("code")
        state = urlObj.searchParams.get("state")
        error = urlObj.searchParams.get("error")
        reason = shortenReason(urlObj.searchParams.get("error_description"))
      } catch {
        return
      }

      const entityId = state || externalEntityId
      if (error || !entityId) {
        await closeExternalAuthBrowser()
        setShowCompleteExternalModal(false)
        showToast(
          reason
            ? t.entities.externalLinkErrorReason.replace(
                "{reason}",
                () => reason,
              )
            : t.entities.externalLinkError,
          "error",
          {
            reportable: false,
            ...(reason ? { duration: REASON_TOAST_DURATION_MS } : {}),
          },
        )
        return
      }

      await closeExternalAuthBrowser()
      setProviderProblem(null)
      setShowCompleteExternalModal(true)
      setCompletingConnection(true)
      try {
        await completeExternalEntityConnection(entityId, code)
        await fetchEntities()
        setShowCompleteExternalModal(false)
        setView("entities")
        showToast(t.entities.externalLinkSuccess, "success")
      } catch (error) {
        await showCompletionError(error, entityId)
      } finally {
        setCompletingConnection(false)
      }
    },
    [
      externalEntityId,
      fetchEntities,
      setView,
      showCompletionError,
      showToast,
      t,
    ],
  )

  // Listen for the external entity completion deep link (desktop)
  useEffect(() => {
    if (!window.ipcAPI?.onExternalCompleteUrl) return
    const unsubscribe = window.ipcAPI.onExternalCompleteUrl(async payload => {
      await handleExternalCompleteUrl(payload.url)
    })
    return () => unsubscribe?.()
  }, [handleExternalCompleteUrl])

  // Listen for the external entity completion deep link (mobile)
  useEffect(() => {
    if (!isNativeMobile()) return

    let cleanup: (() => void) | undefined
    let mounted = true

    import("@capacitor/app").then(({ App }) => {
      if (!mounted) return
      const listener = App.addListener(
        "appUrlOpen",
        ({ url }: { url: string }) => {
          void handleExternalCompleteUrl(url)
        },
      )
      cleanup = () => {
        listener.then((l: PluginListenerHandle) => l.remove())
      }
    })

    return () => {
      mounted = false
      cleanup?.()
    }
  }, [handleExternalCompleteUrl])

  // Handle the external entity completion return (web/Docker). The provider
  // page redirects the browser back to this app with the code/state in the
  // query string; pick them up on mount and complete the connection.
  useEffect(() => {
    if (!isWeb()) return
    const params = new URLSearchParams(window.location.search)
    if (params.get(INTEGRATION_OAUTH_PARAM)) return
    const code = params.get("code")
    const state = params.get("state")
    const error = params.get("error")
    const reason = params.get("error_description")
    if (!code && !state && !error) return

    const out = new URLSearchParams()
    if (code) out.set("code", code)
    if (state) out.set("state", state)
    if (error) out.set("error", error)
    if (reason) out.set("error_description", reason)
    void handleExternalCompleteUrl(
      `finanze://external/complete?${out.toString()}`,
    )

    window.history.replaceState(
      {},
      "",
      window.location.pathname + window.location.hash,
    )
  }, [handleExternalCompleteUrl])

  // Load candidate icons when list changes
  useEffect(() => {
    let cancelled = false
    const load = async () => {
      const entries: [string, string][] = []
      for (const c of externalCandidates) {
        if (!c.icon) continue
        try {
          const src = c.icon
            ? c.icon.startsWith("/")
              ? await getImageUrl(c.icon)
              : c.icon
            : ""
          if (!cancelled && src) entries.push([c.id, src])
        } catch {
          // ignore
        }
      }
      if (!cancelled && entries.length > 0) {
        setCandidateIcons(prev => ({ ...prev, ...Object.fromEntries(entries) }))
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [externalCandidates])

  const dismissCompleteModal = async () => {
    setShowCompleteExternalModal(false)
    try {
      await fetchEntities()
    } catch {
      /* ignore */
    }
    setView("entities")
  }

  useModalBackHandler(showAddExternalEntity, closeAddExternalEntity)
  useModalBackHandler(showCompleteExternalModal, dismissCompleteModal)
  useModalBackLock(showCompleteExternalModal && completingConnection)

  return {
    // Providers
    enabledEntityProviders,
    hasProviderIntegration,
    hasAvailableEntityProvider,
    // Add external entity modal state
    showAddExternalEntity,
    selectedProvider,
    selectedCountry,
    candidatesLoading,
    candidatesError,
    candidatesNoLinkedAccounts,
    externalCandidates,
    connectingInstitutionId,
    candidateIcons,
    institutionSearch,
    setInstitutionSearch,
    alreadyLinked,
    ebConfirmInstitutionId,
    setEbConfirmInstitutionId,
    ebConfirmPsuType,
    expandedPsuInstitutionId,
    // Complete modal state
    showCompleteExternalModal,
    externalLink,
    externalCompleteProvider,
    completingConnection,
    providerProblem,
    linkedBank,
    retryingLink,
    // Linking existing externally provided entity
    linkingExternalEntityId,
    // Handlers
    openAddExternalEntity,
    closeAddExternalEntity,
    handleSelectProvider,
    fetchCandidates,
    handleChangeCountry,
    handleConnectExternalEntity,
    handleSelectInstitution,
    handlePsuTypeSelected,
    handleContinueExternalEntityLink,
    handleDisconnectExternalProvided,
    handleRelinkExternalProvided,
    handleCompleteExternalConnection,
    handleRetryExternalLink,
    dismissCompleteModal,
  }
}

export type ExternalEntityConnection = ReturnType<
  typeof useExternalEntityConnection
>

export function ExternalEntityConnectionModals({
  conn,
}: {
  conn: ExternalEntityConnection
}) {
  const { t } = useI18n()
  const reducedMotion = useReducedMotion()
  const psuTypeMeta = (psuType: ExternalEntityPsuType) =>
    psuType === ExternalEntityPsuType.BUSINESS
      ? {
          label: t.entities.psuTypeBusiness,
          Icon: Briefcase,
          tone: "bg-violet-50 text-violet-700 dark:bg-violet-500/15 dark:text-violet-300",
        }
      : {
          label: t.entities.psuTypePersonal,
          Icon: User,
          tone: "bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300",
        }
  const {
    enabledEntityProviders,
    showAddExternalEntity,
    selectedProvider,
    selectedCountry,
    candidatesLoading,
    candidatesError,
    candidatesNoLinkedAccounts,
    externalCandidates,
    connectingInstitutionId,
    candidateIcons,
    institutionSearch,
    setInstitutionSearch,
    alreadyLinked,
    ebConfirmInstitutionId,
    setEbConfirmInstitutionId,
    ebConfirmPsuType,
    expandedPsuInstitutionId,
    showCompleteExternalModal,
    externalLink,
    externalCompleteProvider,
    completingConnection,
    providerProblem,
    linkedBank,
    retryingLink,
    closeAddExternalEntity,
    handleSelectProvider,
    fetchCandidates,
    handleChangeCountry,
    handleConnectExternalEntity,
    handleSelectInstitution,
    handlePsuTypeSelected,
    handleCompleteExternalConnection,
    handleRetryExternalLink,
    dismissCompleteModal,
  } = conn
  const guide = completingConnection ? null : providerProblem

  const ebCandidate = externalCandidates.find(
    c => c.id === ebConfirmInstitutionId,
  )
  const ebPsu = ebConfirmPsuType ? psuTypeMeta(ebConfirmPsuType) : null

  return (
    <>
      {/* Add External Entity Modal */}
      <AnimatePresence>
        {showAddExternalEntity && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[70] p-4"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="bg-white dark:bg-black rounded-lg shadow-2xl border border-gray-200 dark:border-gray-700 w-full max-w-4xl max-h-[85vh] flex flex-col"
            >
              <div className="flex flex-col h-full min-h-0">
                <div className="flex items-center justify-between gap-4 px-6 pt-6 pb-4 border-b border-gray-200 dark:border-gray-700">
                  <h3 className="text-lg font-semibold">
                    {t.entities.addExternalEntity}
                  </h3>
                  <button
                    onClick={closeAddExternalEntity}
                    className="p-1.5 rounded-full text-gray-500 hover:bg-gray-100 hover:text-gray-900 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-100 transition-colors shrink-0"
                    aria-label={t.common.close}
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
                <div className="flex-1 overflow-y-auto p-6 space-y-8 min-h-0">
                  {enabledEntityProviders.length > 1 && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">
                        {t.entities.selectProvider}
                      </h4>
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                        {enabledEntityProviders.map(provider => (
                          <button
                            key={provider.id}
                            onClick={() => handleSelectProvider(provider.id)}
                            aria-pressed={selectedProvider === provider.id}
                            className={`border rounded-md py-3 px-3 text-sm font-medium transition-colors flex items-center justify-center gap-2 ${selectedProvider === provider.id ? "bg-gray-200 dark:bg-gray-800 border-gray-400 dark:border-gray-600" : "hover:bg-gray-100 dark:hover:bg-gray-900 border-gray-200 dark:border-gray-700"}`}
                          >
                            <AdaptiveLogo
                              src={`icons/external-integrations/${provider.id}.png`}
                              alt={getIntegrationName(t, provider.id, provider)}
                              className="w-6 h-6 rounded-md flex items-center justify-center overflow-hidden flex-shrink-0"
                              imgClassName="w-6 h-6 object-contain"
                              lightBgClassName="bg-white p-0.5"
                            />
                            <span className="truncate">
                              {getIntegrationName(t, provider.id, provider)}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                  {enabledEntityProviders.length === 1 && (
                    <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
                      <AdaptiveLogo
                        src={`icons/external-integrations/${enabledEntityProviders[0].id}.png`}
                        alt={getIntegrationName(
                          t,
                          enabledEntityProviders[0].id,
                          enabledEntityProviders[0],
                        )}
                        className="w-5 h-5 rounded flex items-center justify-center overflow-hidden flex-shrink-0"
                        imgClassName="w-5 h-5 object-contain"
                        lightBgClassName="bg-white p-0.5"
                      />
                      <span className="truncate">
                        {t.entities.via.replace(
                          "{provider}",
                          getIntegrationName(
                            t,
                            enabledEntityProviders[0].id,
                            enabledEntityProviders[0],
                          ),
                        )}
                      </span>
                    </div>
                  )}
                  {selectedProvider && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">
                        {t.entities.selectCountry}
                      </h4>
                      {selectedCountry ? (
                        <div className="flex items-center justify-between gap-2 border rounded-md px-3 py-2 border-gray-200 dark:border-gray-700">
                          <div className="flex items-center gap-2 min-w-0">
                            <CountryFlag
                              code={selectedCountry}
                              className="h-5 w-[30px] shrink-0"
                            />
                            <span className="text-sm font-medium">
                              {selectedCountry}
                            </span>
                          </div>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={handleChangeCountry}
                          >
                            {t.entities.changeCountry}
                          </Button>
                        </div>
                      ) : (
                        <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-8 lg:grid-cols-10 gap-2">
                          {AVAILABLE_COUNTRIES.filter(
                            code => code !== "XX",
                          ).map(code => (
                            <button
                              key={code}
                              onClick={() => fetchCandidates(code)}
                              className="border rounded-md py-2 text-sm flex flex-col items-center justify-center gap-1 transition-colors hover:bg-gray-100 dark:hover:bg-gray-800 border-gray-200 dark:border-gray-700"
                            >
                              <CountryFlag
                                code={code}
                                className="h-5 w-[30px]"
                              />
                              <span className="text-[10px] font-medium">
                                {code}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {selectedProvider && selectedCountry && (
                    <div>
                      <h4 className="text-sm font-medium mb-2">
                        {t.entities.selectInstitution}
                      </h4>
                      {candidatesLoading && (
                        <div className="py-8 flex justify-center">
                          <LoadingSpinner size="lg" />
                        </div>
                      )}
                      {candidatesError && (
                        <div className="text-sm text-red-600 dark:text-red-400">
                          {candidatesError}
                        </div>
                      )}
                      {candidatesNoLinkedAccounts && (
                        <div className="text-sm text-amber-600 dark:text-amber-400">
                          {t.entities.enableBankingNoLinkedAccountsBefore}{" "}
                          <a
                            href={ENABLE_BANKING_PANEL_URL}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="underline text-primary"
                          >
                            {t.entities.enableBankingNoLinkedAccountsLinkLabel}
                          </a>
                          {t.entities.enableBankingNoLinkedAccountsAfter}
                        </div>
                      )}
                      {!candidatesLoading &&
                        !candidatesError &&
                        !candidatesNoLinkedAccounts &&
                        externalCandidates.length > 0 && (
                          <div className="relative mb-3">
                            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400 pointer-events-none" />
                            <Input
                              value={institutionSearch}
                              onChange={e =>
                                setInstitutionSearch(e.target.value)
                              }
                              placeholder={t.entities.searchInstitutions}
                              className="pl-9"
                            />
                          </div>
                        )}
                      {!candidatesLoading &&
                        !candidatesError &&
                        !candidatesNoLinkedAccounts &&
                        (() => {
                          const query = institutionSearch.trim().toLowerCase()
                          const filteredCandidates = query
                            ? externalCandidates.filter(
                                c =>
                                  c.name.toLowerCase().includes(query) ||
                                  (c.bic || "").toLowerCase().includes(query),
                              )
                            : externalCandidates
                          return (
                            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 items-start gap-4">
                              {filteredCandidates.length === 0 && (
                                <div className="text-sm text-gray-500 dark:text-gray-400 col-span-full">
                                  {t.entities.noInstitutionsFound}
                                </div>
                              )}
                              {filteredCandidates.map(c => {
                                const isConnecting =
                                  connectingInstitutionId === c.id
                                const isOtherConnecting =
                                  !!connectingInstitutionId &&
                                  connectingInstitutionId !== c.id
                                const isExpanded =
                                  expandedPsuInstitutionId === c.id
                                const psuTypes = listSupportedPsuTypes(
                                  c.psu_types,
                                )
                                const iconSrc = candidateIcons[c.id]
                                return (
                                  <Card
                                    key={c.id}
                                    className={`p-4 flex flex-col justify-center min-h-[5rem] border transition-colors group ${
                                      isOtherConnecting
                                        ? "opacity-40 cursor-not-allowed border-gray-200 dark:border-gray-700"
                                        : "cursor-pointer border-gray-200 dark:border-gray-700 hover:border-primary/60 dark:hover:border-primary/60"
                                    }`}
                                    onClick={() => {
                                      if (isOtherConnecting) return
                                      handleSelectInstitution(c)
                                    }}
                                  >
                                    {isConnecting ? (
                                      <div className="w-full flex flex-col items-center justify-center gap-2">
                                        <LoadingSpinner size="sm" />
                                        <span className="text-xs text-gray-600 dark:text-gray-300">
                                          {t.entities.connecting}
                                        </span>
                                      </div>
                                    ) : (
                                      <>
                                        <div className="w-full flex items-center gap-4">
                                          <div className="w-10 h-10 rounded-md flex items-center justify-center overflow-hidden flex-shrink-0">
                                            {iconSrc ? (
                                              <AdaptiveLogo
                                                src={iconSrc}
                                                alt={c.name}
                                                className="w-10 h-10 rounded-md flex items-center justify-center overflow-hidden"
                                                imgClassName="w-10 h-10 object-contain"
                                                lightBgClassName="bg-white p-0.5"
                                              />
                                            ) : (
                                              <Landmark className="h-5 w-5 text-gray-500" />
                                            )}
                                          </div>
                                          <div className="min-w-0 flex-1">
                                            <div className="font-medium truncate group-hover:text-primary">
                                              {c.name}
                                            </div>
                                            <div className="text-xs text-gray-500 dark:text-gray-400 mt-1 truncate">
                                              {c.bic}
                                            </div>
                                          </div>
                                          {psuTypes.length > 1 && (
                                            <ChevronDown
                                              className={cn(
                                                "h-4 w-4 shrink-0 text-gray-500 transition-transform duration-200 motion-reduce:transition-none",
                                                isExpanded && "rotate-180",
                                              )}
                                            />
                                          )}
                                        </div>
                                        {psuTypes.length > 1 && (
                                          <div
                                            aria-hidden={!isExpanded}
                                            inert={!isExpanded}
                                            onClick={e => e.stopPropagation()}
                                          >
                                            <AnimatePresence initial={false}>
                                              {isExpanded && (
                                                <motion.div
                                                  className="-mx-1 overflow-hidden"
                                                  initial={{
                                                    height: 0,
                                                    opacity: 0,
                                                  }}
                                                  animate={{
                                                    height: "auto",
                                                    opacity: 1,
                                                  }}
                                                  exit={{
                                                    height: 0,
                                                    opacity: 0,
                                                  }}
                                                  transition={{
                                                    duration: reducedMotion
                                                      ? 0
                                                      : 0.2,
                                                    ease: "easeOut",
                                                  }}
                                                >
                                                  <motion.div
                                                    role="group"
                                                    aria-label={
                                                      t.entities.psuTypeTitle
                                                    }
                                                    className="grid grid-cols-2 gap-2 px-1 pt-4 pb-1"
                                                    initial={{ y: -8 }}
                                                    animate={{ y: 0 }}
                                                    transition={{
                                                      duration: reducedMotion
                                                        ? 0
                                                        : 0.2,
                                                      ease: "easeOut",
                                                    }}
                                                  >
                                                    {psuTypes.map(psuType => {
                                                      const { label, Icon } =
                                                        psuTypeMeta(psuType)
                                                      return (
                                                        <Button
                                                          key={psuType}
                                                          variant="outline"
                                                          size="sm"
                                                          className="min-w-0 gap-1.5"
                                                          onClick={() =>
                                                            handlePsuTypeSelected(
                                                              c.id,
                                                              psuType,
                                                            )
                                                          }
                                                        >
                                                          <Icon className="h-4 w-4 shrink-0" />
                                                          <span className="truncate">
                                                            {label}
                                                          </span>
                                                        </Button>
                                                      )
                                                    })}
                                                  </motion.div>
                                                </motion.div>
                                              )}
                                            </AnimatePresence>
                                          </div>
                                        )}
                                      </>
                                    )}
                                  </Card>
                                )
                              })}
                            </div>
                          )
                        })()}
                      {alreadyLinked && (
                        <div className="mt-4 text-sm flex items-center gap-2 text-green-600 dark:text-green-400">
                          <Check className="h-4 w-4" />
                          {t.entities.alreadyLinked}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <ConfirmationDialog
        isOpen={!!ebConfirmInstitutionId}
        title={t.entities.enableBankingPrelinkTitle}
        details={
          ebCandidate && (
            <div className="mb-4 flex items-center gap-3 rounded-lg border border-border bg-muted/40 p-3">
              <div className="w-10 h-10 rounded-md flex items-center justify-center overflow-hidden flex-shrink-0">
                {candidateIcons[ebCandidate.id] ? (
                  <AdaptiveLogo
                    src={candidateIcons[ebCandidate.id]}
                    alt={ebCandidate.name}
                    className="w-10 h-10 rounded-md flex items-center justify-center overflow-hidden"
                    imgClassName="w-10 h-10 object-contain"
                    lightBgClassName="bg-white p-0.5"
                  />
                ) : (
                  <Landmark className="h-5 w-5 text-gray-500" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <div className="truncate font-semibold">{ebCandidate.name}</div>
                {ebPsu && (
                  <div className="mt-1.5 flex items-center gap-2">
                    <span className="text-xs text-muted-foreground">
                      {t.entities.psuTypeTitle}
                    </span>
                    <Badge
                      variant="outline"
                      className={cn(
                        "gap-1.5 border-transparent font-medium",
                        ebPsu.tone,
                      )}
                    >
                      <ebPsu.Icon className="h-3 w-3" />
                      {ebPsu.label}
                    </Badge>
                  </div>
                )}
              </div>
            </div>
          )
        }
        message={
          <span>
            {t.entities.enableBankingPrelinkMessageBefore}{" "}
            <a
              href={ENABLE_BANKING_PANEL_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="underline text-primary"
            >
              {t.entities.enableBankingPrelinkMessageLinkLabel}
            </a>
            {t.entities.enableBankingPrelinkMessageAfter}
          </span>
        }
        warning={<span>{t.entities.enableBankingPrelinkWarning}</span>}
        confirmText={t.common.confirm}
        cancelText={t.common.cancel}
        onConfirm={() => {
          const id = ebConfirmInstitutionId
          setEbConfirmInstitutionId(null)
          if (id) handleConnectExternalEntity(id, ebConfirmPsuType)
        }}
        onCancel={() => setEbConfirmInstitutionId(null)}
      />

      {/* Complete External Entity Connection Modal */}
      <AnimatePresence>
        {showCompleteExternalModal && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[70] p-4"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="relative bg-white dark:bg-black rounded-lg shadow-2xl border border-gray-200 dark:border-gray-700 w-full max-w-md overflow-hidden"
            >
              <div
                className={cn(
                  "flex items-center justify-between gap-4 p-6 pb-0",
                  guide && "absolute right-0 top-0 p-4",
                )}
              >
                {!guide && (
                  <h3 className="text-lg font-semibold">
                    {t.entities.confirmConnection}
                  </h3>
                )}
                {!completingConnection && (
                  <button
                    onClick={dismissCompleteModal}
                    className="p-1.5 rounded-full text-gray-500 hover:bg-gray-100 hover:text-gray-900 dark:text-gray-400 dark:hover:bg-gray-800 dark:hover:text-gray-100 transition-colors shrink-0"
                    aria-label={t.entities.dismiss}
                  >
                    <X className="h-5 w-5" />
                  </button>
                )}
              </div>
              {guide ? (
                <EnableBankingGuide
                  key={guide}
                  problem={guide}
                  bank={guide === "sharedAccounts" ? linkedBank : undefined}
                  retrying={retryingLink}
                  onRetry={handleRetryExternalLink}
                />
              ) : completingConnection ? (
                <div className="p-6 pt-4 flex flex-col items-center gap-3 py-8">
                  <LoadingSpinner size="lg" />
                  <p className="text-sm text-gray-600 dark:text-gray-400 text-center">
                    {t.entities.completingConnection}
                  </p>
                </div>
              ) : (
                <div className="p-6 pt-4 space-y-4">
                  <p className="text-sm text-gray-600 dark:text-gray-400">
                    {t.entities.providerLinkInstructions}
                  </p>
                  <div className="flex flex-col gap-2">
                    {externalLink && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          try {
                            window.open(externalLink, "_blank")
                          } catch {
                            // ignore
                          }
                        }}
                      >
                        {t.entities.openLink}
                      </Button>
                    )}
                    {externalCompleteProvider !== ENABLE_BANKING_PROVIDER && (
                      <Button
                        size="sm"
                        onClick={handleCompleteExternalConnection}
                      >
                        {t.entities.confirmConnection}
                      </Button>
                    )}
                  </div>
                </div>
              )}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  )
}
