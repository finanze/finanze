import {
  createContext,
  useState,
  useMemo,
  useCallback,
  useEffect,
  useRef,
  useContext,
  type ReactNode,
} from "react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import {
  manualPositionConfigs,
  getFundTrackerCandidate,
  getStockTrackerCandidate,
  manualPositionConvertPriceToCurrency,
  manualPositionFormatNumberInput,
  FundFormState,
  StockFormState,
  BankLoanFormState,
} from "./manualPositionConfigs"
import type {
  ManualFormErrors,
  ManualPositionAsset,
  ManualPositionDraft,
  ManualSavePayloadByEntity,
} from "./manualPositionTypes"
import {
  DataSource,
  EditMode,
  EntityOrigin,
  EntityType,
  type Entity,
  type Feature,
} from "@/types"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"

const MANUAL_POSITION_ASSETS = Object.keys(
  manualPositionConfigs,
) as ManualPositionAsset[]

const createEmptyFeatureRecord = (): Record<Feature, string> => ({
  POSITION: "",
  AUTO_CONTRIBUTIONS: "",
  TRANSACTIONS: "",
  HISTORIC: "",
})

const createPlaceholderEntity = (
  id: string,
  name: string,
  type: EntityType = EntityType.FINANCIAL_INSTITUTION,
): Entity => ({
  id,
  name,
  type,
  origin: EntityOrigin.MANUAL,
  natural_id: id,
  features: ["POSITION"],
  last_fetch: createEmptyFeatureRecord(),
  virtual_features: createEmptyFeatureRecord(),
})
import { generateLocalId } from "@/utils/manualData"
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { Info } from "lucide-react"
import { cn } from "@/lib/utils"
import { motion, AnimatePresence } from "framer-motion"
import { Check, Loader2, Pencil, Plus, Save, X } from "lucide-react"
import { saveManualPositions } from "@/services/api"
import {
  ProductType,
  AccountType,
  type Account,
  type Card as CardDetail,
  type FundPortfolio,
  type FundDetail,
  type ManualTransactionChanges,
  type UpdatePositionRequest,
} from "@/types/position"
import {
  clearManualDraftsForAsset,
  getManualDraftsForAsset,
  setManualDraftsForAsset,
  setManualDeletedOriginalIdsForAsset,
  useManualDrafts,
  useManualDeletedOriginalIds,
} from "./manualDraftRegistry"
import { useTransactionChangesToast } from "./useTransactionChangesToast"

const serialize = (value: unknown) =>
  JSON.stringify(value, (_key, val) => {
    if (val && typeof val === "object" && !Array.isArray(val)) {
      return Object.keys(val)
        .sort()
        .reduce<Record<string, unknown>>((acc, key) => {
          acc[key] = (val as Record<string, unknown>)[key]
          return acc
        }, {})
    }
    return val
  })

interface ManualPositionsManagerProps {
  asset: ManualPositionAsset
  className?: string
  children?: ReactNode
}

interface ManualPositionsContextValue {
  asset: ManualPositionAsset
  isEditMode: boolean
  isQuickMode: boolean
  hasLocalChanges: boolean
  isSaving: boolean
  manualEntities: Entity[]
  assetTitle: string
  assetDescription: string
  addLabel: string
  editLabel: string
  cancelLabel: string
  doneLabel: string
  saveLabel: string
  translate: (path: string, params?: Record<string, any>) => string
  drafts: ManualPositionDraft<any>[]
  beginCreate: (options?: { entityId?: string }) => void
  editByOriginalId: (originalId: string) => void
  editByLocalId: (localId: string) => void
  deleteByOriginalId: (originalId: string) => void
  deleteByLocalId: (localId: string) => void
  removeByOriginalId: (
    originalId: string,
    options?: { discardTransactions?: boolean; addedByMistake?: boolean },
  ) => void
  enterEditMode: () => void
  requestSave: () => Promise<void>
  requestCancel: () => void
  getDraftByOriginalId: (
    originalId: string,
  ) => ManualPositionDraft<any> | undefined
  getDraftByLocalId: (localId: string) => ManualPositionDraft<any> | undefined
  getInitialDraftByOriginalId: (
    originalId: string,
  ) => ManualPositionDraft<any> | undefined
  isEntryDeleted: (originalId: string) => boolean
  isDraftDirty: (draft: ManualPositionDraft<any>) => boolean
  assetPath: string
  collectSavePayload: () => ManualSavePayloadByEntity
  setSavingState: (value: boolean) => void
  handleExternalSaveSuccess: () => void
}

type LinkedPortfolioOption = {
  value: string
  label: string
  source: DataSource
  name: string | null
  currency: string | null
  isDraft: boolean
  draftLocalId?: string
}

const ManualPositionsContext =
  createContext<ManualPositionsContextValue | null>(null)

export function useManualPositions() {
  const context = useContext(ManualPositionsContext)
  if (!context) {
    throw new Error(
      "useManualPositions must be used within a ManualPositionsManager",
    )
  }
  return context
}

export function ManualPositionsManager({
  asset,
  className,
  children,
}: ManualPositionsManagerProps) {
  const { t, locale } = useI18n()
  const { entities, settings, exchangeRates, showToast, fetchEntities } =
    useAppContext()
  const showTransactionChangesToast = useTransactionChangesToast()
  const { positionsData, refreshEntity, refreshData } = useFinancialData()
  const fundPortfolioDrafts = useManualDrafts<FundPortfolio>("fundPortfolios")
  const fundDrafts = useManualDrafts<FundDetail>("funds")
  const cardDrafts = useManualDrafts<CardDetail>("bankCards")
  const assetRegistryDrafts = useManualDrafts<any>(asset)
  const allManualDraftCollections = MANUAL_POSITION_ASSETS.map(assetKey =>
    useManualDrafts<any>(assetKey),
  )
  const manualDraftEntitySignature = serialize(
    allManualDraftCollections.map(drafts =>
      drafts
        .filter(draft => {
          if (typeof draft.entityId !== "string") {
            return false
          }
          if (draft.isNewEntity) return true
          return draft.entityId.startsWith("new-")
        })
        .map(draft => ({
          entityId: draft.entityId,
          name: (draft.newEntityName ?? draft.entityName ?? "").trim(),
        })),
    ),
  )
  const deletedFundPortfolioOriginalIds =
    useManualDeletedOriginalIds("fundPortfolios")
  const deletedFundPortfolioIdSet = useMemo(
    () => new Set(deletedFundPortfolioOriginalIds),
    [deletedFundPortfolioOriginalIds],
  )

  const config = manualPositionConfigs[asset]
  const isQuickMode = settings.general.editMode === EditMode.QUICK

  const translate = useCallback(
    (path: string, params?: Record<string, any>) => {
      const segments = path.split(".")
      let current: any = t
      for (const segment of segments) {
        if (current && typeof current === "object" && segment in current) {
          current = current[segment]
        } else {
          return path
        }
      }
      if (typeof current !== "string") {
        return path
      }
      if (!params) return current
      return current.replace(/\{\{(.*?)\}\}/g, (_match, key) => {
        const trimmed = key.trim()
        return params[trimmed] ?? ""
      })
    },
    [t],
  )

  const assetPath = `management.manualPositions.${asset}`

  const allowedEntityTypes = useMemo(() => {
    switch (asset) {
      case "bankAccounts":
      case "bankCards":
      case "bankLoans":
        return new Set<EntityType>([
          EntityType.FINANCIAL_INSTITUTION,
          EntityType.CRYPTO_EXCHANGE,
        ])
      case "crypto":
        return new Set<EntityType>([
          EntityType.FINANCIAL_INSTITUTION,
          EntityType.CRYPTO_WALLET,
          EntityType.CRYPTO_EXCHANGE,
        ])
      case "fundPortfolios":
      case "funds":
      case "stocks":
      case "factoring":
      case "realEstateCf":
      case "deposits":
      default:
        return new Set<EntityType>([EntityType.FINANCIAL_INSTITUTION])
    }
  }, [asset])

  const manualEntities = useMemo(() => {
    const baseEntities = (entities ?? []).filter(entity =>
      allowedEntityTypes.has(entity.type),
    )
    const existingIds = new Set(baseEntities.map(entity => entity.id))
    const result: Entity[] = [...baseEntities]

    allManualDraftCollections.forEach(drafts => {
      drafts.forEach(draft => {
        const entityId = draft.entityId
        if (typeof entityId !== "string") {
          return
        }

        const isPlaceholder =
          Boolean(draft.isNewEntity) || entityId.startsWith("new-")
        if (!isPlaceholder || existingIds.has(entityId)) {
          return
        }

        const placeholderName = (
          draft.newEntityName ??
          draft.entityName ??
          ""
        ).trim()
        if (!placeholderName) {
          return
        }

        existingIds.add(entityId)
        const resolvedType =
          (draft as any)._entity_type ?? EntityType.FINANCIAL_INSTITUTION
        if (!allowedEntityTypes.has(resolvedType)) {
          return
        }
        result.push(
          createPlaceholderEntity(entityId, placeholderName, resolvedType),
        )
      })
    })

    return result
  }, [entities, manualDraftEntitySignature, allowedEntityTypes])

  const linkedAccountOptions = useCallback(
    (entityId?: string | null) => {
      if (!positionsData?.positions || !entityId) {
        return []
      }

      const entityPositions = positionsData.positions[entityId] ?? []
      const allAccountEntries: Account[] = []
      entityPositions.forEach(entityPosition => {
        const product = entityPosition.products[ProductType.ACCOUNT] as
          { entries?: Account[] } | undefined
        if (product?.entries?.length) {
          allAccountEntries.push(...product.entries)
        }
      })
      if (allAccountEntries.length === 0) return []

      const options = allAccountEntries
        .filter(account => {
          if (!account.id) return false
          const source = account.source ?? DataSource.REAL
          if (source !== DataSource.MANUAL && source !== DataSource.REAL)
            return false

          if (asset === "fundPortfolios") {
            return account.type === AccountType.FUND_PORTFOLIO
          }

          if (asset === "bankCards") {
            return Boolean(account.iban && account.iban.trim())
          }

          return false
        })
        .map(account => {
          const accountName =
            (account.name && account.name.trim()) ||
            account.iban ||
            translate("common.notAvailable")

          return {
            value: account.id,
            label: accountName,
          }
        })
        .sort((a, b) =>
          a.label.localeCompare(b.label, locale, { sensitivity: "base" }),
        )

      return options
    },
    [asset, positionsData, locale, translate],
  )

  const linkedPortfolioOptions = useCallback(
    (entityId?: string | null) => {
      if (asset !== "funds" || !entityId) {
        return []
      }

      const entityPositions = positionsData?.positions
        ? (positionsData.positions[entityId] ?? [])
        : []

      const entries: FundPortfolio[] = []
      entityPositions.forEach(entityPosition => {
        const product = entityPosition.products[ProductType.FUND_PORTFOLIO] as
          { entries?: FundPortfolio[] } | undefined
        if (product?.entries) {
          entries.push(...product.entries)
        }
      })

      const isAllowedPortfolioSource = (source?: DataSource | null) => {
        const resolved = source ?? DataSource.REAL
        return resolved === DataSource.MANUAL || resolved === DataSource.REAL
      }

      const existingOptions: LinkedPortfolioOption[] = entries
        .filter(
          portfolio =>
            portfolio.id &&
            isAllowedPortfolioSource(portfolio.source) &&
            Boolean(portfolio.name && portfolio.name.trim()),
        )
        .map(portfolio => {
          const baseName =
            (portfolio.name && portfolio.name.trim()) ||
            translate("common.notAvailable")
          const currency = portfolio.currency?.toUpperCase()
          const label = currency ? `${baseName} (${currency})` : baseName
          return {
            value: portfolio.id!,
            label,
            source: portfolio.source ?? DataSource.REAL,
            name: portfolio.name ?? null,
            currency: portfolio.currency ?? null,
            isDraft: false,
          }
        })
        .filter(option => !deletedFundPortfolioIdSet.has(option.value))

      const draftOptions: LinkedPortfolioOption[] = fundPortfolioDrafts
        .filter(
          draft =>
            draft.entityId === entityId &&
            isAllowedPortfolioSource(draft.source),
        )
        .map(draft => {
          const baseName =
            (draft.name && draft.name.trim()) ||
            translate("common.notAvailable")
          const currency = draft.currency?.toUpperCase()
          const label = currency ? `${baseName} (${currency})` : baseName
          const value =
            (typeof draft.id === "string" && draft.id.trim()) ||
            (typeof draft.originalId === "string" && draft.originalId.trim()) ||
            draft.localId
          return {
            value,
            label,
            source: draft.source ?? DataSource.MANUAL,
            name: draft.name ?? null,
            currency: draft.currency ?? null,
            isDraft: !draft.originalId,
            draftLocalId: draft.localId,
          }
        })

      const seen = new Set(existingOptions.map(option => option.value))
      const merged: LinkedPortfolioOption[] = existingOptions.slice()
      draftOptions.forEach(option => {
        if (!seen.has(option.value)) {
          merged.push(option)
        }
      })

      return merged.sort((a, b) =>
        a.label.localeCompare(b.label, locale, { sensitivity: "base" }),
      )
    },
    [
      asset,
      positionsData,
      locale,
      translate,
      fundPortfolioDrafts,
      deletedFundPortfolioIdSet,
    ],
  )

  const defaultCurrency = settings.general.defaultCurrency

  const supportedCurrencySet = useMemo(() => {
    if (typeof Intl.supportedValuesOf !== "function") {
      return null
    }
    try {
      return new Set(
        Intl.supportedValuesOf("currency").map(code => code.toUpperCase()),
      )
    } catch {
      return null
    }
  }, [])

  const currencyOptions = useMemo(() => {
    const currencies = new Set<string>()
    currencies.add(defaultCurrency.toUpperCase())
    if (exchangeRates) {
      Object.entries(exchangeRates).forEach(([base, targets]) => {
        currencies.add(base.toUpperCase())
        Object.keys(targets || {}).forEach(target =>
          currencies.add(target.toUpperCase()),
        )
      })
    }
    const sorted = Array.from(currencies).sort()
    if (!supportedCurrencySet) return sorted
    return sorted.filter(code => supportedCurrencySet.has(code.toUpperCase()))
  }, [exchangeRates, defaultCurrency, supportedCurrencySet])

  const initialDrafts = useMemo(
    () =>
      config.buildDraftsFromPositions({
        positionsData,
        manualEntities,
      }),
    [config, positionsData, manualEntities],
  )

  const [drafts, setDrafts] =
    useState<ManualPositionDraft<any>[]>(initialDrafts)
  const latestDraftsRef = useRef(drafts)
  const hasSyncedRegistryRef = useRef(!["funds", "bankCards"].includes(asset))
  const registrySignatureRef = useRef<string | null>(null)

  const computeDraftSignature = useCallback(
    (items: ManualPositionDraft<any>[]) =>
      serialize(items.map(item => config.normalizeDraftForCompare(item))),
    [config],
  )

  const localDraftSignature = useMemo(
    () => computeDraftSignature(drafts),
    [computeDraftSignature, drafts],
  )

  const registryDraftSignature = useMemo(
    () => computeDraftSignature(assetRegistryDrafts),
    [assetRegistryDrafts, computeDraftSignature],
  )

  useEffect(() => {
    latestDraftsRef.current = drafts
  }, [drafts])

  const [isEditMode, setIsEditMode] = useState(false)
  const [hasLocalChanges, setHasLocalChanges] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [showCancelConfirm, setShowCancelConfirm] = useState(false)
  const [showDiscardFormConfirm, setShowDiscardFormConfirm] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null)
  const discardTransactionsRef = useRef<Set<string>>(new Set())
  const addedByMistakeRef = useRef<Set<string>>(new Set())
  const [quickSaveRequest, setQuickSaveRequest] = useState(0)
  const quickSavePendingRef = useRef(false)

  const queueQuickSave = useCallback(() => {
    quickSavePendingRef.current = true
    setQuickSaveRequest(request => request + 1)
  }, [])

  const [formState, setFormState] = useState<Record<string, string> | null>(
    null,
  )
  const [formErrors, setFormErrors] = useState<ManualFormErrors<any>>({})
  const [formMode, setFormMode] = useState<"create" | "edit">("create")
  const [createInvestmentTxs, setCreateInvestmentTxs] = useState(true)
  const [activeDraft, setActiveDraft] =
    useState<ManualPositionDraft<any> | null>(null)
  const formInitialSnapshotRef = useRef<string | null>(null)

  useEffect(() => {
    if (!["funds", "bankCards"].includes(asset)) {
      return
    }

    if (!hasSyncedRegistryRef.current) {
      hasSyncedRegistryRef.current = true
      registrySignatureRef.current = registryDraftSignature
      return
    }

    if (registrySignatureRef.current === registryDraftSignature) {
      return
    }

    registrySignatureRef.current = registryDraftSignature

    if (localDraftSignature === registryDraftSignature) {
      return
    }

    const previousDrafts = latestDraftsRef.current
    const previousDraftMap = new Map(
      previousDrafts.map(draft => [draft.localId, draft] as const),
    )

    const removedPortfolioIds = new Set<string>()
    const affectedCardIds = new Set<string>()

    if (asset === "funds") {
      assetRegistryDrafts.forEach(draft => {
        const previous = previousDraftMap.get(draft.localId)
        const previousPortfolioId = previous?.portfolio?.id
        const nextPortfolioId = draft.portfolio?.id
        if (previousPortfolioId && !nextPortfolioId) {
          removedPortfolioIds.add(previousPortfolioId)
        }
      })
    } else if (asset === "bankCards") {
      assetRegistryDrafts.forEach(draft => {
        const previous = previousDraftMap.get(draft.localId)
        const previousRelated =
          typeof (previous as { related_account?: string | null })
            ?.related_account === "string"
            ? (
                previous as { related_account?: string | null }
              ).related_account?.trim()
            : ""
        const nextRelated =
          typeof (draft as { related_account?: string | null })
            .related_account === "string"
            ? (
                draft as { related_account?: string | null }
              ).related_account?.trim()
            : ""
        if (previousRelated && !nextRelated) {
          affectedCardIds.add(draft.localId)
        }
      })
    }

    setDrafts(assetRegistryDrafts)

    if (asset === "funds" && removedPortfolioIds.size > 0) {
      setFormState(prev => {
        if (!prev) return prev
        if (!("portfolio_id" in prev)) return prev
        const currentValue = (prev as Record<string, string>).portfolio_id
        if (currentValue && removedPortfolioIds.has(currentValue)) {
          const next = { ...prev }
          const fields = [
            "portfolio_id",
            "_portfolio_label",
            "_portfolio_source",
            "_portfolio_name",
            "_portfolio_currency",
          ]
          fields.forEach(field => {
            if (field in next) {
              ;(next as Record<string, string>)[field] = ""
            }
          })
          return next
        }
        return prev
      })
      if (isQuickMode) {
        queueQuickSave()
      } else {
        setHasLocalChanges(true)
      }
    }

    if (asset === "bankCards" && affectedCardIds.size > 0) {
      setFormState(prev => {
        if (!prev) return prev
        if (!("related_account" in prev)) return prev
        if (activeDraft && !affectedCardIds.has(activeDraft.localId)) {
          return prev
        }
        const currentValue = (prev as Record<string, string>).related_account
        if (!currentValue) {
          return prev
        }
        const next = { ...prev }
        ;(next as Record<string, string>).related_account = ""
        return next
      })
      if (activeDraft && affectedCardIds.has(activeDraft.localId)) {
        const updatedActive = assetRegistryDrafts.find(
          draft => draft.localId === activeDraft.localId,
        )
        if (updatedActive) {
          setActiveDraft(updatedActive)
        }
      }
      if (isQuickMode) {
        queueQuickSave()
      } else {
        setHasLocalChanges(true)
      }
    }
  }, [
    activeDraft,
    asset,
    assetRegistryDrafts,
    drafts,
    localDraftSignature,
    isQuickMode,
    queueQuickSave,
    registryDraftSignature,
  ])

  useEffect(() => {
    return () => {
      clearManualDraftsForAsset(asset)
    }
  }, [asset])

  useEffect(() => {
    if (
      !hasLocalChanges &&
      !formState &&
      !quickSavePendingRef.current &&
      !isSaving
    ) {
      setDrafts(initialDrafts)
    }
  }, [hasLocalChanges, initialDrafts, formState, isSaving])

  useEffect(() => {
    if (!isEditMode && !formState) {
      setActiveDraft(null)
      setFormErrors({})
    }
  }, [isEditMode, formState])

  const openForm = useCallback(
    (
      mode: "create" | "edit",
      draft?: ManualPositionDraft<any>,
      options?: { entityId?: string },
    ) => {
      setFormMode(mode)
      if (mode === "edit" && draft) {
        const form = config.draftToForm(draft)
        setCreateInvestmentTxs((draft as any)._createInvestmentTxs !== false)
        setFormState(form)
        setActiveDraft(draft)
        setFormErrors({})
        formInitialSnapshotRef.current = serialize(form)
      } else {
        setCreateInvestmentTxs(true)
        const baseForm = config.createEmptyForm({
          defaultCurrency,
          entityId:
            options?.entityId ||
            (manualEntities.length === 1 ? manualEntities[0].id : undefined),
        })
        if (!baseForm.entity_mode) {
          baseForm.entity_mode = "select"
        }
        if (options?.entityId) {
          baseForm.entity_id = options.entityId
          baseForm.entity_mode = "select"
        } else if (baseForm.entity_mode === "select") {
          if (!baseForm.entity_id && manualEntities.length === 1) {
            baseForm.entity_id = manualEntities[0].id
          }
        }
        if (!baseForm.new_entity_name) {
          baseForm.new_entity_name = ""
        }
        if (manualEntities.length === 0) {
          baseForm.entity_mode = "new"
          baseForm.entity_id = ""
        }
        setFormState(baseForm)
        setActiveDraft(null)
        setFormErrors({})
        formInitialSnapshotRef.current = serialize(baseForm)
      }
    },
    [config, defaultCurrency, manualEntities],
  )

  const closeForm = useCallback(() => {
    setFormState(null)
    setActiveDraft(null)
    setFormErrors({})
    formInitialSnapshotRef.current = null
  }, [])

  const handleAddDraft = useCallback(
    (entityId?: string) => {
      openForm("create", undefined, { entityId })
    },
    [openForm],
  )

  const handleEditDraft = useCallback(
    (draft: ManualPositionDraft<any>) => {
      if (!isEditMode) {
        setIsEditMode(true)
        setTimeout(() => openForm("edit", draft), 0)
      } else {
        openForm("edit", draft)
      }
    },
    [isEditMode, openForm],
  )

  const updateField = useCallback((field: string, value: string) => {
    setFormState(prev => (prev ? { ...prev, [field]: value } : prev))
    setFormErrors(prev => {
      if (!prev || !(field in prev)) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }, [])

  const clearError = useCallback((field: string) => {
    setFormErrors(prev => {
      if (!prev || !(field in prev)) return prev
      const next = { ...prev }
      delete next[field]
      return next
    })
  }, [])

  const handleCloseForm = useCallback(() => {
    if (!formState) return
    const initial = formInitialSnapshotRef.current
    const current = serialize(formState)
    if (initial && initial !== current) {
      setShowDiscardFormConfirm(true)
      return
    }
    closeForm()
  }, [closeForm, formState])

  const upsertDraft = useCallback(
    (draft: ManualPositionDraft<any>) => {
      const nextDrafts = drafts.some(item => item.localId === draft.localId)
        ? drafts.map(item => (item.localId === draft.localId ? draft : item))
        : [...drafts, draft]

      if (isQuickMode) {
        setDrafts(nextDrafts)
        queueQuickSave()
        return
      }

      if (!isEditMode) {
        setIsEditMode(true)
      }
      setDrafts(nextDrafts)
      setHasLocalChanges(true)
      closeForm()
    },
    [closeForm, drafts, isEditMode, isQuickMode, queueQuickSave],
  )

  const handleSubmitForm = useCallback(() => {
    if (!formState) return

    const validation = config.validateForm(formState, {
      t: translate,
      currencyOptions,
    })

    const errors: ManualFormErrors<any> = validation ? { ...validation } : {}

    const entityMode = formState.entity_mode === "new" ? "new" : "select"
    let resolvedEntity: Entity | undefined
    let newEntityName: string | null = null
    let isSelectingPlaceholder = false

    if (entityMode === "select") {
      const entityId = formState.entity_id
      if (!entityId) {
        errors.entity_id = translate(
          "management.manualPositions.shared.validation.entity",
        )
      } else {
        resolvedEntity = manualEntities.find(item => item.id === entityId)
        if (!resolvedEntity) {
          errors.entity_id = translate(
            "management.manualPositions.shared.validation.entity",
          )
        }
        if (resolvedEntity && entityId.startsWith("new-")) {
          isSelectingPlaceholder = true
          const placeholderName = resolvedEntity.name?.trim()
          if (placeholderName) {
            newEntityName = placeholderName
          } else {
            errors.entity_id = translate(
              "management.manualPositions.shared.validation.entityName",
            )
          }
        }
      }
    } else {
      const rawName = (formState.new_entity_name ?? "").trim()
      if (!rawName) {
        errors.new_entity_name = translate(
          "management.manualPositions.shared.validation.entityName",
        )
      } else {
        const normalized = rawName.toLowerCase()
        const existingNames = manualEntities
          .map(entity => entity.name?.trim().toLowerCase())
          .filter((name): name is string => Boolean(name))
        const hasExisting = existingNames.includes(normalized)

        const duplicateDraft = drafts.some(draft => {
          if (!draft.isNewEntity) return false
          if (activeDraft) {
            if (draft.localId === activeDraft.localId) return false
            if (draft.entityId && draft.entityId === activeDraft.entityId) {
              return false
            }
          }
          const candidate = (draft.newEntityName ?? draft.entityName ?? "")
            .trim()
            .toLowerCase()
          return candidate === normalized
        })

        if (hasExisting || duplicateDraft) {
          errors.new_entity_name = translate(
            "management.manualPositions.shared.validation.entityNameExists",
          )
        } else {
          newEntityName = rawName
        }
      }
    }

    if (Object.keys(errors).length > 0) {
      setFormErrors(errors)
      return
    }

    setFormErrors({})

    const previous = activeDraft ?? undefined
    const entry = config.buildEntryFromForm(formState, {
      previous,
      defaultCurrency,
    })
    if (!entry) {
      showToast(
        translate("management.manualPositions.shared.genericError"),
        "error",
      )
      return
    }

    if (isSelectingPlaceholder && !newEntityName) {
      newEntityName =
        (previous?.newEntityName ?? previous?.entityName ?? "").trim() || null
      if (!newEntityName) {
        setFormErrors({
          entity_id: translate(
            "management.manualPositions.shared.validation.entityName",
          ),
        })
        return
      }
    }

    const isNewEntity = entityMode === "new" || isSelectingPlaceholder
    if (isNewEntity && (!newEntityName || newEntityName.trim() === "")) {
      setFormErrors({
        new_entity_name: translate(
          "management.manualPositions.shared.validation.entityName",
        ),
      })
      return
    }

    if (isNewEntity && newEntityName) {
      newEntityName = newEntityName.trim()
    }

    const resolvedEntityId = isNewEntity
      ? previous?.isNewEntity
        ? previous.entityId
        : isSelectingPlaceholder && resolvedEntity
          ? resolvedEntity.id
          : `new-${generateLocalId()}`
      : resolvedEntity!.id
    const resolvedEntityName = isNewEntity
      ? newEntityName!
      : resolvedEntity!.name

    if (isNewEntity && (entry as { id?: string }).id) {
      delete (entry as { id?: string }).id
    }

    const entryAny = entry as any
    const draft: ManualPositionDraft<any> = {
      ...entryAny,
      source:
        (entryAny?.source as DataSource | undefined | null) ??
        (previous as any)?.source ??
        DataSource.MANUAL,
      localId: previous?.localId ?? generateLocalId(),
      originalId: isNewEntity
        ? undefined
        : (previous?.originalId ??
          (typeof (entry as any).id === "string" && (entry as any).id
            ? (entry as any).id
            : undefined)),
      entityId: resolvedEntityId,
      entityName: resolvedEntityName,
      isNewEntity,
      newEntityName: isNewEntity ? newEntityName : null,
    }

    if (
      !draft.originalId &&
      (asset === "factoring" ||
        asset === "realEstateCf" ||
        asset === "deposits")
    ) {
      ;(draft as any)._createInvestmentTxs = createInvestmentTxs
    }

    upsertDraft(draft)
  }, [
    formState,
    config,
    translate,
    currencyOptions,
    drafts,
    activeDraft,
    manualEntities,
    showToast,
    upsertDraft,
    asset,
    createInvestmentTxs,
  ])

  const resolveAccountIdentifiers = useCallback(
    (draft: ManualPositionDraft<any>) => {
      const identifiers = new Set<string>()
      const add = (value?: string | null) => {
        if (!value) return
        const trimmed = value.trim()
        if (trimmed) identifiers.add(trimmed)
      }

      const candidateId = (draft as { id?: string }).id
      if (typeof candidateId === "string") {
        add(candidateId)
      }
      if (typeof draft.originalId === "string") {
        add(draft.originalId)
      }
      add(draft.localId)

      return Array.from(identifiers)
    },
    [],
  )

  const getLinkedManualCards = useCallback(
    (accountDraft: ManualPositionDraft<any>) => {
      const identifiers = resolveAccountIdentifiers(accountDraft)
      if (identifiers.length === 0) {
        return []
      }
      const identifierSet = new Set(identifiers)
      return cardDrafts.filter(card => {
        const related = card.related_account?.trim()
        if (!related) return false
        return identifierSet.has(related)
      })
    },
    [cardDrafts, resolveAccountIdentifiers],
  )

  const getLinkedManualPortfoliosForAccount = useCallback(
    (accountDraft: ManualPositionDraft<any>) => {
      const identifiers = resolveAccountIdentifiers(accountDraft)
      if (identifiers.length === 0) {
        return []
      }
      const identifierSet = new Set(identifiers)
      const matches = (value?: string | null) => {
        if (!value) return false
        const trimmed = value.trim()
        if (!trimmed) return false
        return identifierSet.has(trimmed)
      }

      const seen = new Set<string>()

      fundPortfolioDrafts.forEach(portfolio => {
        if (
          matches(portfolio.account_id) ||
          matches(portfolio.account?.id) ||
          matches(
            typeof (portfolio as { related_account?: string | null })
              .related_account === "string"
              ? (portfolio as { related_account?: string | null })
                  .related_account
              : null,
          )
        ) {
          seen.add(`draft:${portfolio.localId}`)
        }
      })

      if (positionsData?.positions) {
        const entityPositions =
          positionsData.positions[accountDraft.entityId] ?? []
        entityPositions.forEach(entityPosition => {
          const entityPortfolios = entityPosition.products[
            ProductType.FUND_PORTFOLIO
          ] as { entries?: FundPortfolio[] } | undefined
          const entries = entityPortfolios?.entries ?? []
          entries.forEach((portfolio, index) => {
            if (portfolio.source !== DataSource.MANUAL) {
              return
            }
            if (portfolio.id && deletedFundPortfolioIdSet.has(portfolio.id)) {
              return
            }
            if (
              matches(portfolio.account_id) ||
              matches(portfolio.account?.id)
            ) {
              const key = portfolio.id
                ? `position:${portfolio.id}`
                : `position:${accountDraft.entityId}:${index}`
              seen.add(key)
            }
          })
        })
      }

      return Array.from(seen)
    },
    [
      deletedFundPortfolioIdSet,
      fundPortfolioDrafts,
      positionsData,
      resolveAccountIdentifiers,
    ],
  )

  const unlinkCardsForAccount = useCallback(
    (accountDraft: ManualPositionDraft<any>) => {
      const identifiers = resolveAccountIdentifiers(accountDraft)
      if (identifiers.length === 0) {
        return
      }
      const currentCardDrafts = getManualDraftsForAsset<CardDetail>("bankCards")
      if (!currentCardDrafts.length) {
        return
      }
      const identifierSet = new Set(identifiers)
      let modified = false
      const nextCardDrafts = currentCardDrafts.map(draft => {
        const related = draft.related_account?.trim()
        if (related && identifierSet.has(related)) {
          modified = true
          return {
            ...draft,
            related_account: null,
          }
        }
        return draft
      })
      if (modified) {
        setManualDraftsForAsset("bankCards", nextCardDrafts)
      }
    },
    [resolveAccountIdentifiers],
  )

  const unlinkPortfoliosForAccount = useCallback(
    (accountDraft: ManualPositionDraft<any>) => {
      const identifiers = resolveAccountIdentifiers(accountDraft)
      if (identifiers.length === 0) {
        return
      }
      const currentPortfolioDrafts =
        getManualDraftsForAsset<FundPortfolio>("fundPortfolios")
      if (!currentPortfolioDrafts.length) {
        return
      }
      const identifierSet = new Set(identifiers)
      const matches = (value?: string | null) => {
        if (!value) return false
        const trimmed = value.trim()
        if (!trimmed) return false
        return identifierSet.has(trimmed)
      }
      let modified = false
      const nextPortfolioDrafts = currentPortfolioDrafts.map(draft => {
        const hasMatch =
          matches(draft.account_id) ||
          matches(draft.account?.id) ||
          matches(
            typeof (draft as { related_account?: string | null })
              .related_account === "string"
              ? (draft as { related_account?: string | null }).related_account
              : null,
          )
        if (!hasMatch) {
          return draft
        }
        modified = true
        const nextDraft = {
          ...draft,
          account_id: null,
          account: null,
        } as ManualPositionDraft<FundPortfolio>
        if ("related_account" in nextDraft) {
          ;(nextDraft as { related_account?: string | null }).related_account =
            null
        }
        return nextDraft
      })
      if (modified) {
        setManualDraftsForAsset("fundPortfolios", nextPortfolioDrafts)
      }
    },
    [resolveAccountIdentifiers],
  )

  const resolvePortfolioIdentifiers = useCallback(
    (draft: ManualPositionDraft<any>) => {
      const identifiers = new Set<string>()
      const add = (value?: string | null) => {
        if (!value) return
        const trimmed = value.trim()
        if (trimmed) identifiers.add(trimmed)
      }

      const candidateId = (draft as { id?: string }).id
      if (typeof candidateId === "string") {
        add(candidateId)
      }
      if (typeof draft.originalId === "string") {
        add(draft.originalId)
      }
      add(`draft:${draft.localId}`)
      add(draft.localId)

      return Array.from(identifiers)
    },
    [],
  )

  const getLinkedManualFunds = useCallback(
    (portfolioDraft: ManualPositionDraft<any>) => {
      const identifiers = resolvePortfolioIdentifiers(portfolioDraft)
      if (identifiers.length === 0) {
        return []
      }
      const identifierSet = new Set(identifiers)
      return fundDrafts.filter(fund => {
        const linkedId = fund.portfolio?.id
        if (!linkedId) return false
        return identifierSet.has(linkedId)
      })
    },
    [fundDrafts, resolvePortfolioIdentifiers],
  )

  const unlinkFundsForPortfolio = useCallback(
    (portfolioDraft: ManualPositionDraft<any>) => {
      const identifiers = resolvePortfolioIdentifiers(portfolioDraft)
      if (identifiers.length === 0) {
        return
      }
      const currentFundDrafts = getManualDraftsForAsset<FundDetail>("funds")
      if (!currentFundDrafts.length) {
        return
      }
      const identifierSet = new Set(identifiers)
      let modified = false
      const nextFundDrafts = currentFundDrafts.map(draft => {
        const linkedId = draft.portfolio?.id
        if (linkedId && identifierSet.has(linkedId)) {
          modified = true
          return {
            ...draft,
            portfolio: null,
          }
        }
        return draft
      })
      if (modified) {
        setManualDraftsForAsset("funds", nextFundDrafts)
      }
    },
    [resolvePortfolioIdentifiers],
  )

  const removeDraft = useCallback(
    (localId: string) => {
      const targetDraft = drafts.find(item => item.localId === localId)
      if (!targetDraft) return
      if (asset === "fundPortfolios") {
        unlinkFundsForPortfolio(targetDraft)
      }
      if (asset === "bankAccounts") {
        unlinkCardsForAccount(targetDraft)
        unlinkPortfoliosForAccount(targetDraft)
      }
      setDrafts(prev => prev.filter(item => item.localId !== localId))
      if (isQuickMode) {
        queueQuickSave()
      } else {
        setIsEditMode(true)
        setHasLocalChanges(true)
      }
    },
    [
      asset,
      drafts,
      isQuickMode,
      queueQuickSave,
      unlinkPortfoliosForAccount,
      unlinkCardsForAccount,
      unlinkFundsForPortfolio,
    ],
  )

  const handleDeleteDraft = useCallback(() => {
    if (deleteTarget) {
      removeDraft(deleteTarget)
    }
    setDeleteTarget(null)
  }, [deleteTarget, removeDraft])

  const handleCancelEdit = useCallback(() => {
    if (isQuickMode && (quickSavePendingRef.current || isSaving)) {
      return
    }
    if (hasLocalChanges) {
      setShowCancelConfirm(true)
      return
    }
    closeForm()
    setIsEditMode(false)
    setDrafts(initialDrafts)
    discardTransactionsRef.current.clear()
    addedByMistakeRef.current.clear()
  }, [closeForm, hasLocalChanges, initialDrafts, isQuickMode, isSaving])

  useModalBackHandler(showCancelConfirm, () => setShowCancelConfirm(false))
  useModalBackHandler(showDiscardFormConfirm, () =>
    setShowDiscardFormConfirm(false),
  )
  useModalBackHandler(deleteTarget !== null, () => setDeleteTarget(null))
  useModalBackHandler(formState !== null, handleCloseForm)
  useModalBackHandler(isEditMode && !formState, handleCancelEdit)

  const assetTitle = translate(`${assetPath}.title`)
  const assetDescription = translate(`${assetPath}.description`)

  const isManualDraft = useCallback((draft: ManualPositionDraft<any>) => {
    const source = (draft as { source?: DataSource | null }).source
    return (source ?? DataSource.MANUAL) === DataSource.MANUAL
  }, [])

  const buildSavePayloadByEntity =
    useCallback((): ManualSavePayloadByEntity => {
      const result: ManualSavePayloadByEntity = new Map()

      const entityIds = new Set<string>()
      drafts.forEach(draft => {
        if (isManualDraft(draft)) {
          entityIds.add(draft.entityId)
        }
      })
      initialDrafts.forEach(draft => {
        if (isManualDraft(draft)) {
          entityIds.add(draft.entityId)
        }
      })

      entityIds.forEach(entityId => {
        const manualEntries = drafts.filter(
          draft => draft.entityId === entityId && isManualDraft(draft),
        )

        const isNewEntityGroup = manualEntries.some(draft => {
          if (draft.isNewEntity) return true
          if (typeof draft.entityId === "string") {
            return draft.entityId.startsWith("new-")
          }
          return false
        })

        // Skip entities with no actual changes (no dirty/new/deleted drafts)
        const entityHasDeleted = initialDrafts.some(
          d =>
            isManualDraft(d) &&
            d.entityId === entityId &&
            d.originalId &&
            !drafts.some(cur => cur.originalId === d.originalId),
        )
        const entityHasDirty = manualEntries.some(d => {
          if (!d.originalId) return true
          const initial = initialDrafts.find(i => i.originalId === d.originalId)
          if (!initial) return true
          return (
            serialize(config.normalizeDraftForCompare(d)) !==
            serialize(config.normalizeDraftForCompare(initial))
          )
        })
        const entityHasChanges =
          isNewEntityGroup || entityHasDeleted || entityHasDirty
        if (!entityHasChanges) return

        const entries = manualEntries.map(draft => ({
          draft,
          payload: config.toPayloadEntry(draft) as Record<string, any>,
        }))

        const resolvedNewEntityName = isNewEntityGroup
          ? (manualEntries
              .map(
                draft =>
                  draft.newEntityName?.trim() ||
                  draft.entityName?.trim() ||
                  null,
              )
              .find((value): value is string => Boolean(value)) ?? null)
          : null

        let newEntityIconUrl: string | null = null
        let netCryptoEntityDetails: {
          provider_asset_id: string
          provider: string
        } | null = null
        if (asset === "crypto" && isNewEntityGroup) {
          const cryptoDraft = manualEntries.find(
            draft =>
              draft._new_entity_icon_url || draft._net_crypto_entity_details,
          )
          if (cryptoDraft) {
            newEntityIconUrl = cryptoDraft._new_entity_icon_url || null
            netCryptoEntityDetails =
              cryptoDraft._net_crypto_entity_details || null
          }
        }

        const removedOriginalIds = initialDrafts
          .filter(
            draft =>
              draft.entityId === entityId &&
              draft.originalId &&
              !drafts.some(current => current.originalId === draft.originalId),
          )
          .map(draft => draft.originalId as string)
        const discardTransactionsOf = removedOriginalIds.filter(id =>
          discardTransactionsRef.current.has(id),
        )
        const entriesAddedByMistake = removedOriginalIds.filter(id =>
          addedByMistakeRef.current.has(id),
        )

        result.set(entityId, {
          productType: config.productType,
          entries,
          isNewEntity: isNewEntityGroup,
          newEntityName: resolvedNewEntityName,
          newEntityIconUrl,
          netCryptoEntityDetails,
          discardTransactionsOf,
          entriesAddedByMistake,
        })
      })

      return result
    }, [asset, drafts, initialDrafts, config, isManualDraft])

  const saveManualUpdates = useCallback(
    async (payload: UpdatePositionRequest) => {
      const response = await saveManualPositions(payload)
      if (payload.entity_id) {
        await refreshEntity(payload.entity_id)
      }
      return response?.transactions ?? null
    },
    [refreshEntity],
  )

  const handleSaveChanges = useCallback(
    async (options?: {
      preserveEditMode?: boolean
      closeFormOnSuccess?: boolean
    }) => {
      const preserveEditMode = options?.preserveEditMode ?? false
      const closeFormOnSuccess = options?.closeFormOnSuccess ?? false

      if (isSaving) {
        return
      }

      setIsSaving(true)
      try {
        const payloadsByEntity = buildSavePayloadByEntity()
        if (payloadsByEntity.size === 0) {
          if (closeFormOnSuccess) {
            closeForm()
          }
          if (!preserveEditMode) {
            setIsEditMode(false)
          }
          setHasLocalChanges(false)
          return
        }

        const requestPromises: Promise<ManualTransactionChanges | null>[] = []
        let createdNewEntity = false
        let missingNewEntityName = false

        payloadsByEntity.forEach(
          (
            {
              productType,
              entries,
              isNewEntity,
              newEntityName,
              newEntityIconUrl,
              netCryptoEntityDetails,
              discardTransactionsOf,
              entriesAddedByMistake,
            },
            entityId,
          ) => {
            const recordsInvestment =
              productType === ProductType.FACTORING ||
              productType === ProductType.REAL_ESTATE_CF ||
              productType === ProductType.DEPOSIT
            const payloadEntries = entries.map(({ payload, draft }) => {
              const entry = { ...payload }
              if (!draft.originalId) {
                const nextId =
                  typeof entry.id === "string" && entry.id.trim() !== ""
                    ? entry.id
                    : null
                if (recordsInvestment) {
                  // each new entry keeps the choice made when it was added
                  entry.tx_options = {
                    ...entry.tx_options,
                    create_transactions:
                      (draft as any)._createInvestmentTxs !== false,
                  }
                }
                return { ...entry, id: nextId }
              }
              return entry
            })

            if (isNewEntity && payloadEntries.length === 0) {
              return
            }

            const newDrafts = entries.filter(entry => entry.draft.isNewEntity)
            const isPlaceholderEntity =
              typeof entityId === "string" && entityId.startsWith("new-")
            const treatAsNewEntity =
              Boolean(isNewEntity) ||
              isPlaceholderEntity ||
              newDrafts.length > 0

            const productPayload =
              productType === ProductType.CRYPTO
                ? {
                    entries:
                      payloadEntries.length > 0
                        ? [
                            {
                              id: null,
                              address: null,
                              name: null,
                              assets: payloadEntries,
                            },
                          ]
                        : [],
                  }
                : {
                    entries: payloadEntries,
                  }

            const requestPayload: UpdatePositionRequest = {
              products: {
                [productType]: productPayload as any,
              },
            }

            if (discardTransactionsOf?.length) {
              requestPayload.discard_transactions_of = discardTransactionsOf
            }
            if (entriesAddedByMistake?.length) {
              requestPayload.entries_added_by_mistake = entriesAddedByMistake
            }

            if (treatAsNewEntity) {
              const trimmedName =
                newEntityName?.trim() ||
                newDrafts
                  .map(entry => entry.draft.newEntityName?.trim())
                  .find(Boolean) ||
                newDrafts
                  .map(entry => entry.draft.entityName?.trim())
                  .find(Boolean) ||
                null

              if (!trimmedName) {
                console.warn(
                  "Skipping manual position payload without new entity name",
                  { entityId },
                )
                missingNewEntityName = true
                return
              }

              requestPayload.new_entity_name = trimmedName
              if (newEntityIconUrl) {
                requestPayload.new_entity_icon_url = newEntityIconUrl
              }
              if (netCryptoEntityDetails) {
                requestPayload.net_crypto_entity_details =
                  netCryptoEntityDetails
              }
              if ("entity_id" in requestPayload) {
                delete requestPayload.entity_id
              }
              createdNewEntity = true
            } else {
              requestPayload.entity_id = entityId
            }

            requestPromises.push(saveManualUpdates(requestPayload))
          },
        )

        if (missingNewEntityName) {
          showToast(
            translate("management.manualPositions.toasts.saveError"),
            "error",
          )
          setIsSaving(false)
          return
        }

        const transactionChanges: ManualTransactionChanges = {
          created: [],
          updated: [],
          deleted: [],
        }
        if (requestPromises.length > 0) {
          const responses = await Promise.all(requestPromises)
          responses.forEach(changes => {
            if (!changes) return
            transactionChanges.created.push(...changes.created)
            transactionChanges.updated.push(...changes.updated)
            transactionChanges.deleted.push(...changes.deleted)
          })
        }
        discardTransactionsRef.current.clear()
        addedByMistakeRef.current.clear()

        if (createdNewEntity) {
          await fetchEntities()
          await refreshData()
        }
        showTransactionChangesToast(
          translate("management.manualPositions.toasts.saveSuccess"),
          transactionChanges,
        )
        if (closeFormOnSuccess) {
          closeForm()
        }
        if (!preserveEditMode) {
          setIsEditMode(false)
        }
        setHasLocalChanges(false)
      } catch (error) {
        console.error("Error saving manual positions", error)
        if (preserveEditMode) {
          setDrafts(initialDrafts)
          setHasLocalChanges(false)
        }
        showToast(
          translate("management.manualPositions.toasts.saveError"),
          "error",
        )
      } finally {
        setIsSaving(false)
      }
    },
    [
      buildSavePayloadByEntity,
      isSaving,
      saveManualUpdates,
      fetchEntities,
      refreshData,
      showToast,
      showTransactionChangesToast,
      translate,
      closeForm,
      initialDrafts,
    ],
  )

  useEffect(() => {
    if (
      !isQuickMode ||
      quickSaveRequest === 0 ||
      !quickSavePendingRef.current
    ) {
      return
    }

    if (isSaving) {
      return
    }

    quickSavePendingRef.current = false
    void handleSaveChanges({
      preserveEditMode: true,
      closeFormOnSuccess: true,
    })
  }, [handleSaveChanges, isQuickMode, isSaving, quickSaveRequest])

  const collectSavePayload = useCallback((): ManualSavePayloadByEntity => {
    const payloads = buildSavePayloadByEntity()
    const clone: ManualSavePayloadByEntity = new Map()

    payloads.forEach((value, key) => {
      clone.set(key, {
        productType: value.productType,
        entries: value.entries.map(entry => ({
          draft: entry.draft,
          payload: { ...entry.payload },
        })),
        isNewEntity: value.isNewEntity,
        newEntityName: value.newEntityName ?? null,
        discardTransactionsOf: value.discardTransactionsOf,
        entriesAddedByMistake: value.entriesAddedByMistake,
      })
    })

    return clone
  }, [buildSavePayloadByEntity])

  const setSavingState = useCallback((value: boolean) => {
    setIsSaving(value)
  }, [])

  const handleExternalSaveSuccess = useCallback(() => {
    discardTransactionsRef.current.clear()
    addedByMistakeRef.current.clear()
    setIsEditMode(false)
    setHasLocalChanges(false)
  }, [])

  const addLabel = translate(`${assetPath}.add`)

  const editLabel = translate("common.edit")
  const cancelLabel = translate("common.cancel")
  const doneLabel = translate("common.done")
  const saveLabel = translate("common.save")

  const discardTitle = translate(
    "management.manualPositions.shared.discardChangesTitle",
  )
  const discardMessage = translate(
    "management.manualPositions.shared.discardChangesMessage",
  )
  const deleteTitle = translate("management.manualPositions.shared.deleteTitle")
  const baseDeleteMessage = translate(
    "management.manualPositions.shared.deleteMessage",
  )
  const linkedFundsWarningMessage = useMemo(() => {
    if (asset !== "fundPortfolios" || !deleteTarget) {
      return null
    }
    const draft = drafts.find(item => item.localId === deleteTarget)
    if (!draft) {
      return null
    }
    const linkedFunds = getLinkedManualFunds(draft)
    if (linkedFunds.length === 0) {
      return null
    }
    const key =
      linkedFunds.length === 1
        ? "management.manualPositions.fundPortfolios.deleteWarning.single"
        : "management.manualPositions.fundPortfolios.deleteWarning.plural"
    return translate(key, { count: linkedFunds.length })
  }, [asset, deleteTarget, drafts, getLinkedManualFunds, translate])

  const linkedBankAccountWarningMessage = useMemo(() => {
    if (asset !== "bankAccounts" || !deleteTarget) {
      return null
    }
    const draft = drafts.find(item => item.localId === deleteTarget)
    if (!draft) {
      return null
    }

    const linkedCards = getLinkedManualCards(draft)
    const linkedPortfolios = getLinkedManualPortfoliosForAccount(draft)

    if (linkedCards.length === 0 && linkedPortfolios.length === 0) {
      return null
    }

    const parts: string[] = []
    if (linkedCards.length > 0) {
      const key =
        linkedCards.length === 1
          ? "management.manualPositions.bankAccounts.deleteWarning.single"
          : "management.manualPositions.bankAccounts.deleteWarning.plural"
      parts.push(translate(key, { count: linkedCards.length }))
    }
    if (linkedPortfolios.length > 0) {
      const key =
        linkedPortfolios.length === 1
          ? "management.manualPositions.bankAccounts.deletePortfolioWarning.single"
          : "management.manualPositions.bankAccounts.deletePortfolioWarning.plural"
      parts.push(translate(key, { count: linkedPortfolios.length }))
    }

    return parts.join("\n\n")
  }, [
    asset,
    deleteTarget,
    drafts,
    getLinkedManualCards,
    getLinkedManualPortfoliosForAccount,
    translate,
  ])

  const getDraftByOriginalId = useCallback(
    (originalId: string) => drafts.find(item => item.originalId === originalId),
    [drafts],
  )

  const getDraftByLocalId = useCallback(
    (localId: string) => drafts.find(item => item.localId === localId),
    [drafts],
  )

  const editByLocalId = useCallback(
    (localId: string) => {
      const draft = getDraftByLocalId(localId)
      if (!draft) return
      handleEditDraft(draft)
    },
    [getDraftByLocalId, handleEditDraft],
  )

  const getInitialDraftByOriginalId = useCallback(
    (originalId: string) =>
      initialDrafts.find(item => item.originalId === originalId),
    [initialDrafts],
  )

  const normalizedInitialDrafts = useMemo(() => {
    const map = new Map<string, string>()
    initialDrafts.forEach(draft => {
      if (draft.originalId) {
        map.set(
          draft.originalId,
          serialize(config.normalizeDraftForCompare(draft)),
        )
      }
    })
    return map
  }, [initialDrafts, config])

  const deletedOriginalIds = useMemo(() => {
    const initialIds = new Set(
      initialDrafts.map(draft => draft.originalId).filter(Boolean) as string[],
    )
    drafts.forEach(draft => {
      if (draft.originalId) {
        initialIds.delete(draft.originalId)
      }
    })
    return initialIds
  }, [drafts, initialDrafts])

  useEffect(() => {
    setManualDraftsForAsset(asset, drafts)
    setManualDeletedOriginalIdsForAsset(asset, deletedOriginalIds)
  }, [asset, drafts, deletedOriginalIds])

  const editByOriginalId = useCallback(
    (originalId: string) => {
      const draft = getDraftByOriginalId(originalId)
      if (!draft) return
      handleEditDraft(draft)
    },
    [getDraftByOriginalId, handleEditDraft],
  )

  const deleteByOriginalId = useCallback(
    (originalId: string) => {
      const draft = getDraftByOriginalId(originalId)
      if (!draft) return
      setDeleteTarget(draft.localId)
    },
    [getDraftByOriginalId],
  )

  const deleteByLocalId = useCallback((localId: string) => {
    setDeleteTarget(localId)
  }, [])

  const removeByOriginalId = useCallback(
    (
      originalId: string,
      options?: { discardTransactions?: boolean; addedByMistake?: boolean },
    ) => {
      const draft = getDraftByOriginalId(originalId)
      if (!draft) return
      const remember = (set: Set<string>, value?: boolean) => {
        if (value) set.add(originalId)
        else set.delete(originalId)
      }
      remember(discardTransactionsRef.current, options?.discardTransactions)
      remember(addedByMistakeRef.current, options?.addedByMistake)
      removeDraft(draft.localId)
    },
    [getDraftByOriginalId, removeDraft],
  )

  const enterEditMode = useCallback(() => {
    setIsEditMode(true)
  }, [])

  const beginCreate = useCallback(
    (options?: { entityId?: string }) => {
      handleAddDraft(options?.entityId)
    },
    [handleAddDraft],
  )

  const requestSave = useCallback(
    () => handleSaveChanges(),
    [handleSaveChanges],
  )

  const requestCancel = useCallback(
    () => handleCancelEdit(),
    [handleCancelEdit],
  )

  const isDraftDirty = useCallback(
    (draft: ManualPositionDraft<any>) => {
      if (!draft.originalId) return true
      const baseline = normalizedInitialDrafts.get(draft.originalId)
      if (!baseline) return true
      const normalized = serialize(config.normalizeDraftForCompare(draft))
      return normalized !== baseline
    },
    [config, normalizedInitialDrafts],
  )

  const contextValue = useMemo<ManualPositionsContextValue>(
    () => ({
      asset,
      isEditMode,
      isQuickMode,
      hasLocalChanges,
      isSaving,
      manualEntities,
      assetTitle,
      assetDescription,
      addLabel,
      editLabel,
      cancelLabel,
      doneLabel,
      saveLabel,
      translate,
      drafts,
      beginCreate,
      editByOriginalId,
      editByLocalId,
      deleteByOriginalId,
      deleteByLocalId,
      removeByOriginalId,
      enterEditMode,
      requestSave,
      requestCancel,
      getDraftByOriginalId,
      getDraftByLocalId,
      getInitialDraftByOriginalId,
      isEntryDeleted: originalId => deletedOriginalIds.has(originalId),
      isDraftDirty,
      assetPath,
      collectSavePayload,
      setSavingState,
      handleExternalSaveSuccess,
    }),
    [
      asset,
      isEditMode,
      isQuickMode,
      hasLocalChanges,
      isSaving,
      manualEntities,
      assetTitle,
      assetDescription,
      addLabel,
      editLabel,
      cancelLabel,
      doneLabel,
      saveLabel,
      translate,
      drafts,
      beginCreate,
      editByOriginalId,
      editByLocalId,
      deleteByOriginalId,
      deleteByLocalId,
      removeByOriginalId,
      enterEditMode,
      requestSave,
      requestCancel,
      getDraftByOriginalId,
      getDraftByLocalId,
      getInitialDraftByOriginalId,
      deletedOriginalIds,
      isDraftDirty,
      assetPath,
      collectSavePayload,
      setSavingState,
      handleExternalSaveSuccess,
    ],
  )

  return (
    <ManualPositionsContext.Provider value={contextValue}>
      {className ? <div className={className}>{children}</div> : children}

      <ConfirmationDialog
        isOpen={showCancelConfirm}
        title={discardTitle}
        message={discardMessage}
        confirmText={translate("common.discard")}
        cancelText={translate("common.cancel")}
        onConfirm={() => {
          setShowCancelConfirm(false)
          closeForm()
          setIsEditMode(false)
          setHasLocalChanges(false)
          setDrafts(initialDrafts)
        }}
        onCancel={() => setShowCancelConfirm(false)}
      />

      <ConfirmationDialog
        isOpen={showDiscardFormConfirm}
        title={discardTitle}
        message={discardMessage}
        confirmText={translate("common.discard")}
        cancelText={translate("common.cancel")}
        onConfirm={() => {
          setShowDiscardFormConfirm(false)
          closeForm()
        }}
        onCancel={() => setShowDiscardFormConfirm(false)}
      />

      <ConfirmationDialog
        isOpen={deleteTarget !== null}
        title={deleteTitle}
        message={baseDeleteMessage}
        confirmText={translate("common.delete")}
        cancelText={translate("common.cancel")}
        onConfirm={handleDeleteDraft}
        onCancel={() => setDeleteTarget(null)}
        warning={
          [linkedFundsWarningMessage, linkedBankAccountWarningMessage]
            .filter((value): value is string => Boolean(value))
            .join("\n\n") || undefined
        }
      />

      <AnimatePresence>
        {formState && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="fixed inset-0 bg-black/60 flex items-center justify-center p-4 z-[16000]"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.95, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 10 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
              className="w-full max-w-3xl"
            >
              <Card className="max-h-[90vh] flex flex-col">
                <CardHeader className="space-y-2">
                  <CardTitle>
                    {formMode === "create"
                      ? translate(`${assetPath}.form.createTitle`)
                      : translate(`${assetPath}.form.editTitle`)}
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex-1 overflow-y-auto">
                  {config.renderFormFields({
                    form: formState,
                    updateField: (field, value) =>
                      updateField(field as string, value),
                    errors: formErrors,
                    clearError: field => clearError(field as string),
                    t: translate,
                    entityOptions: manualEntities,
                    currencyOptions,
                    defaultCurrency,
                    locale,
                    mode: formMode,
                    canEditEntity:
                      formMode === "create" ||
                      !activeDraft?.originalId ||
                      Boolean(activeDraft?.isNewEntity),
                    exchangeRates,
                    accountOptions: linkedAccountOptions,
                    portfolioOptions: linkedPortfolioOptions,
                  })}
                </CardContent>
                {(() => {
                  if (!formState) return null

                  let trackerCandidate: string | null = null
                  let trackerStatus: "auto" | "on" | "off" = "auto"
                  let isLoanTrackingAvailable = false
                  let isLoanTrackingActive = false

                  if (asset === "funds") {
                    const fundForm = formState as unknown as FundFormState
                    trackerCandidate = getFundTrackerCandidate(fundForm)
                    trackerStatus = fundForm._tracker_status ?? "auto"
                  } else if (asset === "stocks") {
                    const stockForm = formState as unknown as StockFormState
                    trackerCandidate = getStockTrackerCandidate(stockForm)
                    trackerStatus = stockForm._tracker_status ?? "auto"
                  } else if (asset === "bankLoans") {
                    const loanForm = formState as unknown as BankLoanFormState
                    isLoanTrackingAvailable = loanForm.interest_type === "FIXED"
                    isLoanTrackingActive =
                      isLoanTrackingAvailable && Boolean(loanForm.track_loan)
                  }

                  const isTrackingAvailable =
                    asset === "bankLoans"
                      ? isLoanTrackingAvailable
                      : Boolean(trackerCandidate)
                  const isTrackingActive =
                    asset === "bankLoans"
                      ? isLoanTrackingActive
                      : isTrackingAvailable &&
                        (trackerStatus === "on" || trackerStatus === "auto")

                  const handleToggleTrack = () => {
                    if (!isTrackingAvailable) return
                    if (asset === "bankLoans") {
                      updateField("track_loan", isTrackingActive ? "" : "true")
                      return
                    }

                    const nextStatus = isTrackingActive ? "off" : "on"
                    updateField("_tracker_status", nextStatus)

                    // When re-enabling tracking, recalculate market value
                    if (nextStatus === "on") {
                      const form = formState as any
                      const instrumentPriceString =
                        form._instrument_price_value?.trim() ?? ""
                      const instrumentPrice =
                        instrumentPriceString &&
                        !isNaN(Number(instrumentPriceString))
                          ? Number(instrumentPriceString)
                          : null

                      if (
                        instrumentPrice != null &&
                        Number.isFinite(instrumentPrice)
                      ) {
                        const instrumentCurrency =
                          form._instrument_currency?.trim().toUpperCase() ?? ""
                        const selectedCurrency =
                          form.currency?.trim().toUpperCase() ?? ""

                        const priceInSelectedCurrency =
                          manualPositionConvertPriceToCurrency(
                            instrumentPrice,
                            instrumentCurrency || null,
                            selectedCurrency || null,
                            exchangeRates ?? null,
                          )

                        const sharesString = form.shares?.trim() ?? ""
                        const shares =
                          sharesString && !isNaN(Number(sharesString))
                            ? Number(sharesString)
                            : null

                        if (shares != null && shares > 0) {
                          const total = priceInSelectedCurrency * shares
                          const formattedTotal =
                            manualPositionFormatNumberInput(total, {
                              maximumFractionDigits: 4,
                            })
                          if (formattedTotal) {
                            updateField("market_value", formattedTotal)
                            clearError("market_value")
                          }
                        }
                      }
                    }
                  }

                  const hasCreateInvestmentToggle =
                    (formMode === "create" || !activeDraft?.originalId) &&
                    (asset === "factoring" ||
                      asset === "realEstateCf" ||
                      asset === "deposits")
                  const createInvestmentTxsInfo = translate(
                    asset === "deposits"
                      ? "management.manualPositions.deposits.createInvestmentTxsInfo"
                      : "management.manualPositions.shared.createInvestmentTxsInfo",
                  )

                  return (
                    <CardFooter
                      className={cn(
                        "flex w-full flex-wrap items-center justify-between gap-2",
                        asset === "funds" ||
                          asset === "stocks" ||
                          asset === "bankLoans" ||
                          hasCreateInvestmentToggle
                          ? "max-sm:flex-nowrap max-sm:pt-4 max-sm:pb-4"
                          : "max-sm:flex-col max-sm:items-end",
                      )}
                    >
                      <div className="flex items-center gap-2">
                        {asset === "funds" ||
                        asset === "stocks" ||
                        asset === "bankLoans" ? (
                          <>
                            <button
                              type="button"
                              role="switch"
                              aria-checked={isTrackingActive}
                              aria-pressed={isTrackingActive}
                              onClick={handleToggleTrack}
                              disabled={!isTrackingAvailable}
                              title={
                                isTrackingAvailable
                                  ? undefined
                                  : asset === "bankLoans"
                                    ? translate(
                                        "management.manualPositions.bankLoans.fields.trackLoanInfo",
                                      )
                                    : translate(
                                        "management.manualPositions.shared.trackPriceUnavailable",
                                      )
                              }
                              className={cn(
                                "inline-flex items-center gap-2 whitespace-nowrap rounded-md border px-3 py-1.5 text-sm font-medium transition-colors max-sm:h-9",
                                isTrackingActive
                                  ? "border-primary bg-primary text-primary-foreground"
                                  : "border-border bg-muted text-muted-foreground hover:bg-muted/70",
                                !isTrackingAvailable &&
                                  "cursor-not-allowed opacity-50 hover:bg-muted",
                              )}
                            >
                              <span
                                className={cn(
                                  "flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border transition-colors",
                                  isTrackingActive
                                    ? "border-primary-foreground/40 bg-background/20"
                                    : "border-border bg-background/40",
                                )}
                              >
                                <Check
                                  className={cn(
                                    "h-3 w-3 transition-opacity",
                                    isTrackingActive
                                      ? "opacity-100"
                                      : "opacity-0",
                                  )}
                                />
                              </span>
                              {asset === "bankLoans" ? (
                                <span>
                                  {translate(
                                    "management.manualPositions.bankLoans.fields.trackLoanLabel",
                                  )}
                                </span>
                              ) : (
                                <>
                                  <span className="sm:hidden">
                                    {translate(
                                      "management.manualPositions.shared.trackPriceShort",
                                    )}
                                  </span>
                                  <span className="hidden sm:inline">
                                    {translate(
                                      "management.manualPositions.shared.trackPrice",
                                    )}
                                  </span>
                                </>
                              )}
                            </button>
                            {asset === "bankLoans" && (
                              <Popover>
                                <PopoverTrigger asChild>
                                  <button
                                    type="button"
                                    aria-label={translate(
                                      "management.manualPositions.bankLoans.fields.trackLoanInfo",
                                    )}
                                    className="inline-flex cursor-help items-center text-gray-400 hover:text-gray-500"
                                  >
                                    <Info className="h-3.5 w-3.5" />
                                  </button>
                                </PopoverTrigger>
                                <PopoverContent
                                  className="w-72 text-xs"
                                  side="top"
                                >
                                  {translate(
                                    "management.manualPositions.bankLoans.fields.trackLoanInfo",
                                  )}
                                </PopoverContent>
                              </Popover>
                            )}
                          </>
                        ) : hasCreateInvestmentToggle ? (
                          <>
                            <button
                              type="button"
                              role="switch"
                              data-testid="create-investment-txs-toggle"
                              aria-checked={createInvestmentTxs}
                              aria-pressed={createInvestmentTxs}
                              onClick={() =>
                                setCreateInvestmentTxs(value => !value)
                              }
                              className={cn(
                                "inline-flex items-center gap-2 whitespace-nowrap rounded-md border px-3 py-1.5 text-sm font-medium transition-colors max-sm:h-9",
                                createInvestmentTxs
                                  ? "border-primary bg-primary text-primary-foreground"
                                  : "border-border bg-muted text-muted-foreground hover:bg-muted/70",
                              )}
                            >
                              <span
                                className={cn(
                                  "flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border transition-colors",
                                  createInvestmentTxs
                                    ? "border-primary-foreground/40 bg-background/20"
                                    : "border-border bg-background/40",
                                )}
                              >
                                <Check
                                  className={cn(
                                    "h-3 w-3 transition-opacity",
                                    createInvestmentTxs
                                      ? "opacity-100"
                                      : "opacity-0",
                                  )}
                                />
                              </span>
                              <span className="sm:hidden">
                                {translate(
                                  "management.manualPositions.shared.createInvestmentTxsShort",
                                )}
                              </span>
                              <span className="hidden sm:inline">
                                {translate(
                                  "management.manualPositions.shared.createInvestmentTxs",
                                )}
                              </span>
                            </button>
                            <Popover>
                              <PopoverTrigger asChild>
                                <button
                                  type="button"
                                  aria-label={createInvestmentTxsInfo}
                                  className="inline-flex cursor-help items-center text-gray-400 hover:text-gray-500"
                                >
                                  <Info className="h-3.5 w-3.5" />
                                </button>
                              </PopoverTrigger>
                              <PopoverContent
                                className="w-72 text-xs"
                                side="top"
                              >
                                {createInvestmentTxsInfo}
                              </PopoverContent>
                            </Popover>
                          </>
                        ) : null}
                      </div>
                      <div
                        className={cn(
                          "flex shrink-0 items-center gap-2",
                          "ml-auto",
                        )}
                      >
                        <Button
                          variant="outline"
                          onClick={handleCloseForm}
                          aria-label={translate("common.cancel")}
                          title={translate("common.cancel")}
                          className="h-9 w-9 p-0"
                        >
                          <X className="h-4 w-4" />
                        </Button>
                        <Button
                          onClick={handleSubmitForm}
                          aria-label={translate("common.save")}
                          title={translate("common.save")}
                          disabled={isSaving}
                          className="h-9 w-9 p-0"
                        >
                          <Save className="h-4 w-4" />
                        </Button>
                      </div>
                    </CardFooter>
                  )
                })()}
              </Card>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </ManualPositionsContext.Provider>
  )
}

export function ManualPositionsControls({ className }: { className?: string }) {
  const {
    isEditMode,
    isQuickMode,
    isSaving,
    manualEntities,
    addLabel,
    editLabel,
    beginCreate,
    enterEditMode,
    requestCancel,
    doneLabel,
  } = useManualPositions()

  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-2 sm:justify-end",
        className,
      )}
    >
      <Button
        variant="default"
        size="sm"
        onClick={() => beginCreate()}
        disabled={manualEntities.length === 0}
        className="flex items-center gap-1.5 h-7 px-2 min-[400px]:h-9 min-[400px]:gap-2 min-[400px]:px-3"
      >
        <Plus className="h-3.5 w-3.5" />
        <span className="hidden sm:inline">{addLabel}</span>
      </Button>
      {!isEditMode && (
        <Button
          variant="default"
          size="sm"
          onClick={enterEditMode}
          className="flex items-center gap-1.5 h-7 px-2 min-[400px]:h-9 min-[400px]:gap-2 min-[400px]:px-3"
        >
          <Pencil className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{editLabel}</span>
        </Button>
      )}
      {isEditMode && isQuickMode && (
        <Button
          variant="default"
          size="sm"
          onClick={requestCancel}
          disabled={isSaving}
          className="flex items-center gap-1.5 h-7 px-2 min-[400px]:h-9 min-[400px]:gap-2 min-[400px]:px-3"
        >
          <Check className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{doneLabel}</span>
        </Button>
      )}
    </div>
  )
}

export function ManualPositionsEditBanner({
  className,
}: {
  className?: string
}) {
  const {
    isEditMode,
    isQuickMode,
    hasLocalChanges,
    isSaving,
    cancelLabel,
    saveLabel,
    translate,
    requestCancel,
    requestSave,
  } = useManualPositions()

  if (!isEditMode || isQuickMode) {
    return null
  }

  return (
    <div
      className={cn(
        "flex items-center gap-3 rounded-lg border border-blue-400/50 bg-blue-50 px-3 py-2 dark:border-blue-500/40 dark:bg-blue-950/40",
        className,
      )}
    >
      <div className="flex items-center gap-2 min-w-0">
        <div className="relative flex-shrink-0">
          <Pencil className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
        </div>
        <span className="text-sm font-medium text-blue-700 dark:text-blue-300 truncate">
          {translate("common.editing")}
        </span>
        {hasLocalChanges && (
          <>
            <span className="text-blue-300 dark:text-blue-600">·</span>
            <span className="text-xs text-blue-600/80 dark:text-blue-400/80 truncate hidden sm:inline">
              {translate("management.unsavedChanges")}
            </span>
            <span className="relative flex h-2 w-2 flex-shrink-0 sm:hidden">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-75" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-blue-500" />
            </span>
          </>
        )}
      </div>
      <div className="ml-auto flex items-center gap-1.5 flex-shrink-0">
        <Button
          variant="ghost"
          size="sm"
          onClick={requestCancel}
          disabled={isSaving}
          className="h-7 px-2 text-xs bg-white text-foreground hover:bg-gray-100 dark:bg-white/90 dark:text-gray-900 dark:hover:bg-white"
        >
          <X className="h-3 w-3" />
          <span className="hidden sm:inline ml-1">{cancelLabel}</span>
        </Button>
        <Button
          data-testid="save-positions"
          size="sm"
          onClick={requestSave}
          disabled={isSaving || !hasLocalChanges}
          className="h-7 px-2.5 text-xs bg-white text-foreground hover:bg-gray-100 dark:bg-white/90 dark:text-gray-900 dark:hover:bg-white disabled:opacity-40"
        >
          {isSaving ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : (
            <Save className="h-3 w-3" />
          )}
          <span className="hidden sm:inline ml-1">{saveLabel}</span>
        </Button>
      </div>
    </div>
  )
}
