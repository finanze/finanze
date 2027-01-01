import {
  createContext,
  useContext,
  useState,
  type ReactNode,
  useRef,
  useEffect,
  useCallback,
} from "react"
import { useNavigate } from "react-router-dom"
import { useAuth } from "@/context/AuthContext"
import { useI18n, type Translations } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import {
  CredentialType,
  type Entity,
  type Feature,
  type FetchResponse,
  FetchResultCode,
  LoginResultCode,
  LoginConfirmationType,
  ChallengeType,
  EntityStatus,
  EntityType,
  EntityOrigin,
  FetchStage,
  OldTxsRequirement,
  PinChannel,
} from "@/types"
import {
  loginEntity,
  cancelEntityLogin,
  fetchFinancialEntity,
  fetchCryptoEntity,
  fetchExternalEntity,
  disconnectEntity,
} from "@/services/api"
import {
  recordAutoRefreshSuccess,
  recordAutoRefreshFailure,
  recordManualRefreshFailure,
  getAutoRefreshCandidates,
  type AutoRefreshCandidate,
} from "@/services/autoRefreshService"
import { AutoRefreshMode, BackupMode } from "@/types"
import { useCloud } from "@/context/CloudContext"
import { getExternalLoginAPI } from "@/lib/externalLogin"
import { getChallengeWindowAPI } from "@/lib/challengeWindow"
import { formatDate } from "@/lib/formatters"
import { getConnectedAccountIds } from "@/utils/entityUtils"
import { formatIncompleteFetchMessage } from "@/utils/incompleteFetch"
import { startSmsOtpListening, stopSmsOtpListening } from "@/lib/mobile/smsOtp"

export interface FetchOptions {
  deep?: boolean
  avoidNewLogin?: boolean
  code?: string
  token?: string
  silent?: boolean
  twoFactorOldTxs?: boolean
  stage?: FetchStage
}

interface ResetStateOptions {
  preserveSelectedFeatures?: boolean
}

export interface ImportFetchResult {
  gotData: boolean
  errors?: import("@/types").ImportError[]
}

export interface FetchingEntityState {
  fetchingEntityIds: string[]
}

export interface PendingScrapeParams {
  entity: Entity
  features: Feature[]
  options: FetchOptions
  processId: string | null
  pinLength: number
  confirmationType?: LoginConfirmationType
  currentAction: "scrape" | "login"
  entityAccountId?: string
  message?: string | null
}

interface EntityWorkflowContextValue {
  selectedEntity: Entity | null
  selectEntity: (entity: Entity) => void
  isLoggingIn: boolean
  processId: string | null
  pinRequired: boolean
  pinLength: number
  pinConfirmationType: LoginConfirmationType | null
  pinError: boolean
  clearPinError: () => void
  inAppConfirmation: boolean
  inAppConfirmationMessage: string
  cancelInAppConfirmation: () => void
  challengeRequired: boolean
  challengeProcessId: string | null
  challengeType: ChallengeType | null
  submitChallengeToken: (token: string) => void
  cancelChallenge: () => void
  selectedFeatures: Feature[]
  setSelectedFeatures: (features: Feature[]) => void
  fetchOptions: FetchOptions
  setFetchOptions: (options: FetchOptions) => void
  currentAction: "login" | "scrape" | null
  storedCredentials: Record<string, string> | null
  view: "entities" | "login" | "features" | "external-login"
  setView: (view: "entities" | "login" | "features" | "external-login") => void
  login: (
    credentials: Record<string, string>,
    pin?: string,
    accountName?: string,
  ) => Promise<void>
  scrape: (
    entity: Entity | null,
    features: Feature[],
    options?: FetchOptions,
    entityAccountId?: string,
  ) => Promise<void>
  resetState: (options?: ResetStateOptions) => void
  startExternalLogin: (
    entity?: Entity,
    credentials?: Record<string, string>,
  ) => Promise<void>
  disconnectEntity: (entityId: string, entityAccountId: string) => Promise<void>
  fetchingEntityState: FetchingEntityState
  setFetchingEntityState: (
    state:
      | FetchingEntityState
      | ((prev: FetchingEntityState) => FetchingEntityState),
  ) => void
  setOnScrapeCompleted: (
    callback: ((entityId: string) => Promise<void>) | null,
  ) => void
  setOnEntityDisconnected: (callback: (() => Promise<void>) | null) => void
  getPendingScrapeParams: (entityId: string) => PendingScrapeParams | undefined
  clearPendingScrapeParams: (entityId: string) => void
  pendingPinEntityIds: () => string[]
  switchActivePinEntity: (entityId: string) => void
  getPendingPinEntities: () => { id: string; name: string }[]
  pendingAutoRefreshCandidates: AutoRefreshCandidate[]
  autoRefreshCountdown: number | null
  cancelAutoRefresh: (entityId?: string) => void
}

const EntityWorkflowContext = createContext<
  EntityWorkflowContextValue | undefined
>(undefined)

const DEFAULT_FETCH_OPTIONS: FetchOptions = {
  deep: false,
}

const OLD_TXS_REQUIREMENT_TOAST_DURATION_MS = 15000
const BLOCKED_TOAST_DURATION_MS = 15000

const formatEntityError = (
  message: string | undefined,
  entityName: string,
  fallback: string,
): string => (message || fallback).replace("{entity}", entityName)

const failureToastOptions = (code: LoginResultCode | FetchResultCode) => {
  if (code === LoginResultCode.BLOCKED || code === FetchResultCode.BLOCKED) {
    return { reportable: false, duration: BLOCKED_TOAST_DURATION_MS }
  }
  return code === FetchResultCode.INVALID_CREDENTIALS
    ? { reportable: false }
    : undefined
}

const formatPartialFetchMessage = (
  t: Translations,
  entityName: string,
  failedFeatures?: Feature[],
  blocked?: boolean,
): string => {
  if (blocked) {
    return `${formatPartialFetchMessage(t, entityName, failedFeatures)} ${t.errors.BLOCKED.replace("{entity}", entityName)}`
  }
  if (failedFeatures && failedFeatures.length > 0) {
    const labels = failedFeatures
      .map(feature => t.features[feature] || feature)
      .join(", ")
    return t.errors.PARTIALLY_COMPLETED_FEATURES.replace(
      "{entity}",
      entityName,
    ).replace("{features}", labels)
  }
  return t.errors.PARTIALLY_COMPLETED.replace("{entity}", entityName)
}

const featuresToStampLastFetch = (
  completedFeatures: Feature[] | undefined,
  requestedFeatures: Feature[],
): Feature[] => completedFeatures ?? requestedFeatures

const getDefaultAccountName = (
  entity: Entity,
  credentials: Record<string, string>,
  accountName?: string,
): string | undefined => {
  const explicitName = accountName?.trim()
  if (explicitName) return explicitName

  for (const [credentialName, credentialType] of Object.entries(
    entity.credentials_template ?? {},
  )) {
    if (
      credentialType !== CredentialType.USER &&
      credentialType !== CredentialType.EMAIL
    ) {
      continue
    }
    const credentialValue = credentials[credentialName]?.trim()
    if (credentialValue) return credentialValue
  }

  return undefined
}

const getNewAccountName = (
  entity: Entity,
  accountId: string,
  accountName?: string,
): string | undefined =>
  entity.accounts?.some(account => account.id === accountId)
    ? undefined
    : accountName

const entityHasSmsPin = (entity: Entity | null | undefined): boolean =>
  entity?.pin?.channel === PinChannel.SMS

export function EntityWorkflowProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth()
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const {
    showToast,
    updateEntityStatus,
    updateEntityLastFetch,
    updateEntityAccount,
    fetchEntities,
    settings,
    entities,
    entitiesLoaded,
  } = useAppContext()
  const { backupMode, isInitialized: cloudInitialized } = useCloud()

  const [selectedEntity, setSelectedEntity] = useState<Entity | null>(null)
  const [isLoggingIn, setIsLoggingIn] = useState(false)
  const [processId, setProcessId] = useState<string | null>(null)
  const [pinRequired, setPinRequired] = useState(false)
  const [pinLength, setPinLength] = useState(4)
  const [pinConfirmationType, setPinConfirmationType] =
    useState<LoginConfirmationType | null>(null)
  const [activePinEntityId, setActivePinEntityId] = useState<string | null>(
    null,
  )
  const [selectedFeatures, setSelectedFeatures] = useState<Feature[]>([])
  const [fetchOptions, setFetchOptions] = useState<FetchOptions>(
    DEFAULT_FETCH_OPTIONS,
  )
  const [currentAction, setCurrentAction] = useState<"login" | "scrape" | null>(
    null,
  )
  const [storedCredentials, setStoredCredentials] = useState<Record<
    string,
    string
  > | null>(null)
  const pendingAccountNameRef = useRef<string | undefined>(undefined)
  const [view, setView] = useState<
    "entities" | "login" | "features" | "external-login"
  >("entities")
  const [pinError, setPinError] = useState(false)
  const [inAppConfirmation, setInAppConfirmation] = useState(false)
  const [inAppOldTxsConfirmation, setInAppOldTxsConfirmation] = useState(false)
  const [oldTxsFetchedUntil, setOldTxsFetchedUntil] = useState<string | null>(
    null,
  )
  const inAppConfirmationMessage = !inAppOldTxsConfirmation
    ? t.login.inAppConfirmationMessage
    : oldTxsFetchedUntil
      ? t.login.inAppOldTxsNextConfirmationMessage.replace(
          "{date}",
          formatDate(oldTxsFetchedUntil, locale),
        )
      : t.login.inAppOldTxsConfirmationMessage
  const [challengeRequired, setChallengeRequired] = useState(false)
  const [challengeProcessId, setChallengeProcessId] = useState<string | null>(
    null,
  )
  const [challengeType, setChallengeType] = useState<ChallengeType | null>(null)
  const [fetchingEntityState, setFetchingEntityState] =
    useState<FetchingEntityState>({
      fetchingEntityIds: [],
    })

  const scrapeManualLogin = useRef<{
    active: boolean
    features: Feature[]
    options: FetchOptions
    entityAccountId?: string
  }>({
    active: false,
    features: [],
    options: DEFAULT_FETCH_OPTIONS,
  })

  const pendingScrapeParamsRef = useRef<Map<string, PendingScrapeParams>>(
    new Map(),
  )

  const activatePendingEntry = useCallback(
    (pending: PendingScrapeParams | undefined) => {
      if (!pending) return false
      setActivePinEntityId(pending.entity.id)
      setSelectedEntity(pending.entity)
      setSelectedFeatures(pending.features)
      setFetchOptions(current => ({
        ...current,
        deep: pending.options.deep ?? DEFAULT_FETCH_OPTIONS.deep,
        avoidNewLogin: pending.options.avoidNewLogin,
        twoFactorOldTxs: pending.options.twoFactorOldTxs,
        stage: pending.options.stage,
      }))
      setProcessId(pending.processId)
      setPinLength(pending.pinLength)
      setPinConfirmationType(pending.confirmationType || null)
      setCurrentAction(pending.currentAction)
      setPinRequired(true)
      setPinError(false)
      return true
    },
    [],
  )

  const activateNextPending = useCallback(() => {
    const iterator = pendingScrapeParamsRef.current.values()
    const next = iterator.next()
    if (next.done) return false
    return activatePendingEntry(next.value)
  }, [activatePendingEntry])

  const onScrapeCompletedRef = useRef<
    ((entityId: string) => Promise<void>) | null
  >(null)

  const onEntityDisconnectedRef = useRef<(() => Promise<void>) | null>(null)

  const scrapeRef = useRef<typeof scrape>(null!)
  const activeFetchKeysRef = useRef(new Set<string>())

  const resetState = useCallback((options: ResetStateOptions = {}) => {
    const { preserveSelectedFeatures = false } = options
    void stopSmsOtpListening()
    setPinRequired(false)
    setPinConfirmationType(null)
    setActivePinEntityId(null)
    setInAppConfirmation(false)
    setInAppOldTxsConfirmation(false)
    setChallengeRequired(false)
    setChallengeProcessId(null)
    setChallengeType(null)
    setProcessId(null)

    if (!preserveSelectedFeatures) {
      setSelectedFeatures([])
      setFetchOptions({ ...DEFAULT_FETCH_OPTIONS })
    }

    setCurrentAction(null)
    setStoredCredentials(null)
    pendingAccountNameRef.current = undefined
    setPinError(false)
    scrapeManualLogin.current = {
      active: false,
      features: [],
      options: DEFAULT_FETCH_OPTIONS,
    }
    pendingScrapeParamsRef.current.clear()
  }, [])

  const selectEntity = useCallback(
    (entity: Entity) => {
      setSelectedEntity(entity)
      resetState()
    },
    [resetState],
  )

  const requestAuthenticatorCode = useCallback(
    (
      requestedProcessId: string | undefined,
      requestedLength: number | undefined,
    ) => {
      if (
        !requestedProcessId ||
        typeof requestedLength !== "number" ||
        !Number.isInteger(requestedLength) ||
        requestedLength <= 0
      ) {
        console.error(
          "Authenticator request is missing a process or code length",
        )
        throw new Error("Invalid authenticator request")
      }
      void stopSmsOtpListening()
      setProcessId(requestedProcessId)
      setPinConfirmationType(LoginConfirmationType.AUTHENTICATOR)
      setPinLength(requestedLength)
      setInAppConfirmation(false)
      setPinRequired(true)
    },
    [],
  )

  const clearPinError = useCallback(() => {
    setPinError(false)
  }, [])

  const cancelInAppConfirmation = useCallback(() => {
    if (selectedEntity) {
      cancelEntityLogin(selectedEntity.id).catch(() => {})
    }
    resetState()
    setView("entities")
  }, [selectedEntity, resetState, setView])

  const cancelChallenge = useCallback(() => {
    if (challengeCleanupRef.current) {
      challengeCleanupRef.current()
      challengeCleanupRef.current = null
    }
    resetState()
  }, [resetState])

  const challengeCleanupRef = useRef<(() => void) | null>(null)

  const openChallengeWindow = useCallback(
    (siteKey: string, domain: string) => {
      const challengeAPI = getChallengeWindowAPI()
      if (!challengeAPI) return false

      if (challengeCleanupRef.current) {
        challengeCleanupRef.current()
      }

      const cleanup = challengeAPI.onChallengeCompleted(token => {
        challengeCleanupRef.current = null
        if (token) {
          submitChallengeTokenRef.current(token)
        } else {
          resetState()
        }
      })
      challengeCleanupRef.current = cleanup

      challengeAPI.requestChallengeWindow(siteKey, domain).then(result => {
        if (!result.success) {
          resetState()
        }
      })

      return true
    },
    [resetState],
  )

  const submitChallengeTokenRef = useRef<(token: string) => void>(() => {})

  const setOnScrapeCompleted = useCallback(
    (callback: ((entityId: string) => Promise<void>) | null) => {
      onScrapeCompletedRef.current = callback
    },
    [],
  )

  const setOnEntityDisconnected = useCallback(
    (callback: (() => Promise<void>) | null) => {
      onEntityDisconnectedRef.current = callback
    },
    [],
  )

  const startExternalLogin = useCallback(
    async (
      entityOverride?: Entity,
      credentials?: Record<string, string>,
      flow?: "login" | "fetch",
    ) => {
      const entityToUse = entityOverride || selectedEntity

      if (!entityToUse) {
        console.error("No entity provided for external login")
        showToast(t.common.loginError, "error")
        return
      }

      const loginAPI = getExternalLoginAPI()
      if (!loginAPI) {
        console.error("External login API not available")
        showToast(t.common.incompatibleLoginPlatform, "error", {
          reportable: false,
        })
        return
      }

      try {
        setView("external-login")

        const result = await loginAPI.requestExternalLogin(entityToUse.id, {
          credentials,
          flow,
        })

        if (!result.success) {
          showToast(t.errors.EXTERNAL_LOGIN_FAILED, "error", {
            reportable: false,
          })
          resetState()
          setView("entities")
        }
      } catch (error) {
        console.error("External login error:", error)
        showToast(t.errors.EXTERNAL_LOGIN_FAILED, "error")
        resetState()
        setView("entities")
      }
    },
    [resetState, selectedEntity, setView, showToast, t],
  )

  const formatCooldownTime = useCallback((seconds: number): string => {
    if (!Number.isFinite(seconds) || seconds <= 0) {
      return "0s"
    }

    const units = [
      { label: "d", value: 86400 },
      { label: "h", value: 3600 },
      { label: "m", value: 60 },
      { label: "s", value: 1 },
    ]

    let remaining = Math.floor(seconds)
    const parts: string[] = []

    for (const unit of units) {
      if (remaining >= unit.value) {
        const amount = Math.floor(remaining / unit.value)
        parts.push(`${amount}${unit.label}`)
        remaining -= amount * unit.value
      }

      if (parts.length === 2) {
        break
      }
    }

    if (parts.length === 0) {
      return `${Math.max(Math.floor(seconds), 0)}s`
    }

    return parts.join(" ")
  }, [])

  const login = useCallback(
    async (
      credentials: Record<string, string>,
      pin?: string,
      accountName?: string,
    ) => {
      if (!selectedEntity) return

      const finishLogin = async (entityAccountId?: string) => {
        updateEntityStatus(selectedEntity.id, EntityStatus.CONNECTED)
        recordAutoRefreshSuccess(selectedEntity.id)
        if (entityAccountId) {
          updateEntityAccount(
            selectedEntity.id,
            entityAccountId,
            getNewAccountName(
              selectedEntity,
              entityAccountId,
              pendingAccountNameRef.current,
            ),
          )
        }

        if (scrapeManualLogin.current.active) {
          const features = scrapeManualLogin.current.features
          const options = scrapeManualLogin.current.options
          const accountId =
            entityAccountId || scrapeManualLogin.current.entityAccountId
          scrapeManualLogin.current = {
            active: false,
            features: [],
            options: DEFAULT_FETCH_OPTIONS,
          }
          try {
            await scrapeRef.current(
              selectedEntity,
              features,
              options,
              accountId,
            )
          } finally {
            setView("entities")
          }
        } else {
          showToast(
            t.common.loginSuccessEntity.replace(
              "{entity}",
              selectedEntity.name,
            ),
            "success",
          )
          resetState()
          setView("entities")
        }
      }

      try {
        setIsLoggingIn(true)
        setPinError(false)
        if (pin === undefined) {
          pendingAccountNameRef.current = getDefaultAccountName(
            selectedEntity,
            credentials,
            accountName,
          )
        }

        if (!storedCredentials) {
          setStoredCredentials(credentials)
        } else {
          const merged = { ...storedCredentials, ...credentials }
          if (JSON.stringify(merged) !== JSON.stringify(storedCredentials)) {
            setStoredCredentials(merged)
          }
        }

        if (entityHasSmsPin(selectedEntity) && pin === undefined) {
          await startSmsOtpListening()
        }

        const response = await loginEntity({
          entity: selectedEntity.id,
          credentials: credentials,
          code: pin,
          processId: processId || undefined,
          accountName: pendingAccountNameRef.current,
        })

        if (response.code === "CODE_REQUESTED") {
          setProcessId(response.processId || null)
          setCurrentAction("login")
          if (
            response.confirmationType === LoginConfirmationType.AUTHENTICATOR
          ) {
            requestAuthenticatorCode(
              response.processId,
              response.details?.pinLength,
            )
            return
          }
          if (response.confirmationType === LoginConfirmationType.IN_APP) {
            void stopSmsOtpListening()
            setPinRequired(false)
            setPinConfirmationType(null)
            setInAppConfirmation(true)
            setIsLoggingIn(true)
            try {
              const confirmResponse = await loginEntity({
                entity: selectedEntity.id,
                credentials: credentials,
                processId: response.processId || undefined,
                accountName: pendingAccountNameRef.current,
              })
              if (
                confirmResponse.code === "CREATED" ||
                confirmResponse.code === "RESUMED"
              ) {
                await finishLogin(confirmResponse.entityAccountId)
              } else if (
                confirmResponse.code === LoginResultCode.CODE_REQUESTED &&
                confirmResponse.confirmationType ===
                  LoginConfirmationType.AUTHENTICATOR
              ) {
                requestAuthenticatorCode(
                  confirmResponse.processId,
                  confirmResponse.details?.pinLength,
                )
              } else if (confirmResponse.code === "COOLDOWN") {
                const waitSeconds = confirmResponse.details?.wait ?? null
                const cooldownMessage = waitSeconds
                  ? t.errors.COOLDOWN_WITH_WAIT.replace(
                      "{time}",
                      formatCooldownTime(waitSeconds),
                    ).replace("{entity}", selectedEntity.name)
                  : t.errors.COOLDOWN.replace("{entity}", selectedEntity.name)
                showToast(cooldownMessage, "warning")
                resetState()
                setView("entities")
              } else {
                const errorMessage = formatEntityError(
                  t.errors[confirmResponse.code as keyof typeof t.errors],
                  selectedEntity.name,
                  t.common.loginErrorEntity,
                )
                showToast(
                  errorMessage,
                  "error",
                  failureToastOptions(confirmResponse.code),
                )
                resetState()
                setView("entities")
              }
            } catch {
              showToast(
                t.common.loginErrorEntity.replace(
                  "{entity}",
                  selectedEntity.name,
                ),
                "error",
              )
              resetState()
              setView("entities")
            } finally {
              setIsLoggingIn(false)
            }
            return
          }
          if (response.confirmationType === LoginConfirmationType.CHALLENGE) {
            void stopSmsOtpListening()
            if (
              response.challengeType === ChallengeType.RECAPTCHA &&
              response.processId
            ) {
              const domain = response.details?.challengeDomain
              if (domain && openChallengeWindow(response.processId, domain)) {
                setChallengeProcessId(response.processId)
                setChallengeType(ChallengeType.RECAPTCHA)
                setChallengeRequired(true)
              } else {
                showToast(t.common.incompatibleLoginPlatform, "error", {
                  reportable: false,
                })
                resetState()
                setView("entities")
              }
              return
            }
          }
          setPinConfirmationType(null)
          setPinRequired(true)
          setPinLength(selectedEntity.pin?.positions || 4)
        } else if (response.code === "CREATED" || response.code === "RESUMED") {
          await finishLogin(response.entityAccountId)
        } else if (response.code === "COOLDOWN") {
          const waitSeconds = response.details?.wait ?? null
          const cooldownMessage = waitSeconds
            ? t.errors.COOLDOWN_WITH_WAIT.replace(
                "{time}",
                formatCooldownTime(waitSeconds),
              ).replace("{entity}", selectedEntity.name)
            : t.errors.COOLDOWN.replace("{entity}", selectedEntity.name)
          showToast(cooldownMessage, "warning")
          resetState()
          setView("entities")
        } else if (response.code === "INVALID_CODE") {
          setPinError(true)
          showToast(
            formatEntityError(
              t.errors[response.code as keyof typeof t.errors],
              selectedEntity.name,
              t.common.loginErrorEntity,
            ),
            "error",
            { reportable: false },
          )
        } else if (response.code === "INVALID_CREDENTIALS") {
          showToast(
            formatEntityError(
              t.errors[response.code as keyof typeof t.errors],
              selectedEntity.name,
              t.common.loginErrorEntity,
            ),
            "error",
            { reportable: false },
          )
        } else {
          const errorMessage = t.errors[response.code as keyof typeof t.errors]
          const finalMessage = formatEntityError(
            errorMessage,
            selectedEntity.name,
            t.common.loginErrorEntity,
          )
          showToast(finalMessage, "error", failureToastOptions(response.code))
          resetState()
          setView("entities")
        }
      } catch {
        showToast(
          t.common.loginErrorEntity.replace("{entity}", selectedEntity.name),
          "error",
        )
        resetState()
        setView("entities")
      } finally {
        setIsLoggingIn(false)
      }
    },
    [
      formatCooldownTime,
      openChallengeWindow,
      processId,
      requestAuthenticatorCode,
      resetState,
      selectedEntity,
      setView,
      showToast,
      storedCredentials,
      t,
      updateEntityAccount,
      updateEntityStatus,
    ],
  )

  const scrape = useCallback(
    async (
      entity: Entity | null,
      features: Feature[],
      options: FetchOptions = DEFAULT_FETCH_OPTIONS,
      entityAccountId?: string,
      externalCredentials?: Record<string, string>,
    ) => {
      const { silent = false } = options

      const notify = (
        message: string,
        type: "success" | "error" | "warning",
        options?: { reportable?: boolean; duration?: number },
      ) => {
        if (!silent) {
          showToast(message, type, options)
        }
      }

      const queueAuthenticator = (
        confirmation: FetchResponse,
        accountId?: string,
      ) => {
        const requestedProcessId = confirmation.details?.processId
        const requestedLength = confirmation.details?.pinLength
        if (
          !entity ||
          !requestedProcessId ||
          typeof requestedLength !== "number" ||
          !Number.isInteger(requestedLength) ||
          requestedLength <= 0
        ) {
          console.error(
            "Authenticator request is missing a process or code length",
          )
          throw new Error("Invalid authenticator request")
        }
        void stopSmsOtpListening()
        const pending: PendingScrapeParams = {
          entity,
          features,
          options: {
            deep: options.deep,
            avoidNewLogin: options.avoidNewLogin,
            twoFactorOldTxs: options.twoFactorOldTxs,
          },
          processId: requestedProcessId,
          pinLength: requestedLength,
          confirmationType: LoginConfirmationType.AUTHENTICATOR,
          currentAction: "scrape",
          entityAccountId: accountId,
        }
        const hadPending = pendingScrapeParamsRef.current.size > 0
        const activePending =
          (activePinEntityId &&
            pendingScrapeParamsRef.current.get(activePinEntityId)) ||
          pendingScrapeParamsRef.current.values().next().value
        pendingScrapeParamsRef.current.set(entity.id, pending)
        if (!hadPending || activePending?.entity.id === entity.id) {
          activatePendingEntry(pending)
        } else if (activePending) {
          activatePendingEntry(activePending)
        }
      }

      if (entity && !entityAccountId) {
        const accountIds = getConnectedAccountIds(entity)
        if (accountIds.length > 0) {
          for (const [index, accountId] of accountIds.entries()) {
            await scrapeRef.current(
              entity,
              features,
              {
                ...options,
                silent: index < accountIds.length - 1 || silent,
              },
              accountId,
              externalCredentials,
            )
            if (
              pendingScrapeParamsRef.current.has(entity.id) ||
              scrapeManualLogin.current.active
            ) {
              return
            }
          }
          return
        }
      }

      const connectedAccountId =
        entityAccountId ??
        entity?.accounts?.find(
          account => account.status === EntityStatus.CONNECTED,
        )?.id
      const fetchKey = connectedAccountId ?? entity?.id
      if (fetchKey && activeFetchKeysRef.current.has(fetchKey)) return
      if (fetchKey) activeFetchKeysRef.current.add(fetchKey)

      try {
        setPinError(false)
        if (entity) {
          setFetchingEntityState(prev => ({
            ...prev,
            fetchingEntityIds: [...prev.fetchingEntityIds, entity.id],
          }))
        }

        if (entity && !silent && !options.code && entityHasSmsPin(entity)) {
          await startSmsOtpListening()
        }

        let response
        let httpError: number | undefined
        if (entity) {
          if (entity.origin === EntityOrigin.EXTERNALLY_PROVIDED) {
            try {
              response = await fetchExternalEntity(
                entity.external_entity_id || "",
                { features, deep: options.deep },
              )
            } catch (e: any) {
              httpError = e?.status
              if (e?.status === 429) {
                const entityName = entity?.name || t.common.crypto
                const cooldownMsg = t.errors.COOLDOWN.replace(
                  "{entity}",
                  entityName,
                )
                notify(cooldownMsg, "warning")
                if (silent && entity) {
                  recordAutoRefreshFailure(entity.id, undefined, httpError)
                }
                throw e
              }
              throw e
            }
          } else if (
            entity.type === EntityType.FINANCIAL_INSTITUTION ||
            entity.type === EntityType.CRYPTO_EXCHANGE ||
            entity.type === EntityType.MARKET_FORECAST_PLATFORM
          ) {
            response = await fetchFinancialEntity({
              entity: entity.id,
              features: features,
              processId: processId || undefined,
              deep: options.deep,
              avoidNewLogin: options.avoidNewLogin,
              twoFactorOldTxs: options.twoFactorOldTxs,
              stage: options.stage,
              code: options.code,
              token: options.token,
              entityAccountId: connectedAccountId,
              credentials: externalCredentials,
            })
          } else {
            response = await fetchCryptoEntity({
              entity: entity.id,
              features: features,
              deep: options.deep,
              avoidNewLogin: options.avoidNewLogin,
              code: options.code,
            })
          }
        } else {
          response = await fetchCryptoEntity({
            entity: undefined,
            features: features,
            deep: options.deep,
            avoidNewLogin: options.avoidNewLogin,
            code: options.code,
          })
        }

        if (response.code === FetchResultCode.CODE_REQUESTED) {
          const isOldTxsStage =
            response.details?.stage === FetchStage.TWO_FACTOR_OLD_TXS
          if (silent && !isOldTxsStage) {
            if (entity) {
              recordAutoRefreshFailure(entity.id, response)
            }
            return
          }
          if (response.confirmationType === LoginConfirmationType.CHALLENGE) {
            void stopSmsOtpListening()
            const processIdValue = response.details?.processId || null
            const challengeTypeValue = response.details?.challengeType || null
            const challengeDomainValue =
              response.details?.challengeDomain || null
            if (processIdValue && entity) {
              pendingScrapeParamsRef.current.set(entity.id, {
                entity,
                features,
                options: {
                  deep: options.deep,
                  avoidNewLogin: options.avoidNewLogin,
                  twoFactorOldTxs: options.twoFactorOldTxs,
                },
                processId: processIdValue,
                pinLength: entity.pin?.positions || 4,
                currentAction: "scrape",
                entityAccountId,
              })
              const opened =
                challengeDomainValue &&
                openChallengeWindow(processIdValue, challengeDomainValue)
              if (opened) {
                setSelectedEntity(entity)
                setSelectedFeatures(features)
                setFetchOptions(current => ({
                  ...current,
                  deep: options.deep ?? DEFAULT_FETCH_OPTIONS.deep,
                  avoidNewLogin: options.avoidNewLogin,
                }))
                setCurrentAction("scrape")
                setChallengeProcessId(processIdValue)
                setChallengeType(challengeTypeValue)
                setChallengeRequired(true)
              } else {
                showToast(t.common.incompatibleLoginPlatform, "error", {
                  reportable: false,
                })
                resetState()
                setView("entities")
              }
            }
          } else if (
            response.confirmationType === LoginConfirmationType.IN_APP &&
            entity &&
            isOldTxsStage
          ) {
            void stopSmsOtpListening()
            const accountId =
              entityAccountId ||
              entity.accounts?.find(
                account => account.status === EntityStatus.CONNECTED,
              )?.id
            const refreshAfterScrape = async () => {
              if (!onScrapeCompletedRef.current) return
              try {
                await onScrapeCompletedRef.current(entity.id)
              } catch (error) {
                console.error(
                  "Error refreshing financial data after scrape:",
                  error,
                )
              }
            }
            setSelectedEntity(entity)
            let stageResponse: FetchResponse | null = response
            try {
              while (
                stageResponse?.code === FetchResultCode.CODE_REQUESTED &&
                stageResponse.confirmationType ===
                  LoginConfirmationType.IN_APP &&
                stageResponse.details?.processId
              ) {
                if (stageResponse.details.failedFeatures?.length) {
                  notify(
                    formatPartialFetchMessage(
                      t,
                      entity.name,
                      stageResponse.details.failedFeatures,
                    ),
                    "warning",
                  )
                }
                updateEntityLastFetch(
                  entity.id,
                  featuresToStampLastFetch(
                    stageResponse.details.completedFeatures,
                    features,
                  ),
                )
                await refreshAfterScrape()
                setInAppOldTxsConfirmation(true)
                setOldTxsFetchedUntil(
                  stageResponse.details.oldTxsFetchedUntil ?? null,
                )
                setInAppConfirmation(true)
                stageResponse = await fetchFinancialEntity({
                  entity: entity.id,
                  features: features,
                  processId: stageResponse.details.processId,
                  deep: options.deep,
                  avoidNewLogin: options.avoidNewLogin,
                  twoFactorOldTxs: true,
                  stage: FetchStage.TWO_FACTOR_OLD_TXS,
                  entityAccountId: accountId,
                })
              }
            } catch {
              stageResponse = null
            } finally {
              setInAppConfirmation(false)
              setInAppOldTxsConfirmation(false)
            }
            if (
              stageResponse?.code === FetchResultCode.COMPLETED ||
              stageResponse?.code === FetchResultCode.PARTIALLY_COMPLETED
            ) {
              notify(
                t.common.fetchSuccessEntity.replace("{entity}", entity.name),
                "success",
              )
              updateEntityLastFetch(
                entity.id,
                featuresToStampLastFetch(
                  stageResponse.details?.completedFeatures,
                  features,
                ),
              )
              await refreshAfterScrape()
            } else {
              notify(
                t.features.twoFactorOldTxsSkipped.replace(
                  "{entity}",
                  entity.name,
                ),
                "warning",
              )
            }
            resetState()
            setView("entities")
          } else if (
            response.confirmationType === LoginConfirmationType.IN_APP &&
            entity
          ) {
            void stopSmsOtpListening()
            const processIdValue = response.details?.processId || null
            if (processIdValue) {
              setSelectedEntity(entity)
              if (!activePinEntityId || activePinEntityId === entity.id) {
                setPinRequired(false)
                setPinConfirmationType(null)
              }
              setInAppConfirmation(true)
              try {
                const accountId =
                  entityAccountId ||
                  entity.accounts?.find(
                    account => account.status === EntityStatus.CONNECTED,
                  )?.id
                const confirmResponse = await fetchFinancialEntity({
                  entity: entity.id,
                  features: features,
                  processId: processIdValue,
                  deep: options.deep,
                  avoidNewLogin: options.avoidNewLogin,
                  entityAccountId: accountId,
                })
                if (
                  confirmResponse.code === FetchResultCode.COMPLETED ||
                  confirmResponse.code === FetchResultCode.PARTIALLY_COMPLETED
                ) {
                  const isPartial =
                    confirmResponse.code === FetchResultCode.PARTIALLY_COMPLETED
                  const successMessage = isPartial
                    ? formatPartialFetchMessage(
                        t,
                        entity.name,
                        confirmResponse.details?.failedFeatures,
                        confirmResponse.details?.blocked,
                      )
                    : t.common.fetchSuccessEntity.replace(
                        "{entity}",
                        entity.name,
                      )
                  notify(
                    successMessage,
                    isPartial ? "warning" : "success",
                    confirmResponse.details?.blocked
                      ? { duration: BLOCKED_TOAST_DURATION_MS }
                      : undefined,
                  )
                  if (!isPartial) {
                    recordAutoRefreshSuccess(entity.id)
                  }
                  updateEntityLastFetch(
                    entity.id,
                    featuresToStampLastFetch(
                      confirmResponse.details?.completedFeatures,
                      features,
                    ),
                  )
                  pendingScrapeParamsRef.current.delete(entity.id)
                  if (activePinEntityId === entity.id) {
                    setActivePinEntityId(null)
                  }
                  let advancedToNext = false
                  if (pendingScrapeParamsRef.current.size > 0) {
                    advancedToNext = activateNextPending()
                  }
                  if (onScrapeCompletedRef.current) {
                    try {
                      await onScrapeCompletedRef.current(entity.id)
                    } catch (error) {
                      console.error(
                        "Error refreshing financial data after scrape:",
                        error,
                      )
                    }
                  }
                  if (!advancedToNext) {
                    setSelectedEntity(currentSelected => {
                      if (
                        !currentSelected ||
                        currentSelected.id === entity.id
                      ) {
                        resetState()
                        setView("entities")
                      }
                      return currentSelected
                    })
                  }
                } else if (
                  confirmResponse.code === FetchResultCode.CODE_REQUESTED &&
                  confirmResponse.confirmationType ===
                    LoginConfirmationType.AUTHENTICATOR
                ) {
                  queueAuthenticator(confirmResponse, accountId)
                } else if (confirmResponse.code === FetchResultCode.COOLDOWN) {
                  const waitSeconds = confirmResponse.details?.wait ?? null
                  const cooldownMessage = waitSeconds
                    ? t.errors.COOLDOWN_WITH_WAIT.replace(
                        "{time}",
                        formatCooldownTime(waitSeconds),
                      ).replace("{entity}", entity.name)
                    : t.errors.COOLDOWN.replace("{entity}", entity.name)
                  notify(cooldownMessage, "warning")
                  resetState({ preserveSelectedFeatures: true })
                } else {
                  const errorKey = confirmResponse.code as keyof typeof t.errors
                  notify(
                    formatEntityError(
                      t.errors[errorKey],
                      entity.name,
                      t.common.fetchErrorEntity,
                    ),
                    "error",
                    failureToastOptions(confirmResponse.code),
                  )
                  resetState({ preserveSelectedFeatures: true })
                }
              } catch {
                notify(
                  t.common.fetchErrorEntity.replace("{entity}", entity.name),
                  "error",
                )
                resetState({ preserveSelectedFeatures: true })
              } finally {
                setInAppConfirmation(false)
              }
            }
          } else if (entity) {
            if (
              response.confirmationType === LoginConfirmationType.AUTHENTICATOR
            ) {
              queueAuthenticator(response, entityAccountId)
              return
            }
            const processIdValue = response.details?.processId || null
            const pinLen = isOldTxsStage
              ? response.details?.pinLength || entity.pin?.positions || 4
              : entity.pin?.positions || 4
            const pendingPayload: PendingScrapeParams = {
              entity,
              features,
              options: {
                deep: options.deep,
                avoidNewLogin: options.avoidNewLogin,
                twoFactorOldTxs: options.twoFactorOldTxs,
                stage: isOldTxsStage
                  ? FetchStage.TWO_FACTOR_OLD_TXS
                  : undefined,
              },
              processId: processIdValue,
              pinLength: pinLen,
              confirmationType: response.confirmationType,
              currentAction: "scrape",
              entityAccountId,
              message: isOldTxsStage ? response.details?.message : undefined,
            }

            const hadPendingBefore = pendingScrapeParamsRef.current.size > 0
            const replacesOwnPending =
              isOldTxsStage && pendingScrapeParamsRef.current.has(entity.id)
            pendingScrapeParamsRef.current.set(entity.id, pendingPayload)

            if (!hadPendingBefore || replacesOwnPending) {
              activatePendingEntry(pendingPayload)
            }

            if (isOldTxsStage) {
              if (response.details?.pinChannel === PinChannel.SMS) {
                await startSmsOtpListening()
              }
              if (response.details?.failedFeatures?.length) {
                notify(
                  formatPartialFetchMessage(
                    t,
                    entity.name,
                    response.details.failedFeatures,
                  ),
                  "warning",
                )
              }
              updateEntityLastFetch(
                entity.id,
                featuresToStampLastFetch(
                  response.details?.completedFeatures,
                  features,
                ),
              )
              if (onScrapeCompletedRef.current) {
                try {
                  await onScrapeCompletedRef.current(entity.id)
                } catch (error) {
                  console.error(
                    "Error refreshing financial data after scrape:",
                    error,
                  )
                }
              }
            }
          }
        } else if (response.code === FetchResultCode.MANUAL_LOGIN) {
          if (silent) {
            if (entity) {
              recordAutoRefreshFailure(entity.id, response)
            }
            return
          }
          if (entity) {
            setSelectedEntity(entity)

            scrapeManualLogin.current = {
              active: true,
              features: features,
              options: options,
              entityAccountId,
            }

            await startExternalLogin(
              entity,
              response.details?.credentials,
              "fetch",
            )
          } else {
            console.debug("MANUAL_LOGIN response without credentials or entity")
            notify(t.common.fetchError, "error")
            resetState({ preserveSelectedFeatures: true })
          }
        } else if (response.code === FetchResultCode.COOLDOWN) {
          const entityName = entity?.name || t.common.crypto
          const waitSeconds = response.details?.wait ?? null
          const cooldownMessage = waitSeconds
            ? t.errors.COOLDOWN_WITH_WAIT.replace(
                "{time}",
                formatCooldownTime(waitSeconds),
              ).replace("{entity}", entityName)
            : t.errors.COOLDOWN.replace("{entity}", entityName)
          notify(cooldownMessage, "warning")
          if (silent && entity) {
            recordAutoRefreshFailure(entity.id, response)
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
          }
        } else if (response.code === FetchResultCode.LOGIN_REQUIRED) {
          notify(t.errors.LOGIN_REQUIRED_SCRAPE, "warning")
          if (entity) {
            updateEntityStatus(entity.id, EntityStatus.REQUIRES_LOGIN)
            if (silent) {
              recordAutoRefreshFailure(entity.id, response)
            }
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
            setView("entities")
          }
        } else if (response.code === FetchResultCode.PARTIALLY_COMPLETED) {
          const entityName = entity?.name || t.common.crypto
          const warningMessage = formatPartialFetchMessage(
            t,
            entityName,
            response.details?.failedFeatures,
            response.details?.blocked,
          )
          notify(
            warningMessage,
            "warning",
            response.details?.blocked
              ? { duration: BLOCKED_TOAST_DURATION_MS }
              : undefined,
          )
          response.details?.incomplete?.forEach(incomplete =>
            notify(
              formatIncompleteFetchMessage(t, locale, incomplete),
              "warning",
            ),
          )
          if (
            entity &&
            response.details?.oldTxsRequirement ===
              OldTxsRequirement.MAIN_DEVICE_SIGNATURE
          ) {
            notify(
              t.errors.OLD_TXS_MAIN_DEVICE_SIGNATURE_REQUIRED.replace(
                /\{entity\}/g,
                entity.name,
              ),
              "warning",
              { duration: OLD_TXS_REQUIREMENT_TOAST_DURATION_MS },
            )
          }

          let advancedToNext = false

          if (entity) {
            updateEntityLastFetch(
              entity.id,
              featuresToStampLastFetch(
                response.details?.completedFeatures,
                features,
              ),
            )
            pendingScrapeParamsRef.current.delete(entity.id)
            if (activePinEntityId === entity.id) {
              setActivePinEntityId(null)
            }
          }

          if (pendingScrapeParamsRef.current.size > 0) {
            advancedToNext = activateNextPending()
          }

          if (silent && entity) {
            recordAutoRefreshFailure(entity.id, response)
          }

          if (onScrapeCompletedRef.current) {
            try {
              await onScrapeCompletedRef.current(entity?.id || "crypto")
            } catch (error) {
              console.error(
                "Error refreshing financial data after partial scrape:",
                error,
              )
            }
          }

          if (!silent) {
            if (!advancedToNext) {
              setSelectedEntity(currentSelected => {
                if (!currentSelected || currentSelected.id === entity?.id) {
                  resetState()
                  setView("entities")
                }
                return currentSelected
              })
            }
          }
        } else if (response.code === FetchResultCode.COMPLETED) {
          let successMessage: string
          let advancedToNext = false
          if (entity) {
            successMessage = t.common.fetchSuccessEntity.replace(
              "{entity}",
              entity.name,
            )
            recordAutoRefreshSuccess(entity.id)
            updateEntityLastFetch(
              entity.id,
              featuresToStampLastFetch(
                response.details?.completedFeatures,
                features,
              ),
            )
            pendingScrapeParamsRef.current.delete(entity.id)
            if (activePinEntityId === entity.id) {
              setActivePinEntityId(null)
            }
            if (pendingScrapeParamsRef.current.size > 0) {
              advancedToNext = activateNextPending()
            }
          } else {
            successMessage = `${t.common.fetchSuccess}: ${t.common.crypto}`
          }
          notify(successMessage, "success")
          if (
            entity &&
            response.details?.oldTxsRequirement ===
              OldTxsRequirement.MAIN_DEVICE_SIGNATURE
          ) {
            notify(
              t.errors.OLD_TXS_MAIN_DEVICE_SIGNATURE_REQUIRED.replace(
                /\{entity\}/g,
                entity.name,
              ),
              "warning",
              { duration: OLD_TXS_REQUIREMENT_TOAST_DURATION_MS },
            )
          }

          if (onScrapeCompletedRef.current) {
            try {
              await onScrapeCompletedRef.current(entity?.id || "crypto")
            } catch (error) {
              console.error(
                "Error refreshing financial data after scrape:",
                error,
              )
            }
          }

          if (!silent) {
            if (!advancedToNext) {
              setSelectedEntity(currentSelected => {
                if (!currentSelected || currentSelected.id === entity?.id) {
                  resetState()
                  setView("entities")
                }
                return currentSelected
              })
            }
          }
        } else if (response.code === FetchResultCode.INVALID_CODE) {
          if (silent) {
            if (entity) {
              recordAutoRefreshFailure(entity.id, response)
            }
            return
          }
          setPinError(true)
          const entityName = entity?.name || t.common.crypto
          const errorMessage = formatEntityError(
            t.errors[response.code as keyof typeof t.errors],
            entityName,
            t.common.fetchErrorEntity,
          )
          notify(errorMessage, "error", { reportable: false })
        } else if (response.code === FetchResultCode.NOT_LOGGED) {
          if (!silent) {
            navigate("/entities")
          }
          const entityName = entity?.name || t.common.crypto
          const errorMessage = formatEntityError(
            t.errors[response.code as keyof typeof t.errors],
            entityName,
            t.common.fetchErrorEntity,
          )
          notify(errorMessage, "error", { reportable: false })
          if (silent && entity) {
            recordAutoRefreshFailure(entity.id, response)
          }
        } else if (
          response.code === FetchResultCode.LINK_EXPIRED ||
          response.code === FetchResultCode.NO_SHARED_ACCOUNTS
        ) {
          const entityName = entity?.name || t.common.crypto
          notify(
            formatEntityError(
              t.errors[response.code] || t.errors.LOGIN_REQUIRED,
              entityName,
              t.errors.LOGIN_REQUIRED,
            ),
            "warning",
          )
          if (entity) {
            updateEntityStatus(entity.id, EntityStatus.REQUIRES_LOGIN)
            if (silent) {
              recordAutoRefreshFailure(entity.id, response)
            }
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
          }
        } else if (response.code === FetchResultCode.INCOMPLETE_DATA) {
          response.details?.incomplete?.forEach(incomplete =>
            notify(
              formatIncompleteFetchMessage(t, locale, incomplete),
              "warning",
            ),
          )
          if (silent && entity) {
            recordAutoRefreshFailure(entity.id, response)
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
          }
        } else if (response.code === FetchResultCode.REMOTE_FAILED) {
          notify(t.errors.REMOTE_FAILED, "error")
          if (silent && entity) {
            recordAutoRefreshFailure(entity.id, response)
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
          }
        } else {
          const entityName = entity?.name || t.common.crypto
          const errorMessage = t.errors[response.code as keyof typeof t.errors]
          const finalMessage = formatEntityError(
            errorMessage,
            entityName,
            t.common.fetchErrorEntity,
          )
          notify(finalMessage, "error", failureToastOptions(response.code))
          if (entity) {
            if (silent) {
              recordAutoRefreshFailure(entity.id, response)
            } else {
              recordManualRefreshFailure(entity.id, response)
            }
          }
          if (!silent) {
            resetState({ preserveSelectedFeatures: true })
          }
        }
      } catch (e: any) {
        notify(
          t.common.fetchErrorEntity.replace(
            "{entity}",
            entity?.name || t.common.crypto,
          ),
          "error",
        )
        if (silent && entity) {
          recordAutoRefreshFailure(entity.id, undefined, e?.status)
        }
        if (!silent) {
          resetState({ preserveSelectedFeatures: true })
        }
      } finally {
        if (fetchKey) activeFetchKeysRef.current.delete(fetchKey)
        if (entity) {
          setFetchingEntityState(prev => ({
            ...prev,
            fetchingEntityIds: prev.fetchingEntityIds.filter(
              id => id !== entity.id,
            ),
          }))
        }
      }
    },
    [
      formatCooldownTime,
      locale,
      navigate,
      openChallengeWindow,
      processId,
      setSelectedEntity,
      setSelectedFeatures,
      setFetchOptions,
      resetState,
      setView,
      showToast,
      startExternalLogin,
      t,
      updateEntityStatus,
      activatePendingEntry,
      activateNextPending,
      activePinEntityId,
      pinRequired,
      fetchingEntityState,
    ],
  )

  scrapeRef.current = scrape

  const submitChallengeToken = useCallback(
    (token: string) => {
      if (!selectedEntity) return
      setChallengeRequired(false)
      setChallengeProcessId(null)
      setChallengeType(null)
      if (challengeCleanupRef.current) {
        challengeCleanupRef.current()
        challengeCleanupRef.current = null
      }
      if (currentAction === "login" && storedCredentials) {
        loginEntity({
          entity: selectedEntity.id,
          credentials: storedCredentials,
          token: token,
          accountName: pendingAccountNameRef.current,
        })
          .then(response => {
            if (response.code === "CREATED" || response.code === "RESUMED") {
              updateEntityStatus(selectedEntity.id, EntityStatus.CONNECTED)
              if (response.entityAccountId) {
                updateEntityAccount(
                  selectedEntity.id,
                  response.entityAccountId,
                  getNewAccountName(
                    selectedEntity,
                    response.entityAccountId,
                    pendingAccountNameRef.current,
                  ),
                )
              }
              showToast(
                t.common.loginSuccessEntity.replace(
                  "{entity}",
                  selectedEntity.name,
                ),
                "success",
              )
              resetState()
              setView("entities")
            } else if (response.code === "CODE_REQUESTED") {
              setProcessId(response.processId || null)
              if (
                response.confirmationType ===
                LoginConfirmationType.AUTHENTICATOR
              ) {
                requestAuthenticatorCode(
                  response.processId,
                  response.details?.pinLength,
                )
              } else {
                setPinConfirmationType(null)
                setPinRequired(true)
                setPinLength(selectedEntity.pin?.positions || 4)
              }
            } else if (response.code === "COOLDOWN") {
              const waitSeconds = response.details?.wait ?? null
              const cooldownMessage = waitSeconds
                ? t.errors.COOLDOWN_WITH_WAIT.replace(
                    "{time}",
                    formatCooldownTime(waitSeconds),
                  ).replace("{entity}", selectedEntity.name)
                : t.errors.COOLDOWN.replace("{entity}", selectedEntity.name)
              showToast(cooldownMessage, "warning")
              resetState()
            } else {
              showToast(
                t.common.loginErrorEntity.replace(
                  "{entity}",
                  selectedEntity.name,
                ),
                "error",
              )
              resetState()
            }
          })
          .catch(() => {
            showToast(
              t.common.loginErrorEntity.replace(
                "{entity}",
                selectedEntity.name,
              ),
              "error",
            )
            resetState()
          })
          .finally(() => {
            setIsLoggingIn(false)
          })
      } else {
        const pendingParams = pendingScrapeParamsRef.current.get(
          selectedEntity.id,
        )
        scrape(
          selectedEntity,
          selectedFeatures,
          {
            ...fetchOptions,
            token: token,
          },
          pendingParams?.entityAccountId,
        )
      }
    },
    [
      currentAction,
      formatCooldownTime,
      requestAuthenticatorCode,
      storedCredentials,
      selectedEntity,
      selectedFeatures,
      fetchOptions,
      scrape,
      resetState,
      setView,
      showToast,
      t,
      updateEntityAccount,
      updateEntityStatus,
    ],
  )

  submitChallengeTokenRef.current = submitChallengeToken

  const handleScrapeManualLoginCompletion = useCallback(
    async (credentials: Record<string, string>) => {
      if (!selectedEntity) return

      try {
        setIsLoggingIn(true)

        const accountName = scrapeManualLogin.current.entityAccountId
          ? undefined
          : getDefaultAccountName(selectedEntity, credentials)
        pendingAccountNameRef.current = accountName

        if (entityHasSmsPin(selectedEntity)) {
          await startSmsOtpListening()
        }

        const loginResponse = await loginEntity({
          entity: selectedEntity.id,
          credentials,
          accountName,
        })

        if (
          loginResponse.code === LoginResultCode.CREATED ||
          loginResponse.code === LoginResultCode.RESUMED
        ) {
          if (loginResponse.entityAccountId) {
            updateEntityAccount(
              selectedEntity.id,
              loginResponse.entityAccountId,
              getNewAccountName(
                selectedEntity,
                loginResponse.entityAccountId,
                accountName,
              ),
            )
          }
          const features = scrapeManualLogin.current.features
          const options = scrapeManualLogin.current.options
          const entityAccountId =
            loginResponse.entityAccountId ||
            scrapeManualLogin.current.entityAccountId

          scrapeManualLogin.current = {
            active: false,
            features: [],
            options: DEFAULT_FETCH_OPTIONS,
          }

          try {
            await scrape(selectedEntity, features, options, entityAccountId)
          } finally {
            setView("entities")
          }
        } else if (loginResponse.code === LoginResultCode.COOLDOWN) {
          const waitSeconds = loginResponse.details?.wait ?? null
          const cooldownMessage = waitSeconds
            ? t.errors.COOLDOWN_WITH_WAIT.replace(
                "{time}",
                formatCooldownTime(waitSeconds),
              ).replace("{entity}", selectedEntity.name)
            : t.errors.COOLDOWN.replace("{entity}", selectedEntity.name)
          showToast(cooldownMessage, "warning")
          resetState()
          setView("entities")
        } else if (loginResponse.code === LoginResultCode.CODE_REQUESTED) {
          setProcessId(loginResponse.processId || null)
          setCurrentAction("login")
          setStoredCredentials(credentials)
          if (
            loginResponse.confirmationType ===
            LoginConfirmationType.AUTHENTICATOR
          ) {
            requestAuthenticatorCode(
              loginResponse.processId,
              loginResponse.details?.pinLength,
            )
          } else if (
            loginResponse.confirmationType === LoginConfirmationType.IN_APP
          ) {
            void stopSmsOtpListening()
            setPinRequired(false)
            setPinConfirmationType(null)
            setInAppConfirmation(true)
            try {
              const confirmResponse = await loginEntity({
                entity: selectedEntity.id,
                credentials,
                processId: loginResponse.processId || undefined,
                accountName,
              })
              if (
                confirmResponse.code === LoginResultCode.CREATED ||
                confirmResponse.code === LoginResultCode.RESUMED
              ) {
                if (confirmResponse.entityAccountId) {
                  updateEntityAccount(
                    selectedEntity.id,
                    confirmResponse.entityAccountId,
                    getNewAccountName(
                      selectedEntity,
                      confirmResponse.entityAccountId,
                      accountName,
                    ),
                  )
                }
                const features = scrapeManualLogin.current.features
                const options = scrapeManualLogin.current.options
                const entityAccountId =
                  confirmResponse.entityAccountId ||
                  scrapeManualLogin.current.entityAccountId

                scrapeManualLogin.current = {
                  active: false,
                  features: [],
                  options: DEFAULT_FETCH_OPTIONS,
                }

                try {
                  await scrape(
                    selectedEntity,
                    features,
                    options,
                    entityAccountId,
                  )
                } finally {
                  setView("entities")
                }
              } else if (
                confirmResponse.code === LoginResultCode.CODE_REQUESTED &&
                confirmResponse.confirmationType ===
                  LoginConfirmationType.AUTHENTICATOR
              ) {
                requestAuthenticatorCode(
                  confirmResponse.processId,
                  confirmResponse.details?.pinLength,
                )
              } else if (confirmResponse.code === LoginResultCode.COOLDOWN) {
                const waitSeconds = confirmResponse.details?.wait ?? null
                const cooldownMessage = waitSeconds
                  ? t.errors.COOLDOWN_WITH_WAIT.replace(
                      "{time}",
                      formatCooldownTime(waitSeconds),
                    ).replace("{entity}", selectedEntity.name)
                  : t.errors.COOLDOWN.replace("{entity}", selectedEntity.name)
                showToast(cooldownMessage, "warning")
                resetState()
                setView("entities")
              } else {
                showToast(
                  formatEntityError(
                    t.errors[confirmResponse.code as keyof typeof t.errors],
                    selectedEntity.name,
                    t.common.loginError,
                  ),
                  "error",
                  failureToastOptions(confirmResponse.code),
                )
                resetState()
                setView("entities")
              }
            } catch {
              showToast(t.common.loginError, "error")
              resetState()
              setView("entities")
            }
          } else if (
            loginResponse.confirmationType ===
              LoginConfirmationType.CHALLENGE &&
            loginResponse.challengeType === ChallengeType.RECAPTCHA &&
            loginResponse.processId
          ) {
            void stopSmsOtpListening()
            const domain = loginResponse.details?.challengeDomain
            if (
              domain &&
              openChallengeWindow(loginResponse.processId, domain)
            ) {
              setChallengeProcessId(loginResponse.processId)
              setChallengeType(ChallengeType.RECAPTCHA)
              setChallengeRequired(true)
            } else {
              showToast(t.common.incompatibleLoginPlatform, "error", {
                reportable: false,
              })
              resetState()
              setView("entities")
            }
          } else {
            setPinConfirmationType(null)
            setPinRequired(true)
            setPinLength(selectedEntity.pin?.positions || 4)
          }
        } else {
          console.debug(
            "[ExternalLogin] loginEntity returned:",
            loginResponse.code,
            "-> resetting to entities",
          )
          showToast(
            formatEntityError(
              t.errors[loginResponse.code as keyof typeof t.errors],
              selectedEntity.name,
              t.common.loginError,
            ),
            "error",
            failureToastOptions(loginResponse.code),
          )
          resetState()
          setView("entities")
        }
      } catch (error) {
        console.error("Error handling manual login completion:", error)
        showToast(t.common.loginError, "error")
        resetState()
        setView("entities")
      } finally {
        setIsLoggingIn(false)
      }
    },
    [
      formatCooldownTime,
      openChallengeWindow,
      requestAuthenticatorCode,
      resetState,
      scrape,
      selectedEntity,
      setView,
      showToast,
      t,
      updateEntityStatus,
    ],
  )

  useEffect(() => {
    const loginAPI = getExternalLoginAPI()
    if (!loginAPI) {
      return
    }

    const cleanupListener = loginAPI.onCompletedExternalLogin(
      async (id, result) => {
        console.debug(
          "[ExternalLogin] completed:",
          id,
          "success:",
          result.success,
          "scrapeManualLogin:",
          scrapeManualLogin.current.active,
          "selectedEntity:",
          selectedEntity?.id,
        )

        if (!selectedEntity) {
          console.error("[ExternalLogin] No selected entity")
          showToast(t.common.loginError, "error")
          resetState()
          setView("entities")
          return
        }

        try {
          if (result.success) {
            if (result.flow === "fetch" && scrapeManualLogin.current.active) {
              // Fetch flow: skip loginEntity(), go straight to scrape with credentials
              console.debug(
                "[ExternalLogin] fetch flow: calling scrape directly with credentials",
              )
              const features = scrapeManualLogin.current.features
              const options = scrapeManualLogin.current.options
              const entityAccountId = scrapeManualLogin.current.entityAccountId

              scrapeManualLogin.current = {
                active: false,
                features: [],
                options: DEFAULT_FETCH_OPTIONS,
              }

              try {
                await scrape(
                  selectedEntity,
                  features,
                  options,
                  entityAccountId,
                  result.credentials,
                )
              } finally {
                setView("entities")
              }
            } else if (scrapeManualLogin.current.active) {
              console.debug(
                "[ExternalLogin] calling handleScrapeManualLoginCompletion",
              )
              await handleScrapeManualLoginCompletion(result.credentials)
              console.debug(
                "[ExternalLogin] handleScrapeManualLoginCompletion done",
              )
            } else {
              const visibleCredentials = Object.fromEntries(
                Object.entries(selectedEntity.credentials_template!).filter(
                  ([, type]) =>
                    type !== CredentialType.INTERNAL &&
                    type !== CredentialType.INTERNAL_TEMP,
                ),
              )

              const allCredentialsProvided = Object.keys(
                visibleCredentials,
              ).every(key => result.credentials[key])

              if (allCredentialsProvided) {
                setView("entities")
                await login(result.credentials)
              } else {
                setStoredCredentials(result.credentials)
                setView("login")
              }
            }
          } else {
            showToast(t.errors.EXTERNAL_LOGIN_FAILED, "error", {
              reportable: false,
            })
            resetState()
            setView("entities")
          }
        } catch (error) {
          console.error("[ExternalLogin] completion handler error:", error)
          resetState()
          setView("entities")
        }
      },
    )

    console.debug(
      "[ExternalLogin] useEffect registering listener, selectedEntity:",
      selectedEntity?.id,
    )
    return cleanupListener
  }, [
    handleScrapeManualLoginCompletion,
    login,
    resetState,
    scrape,
    selectedEntity,
    setView,
    showToast,
    t,
  ])

  const autoRefreshExecutedRef = useRef(false)
  const [pendingAutoRefreshCandidates, setPendingAutoRefreshCandidates] =
    useState<AutoRefreshCandidate[]>([])
  const [autoRefreshCountdown, setAutoRefreshCountdown] = useState<
    number | null
  >(null)
  const autoRefreshCancelledRef = useRef(false)
  const cancelledEntityIdsRef = useRef(new Set<string>())
  const entitiesRef = useRef(entities)
  entitiesRef.current = entities
  const autoRefreshSettingsRef = useRef(settings.data?.autoRefresh)
  autoRefreshSettingsRef.current = settings.data?.autoRefresh

  const cancelAutoRefresh = useCallback((entityId?: string) => {
    if (entityId) {
      cancelledEntityIdsRef.current.add(entityId)
      setPendingAutoRefreshCandidates(prev => {
        const next = prev.filter(c => c.entity.id !== entityId)
        if (next.length === 0) {
          autoRefreshExecutedRef.current = true
          autoRefreshCancelledRef.current = true
          setAutoRefreshCountdown(null)
        }
        return next
      })
    } else {
      autoRefreshExecutedRef.current = true
      autoRefreshCancelledRef.current = true
      setPendingAutoRefreshCandidates([])
      setAutoRefreshCountdown(null)
    }
  }, [])

  const startAutoRefreshCountdown = useCallback(() => {
    if (autoRefreshCancelledRef.current) return
    setAutoRefreshCountdown(3)
  }, [])

  const [backupSyncCompleted, setBackupSyncCompleted] = useState(false)

  useEffect(() => {
    const handler = (e: Event) => {
      if ((e as CustomEvent).detail?.conflict === true) {
        cancelAutoRefresh()
        return
      }
      setBackupSyncCompleted(true)
    }
    window.addEventListener("backup-auto-sync-complete", handler, {
      once: true,
    })
    return () =>
      window.removeEventListener("backup-auto-sync-complete", handler)
  }, [cancelAutoRefresh])

  useEffect(() => {
    if (autoRefreshCountdown === null || autoRefreshCountdown < 0) return

    if (autoRefreshCountdown === 0) {
      autoRefreshExecutedRef.current = true
      setPendingAutoRefreshCandidates([])
      setAutoRefreshCountdown(null)

      const arSettings = autoRefreshSettingsRef.current
      const remaining =
        arSettings && arSettings.mode !== AutoRefreshMode.OFF
          ? getAutoRefreshCandidates(
              entitiesRef.current,
              arSettings.max_outdated,
              arSettings.entities,
            ).filter(c => !cancelledEntityIdsRef.current.has(c.entity.id))
          : []

      const scrapePromises = remaining.map(({ entity, features }) =>
        scrape(entity, features, { silent: true, avoidNewLogin: true }),
      )
      Promise.all(scrapePromises).then(() => {
        window.dispatchEvent(new CustomEvent("auto-refresh-scrapes-complete"))
      })
      return
    }

    const timerId = setTimeout(() => {
      setAutoRefreshCountdown(prev =>
        prev !== null && prev > 0 ? prev - 1 : null,
      )
    }, 1000)

    return () => clearTimeout(timerId)
  }, [autoRefreshCountdown, scrape])

  useEffect(() => {
    if (!__CONNECTIONS__) return
    if (autoRefreshExecutedRef.current) return
    if (!entitiesLoaded || entities.length === 0) return

    const autoRefreshSettings = settings.data?.autoRefresh
    if (
      !autoRefreshSettings ||
      autoRefreshSettings.mode === AutoRefreshMode.OFF
    )
      return

    const candidates = getAutoRefreshCandidates(
      entities,
      autoRefreshSettings.max_outdated,
      autoRefreshSettings.entities,
    ).filter(c => !cancelledEntityIdsRef.current.has(c.entity.id))

    if (candidates.length === 0) {
      setPendingAutoRefreshCandidates([])
      setAutoRefreshCountdown(null)
      return
    }

    setPendingAutoRefreshCandidates(candidates)
    autoRefreshCancelledRef.current = false

    if (!cloudInitialized) {
      return
    }

    if (backupMode === BackupMode.AUTO && !backupSyncCompleted) {
      return
    }

    startAutoRefreshCountdown()
  }, [
    entitiesLoaded,
    entities,
    settings,
    backupMode,
    cloudInitialized,
    backupSyncCompleted,
    startAutoRefreshCountdown,
  ])

  const disconnectEntityHandler = useCallback(
    async (entityId: string, entityAccountId: string) => {
      if (!isAuthenticated) return

      try {
        setIsLoggingIn(true)
        await disconnectEntity(entityAccountId)

        updateEntityStatus(entityId, EntityStatus.DISCONNECTED)
        showToast(t.common.disconnectSuccess, "success")

        if (selectedEntity && selectedEntity.id === entityId) {
          setSelectedEntity(null)
          resetState()
        }

        await fetchEntities()

        if (onEntityDisconnectedRef.current) {
          await onEntityDisconnectedRef.current()
        }
      } catch (error) {
        console.error("Error disconnecting entity:", error)
        showToast(t.common.disconnectError, "error")
      } finally {
        setIsLoggingIn(false)
      }
    },
    [
      fetchEntities,
      isAuthenticated,
      resetState,
      selectedEntity,
      showToast,
      t,
      updateEntityStatus,
    ],
  )

  return (
    <EntityWorkflowContext.Provider
      value={{
        selectedEntity,
        selectEntity,
        isLoggingIn,
        processId,
        pinRequired,
        pinLength,
        pinConfirmationType,
        pinError,
        clearPinError,
        inAppConfirmation,
        inAppConfirmationMessage,
        cancelInAppConfirmation,
        challengeRequired,
        challengeProcessId,
        challengeType,
        submitChallengeToken,
        cancelChallenge,
        selectedFeatures,
        setSelectedFeatures,
        fetchOptions,
        setFetchOptions,
        currentAction,
        storedCredentials,
        view,
        setView,
        login,
        scrape,
        resetState,
        startExternalLogin,
        disconnectEntity: disconnectEntityHandler,
        fetchingEntityState,
        setFetchingEntityState,
        setOnScrapeCompleted,
        setOnEntityDisconnected,
        getPendingScrapeParams: (entityId: string) =>
          pendingScrapeParamsRef.current.get(entityId),
        clearPendingScrapeParams: (entityId: string) => {
          pendingScrapeParamsRef.current.delete(entityId)
        },
        pendingPinEntityIds: () =>
          Array.from(pendingScrapeParamsRef.current.keys()).filter(
            id => id !== activePinEntityId,
          ),
        switchActivePinEntity: (entityId: string) => {
          const pending = pendingScrapeParamsRef.current.get(entityId)
          if (!pending) return
          activatePendingEntry(pending)
        },
        getPendingPinEntities: () =>
          Array.from(pendingScrapeParamsRef.current.entries())
            .filter(([id]) => id !== activePinEntityId)
            .map(([, pending]) => ({
              id: pending.entity.id,
              name: pending.entity.name,
            })),
        pendingAutoRefreshCandidates,
        autoRefreshCountdown,
        cancelAutoRefresh,
      }}
    >
      {children}
    </EntityWorkflowContext.Provider>
  )
}

export const useEntityWorkflow = () => {
  const context = useContext(EntityWorkflowContext)
  if (!context) {
    throw new Error(
      "useEntityWorkflow must be used within an EntityWorkflowProvider",
    )
  }
  return context
}
