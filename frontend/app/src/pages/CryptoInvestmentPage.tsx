import React, { useMemo, useState, useCallback, useRef, useEffect } from "react"
import { createPortal } from "react-dom"
import { useI18n } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useAppContext } from "@/context/AppContext"
import { Card, CardContent } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { EditDialog } from "@/components/ui/EditDialog"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { InvestmentPerformanceIndicator } from "@/components/ui/InvestmentPerformanceIndicator"
import { InvestmentFilters } from "@/components/InvestmentFilters"
import { InvestmentDistributionChart } from "@/components/InvestmentDistributionChart"
import { InvestmentEvolutionTimeline } from "@/components/InvestmentEvolutionTimeline"
import type { OrbitBubbleItem } from "@/components/DonutOrbitBubbles"
import { formatCurrency, formatGainLoss, formatNumber } from "@/lib/formatters"
import { Sensitive } from "@/components/ui/Sensitive"
import { formatChainName, normalizeCryptoChain } from "@/utils/cryptoChains"
import { copyToClipboard } from "@/lib/clipboard"
import {
  calculateCryptoAssetInitialInvestment,
  calculateCryptoAssetValue,
  calculateCryptoValue,
  calculateInvestmentDistribution,
  classifyCryptoPositionKind,
  convertCurrency,
  getCryptoRateKey,
  getWalletAssets,
  tryConvertCurrency,
} from "@/utils/financialDataUtils"
import { cryptoAssetIdentity } from "@/utils/cryptoAssets"
import {
  ProductType,
  CryptoCurrencyWallet,
  CryptoCurrencyPosition,
  CryptoCurrencyType,
  CryptoPositionType,
  DerivativeDetail,
  DerivativePositions,
  PositionDirection,
  MarginType,
} from "@/types/position"
import {
  DataSource,
  EntityOrigin,
  EntityType,
  type Entity,
  type ExchangeRates,
} from "@/types"
import {
  ArrowLeft,
  Copy,
  Check,
  Wallet,
  Edit3,
  Trash2,
  MoreVertical,
  Layers,
  FlaskConical,
  X,
  DollarSign,
  ShieldAlert,
  Tag,
  List,
} from "lucide-react"
import { getIconForAssetType } from "@/utils/dashboardUtils"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { CategoryGoalButton } from "@/components/goals/CategoryGoalButton"
import { useNavigate } from "react-router-dom"
import { MultiSelectOption } from "@/components/ui/MultiSelect"
import { AnimatePresence, motion } from "framer-motion"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/Tabs"
import { deleteCryptoWallet, updateCryptoWallet } from "@/services/api"
import {
  ManualPositionsManager,
  ManualPositionsControls,
  ManualPositionsEditBanner,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { ManualPositionActions } from "@/components/manual/ManualPositionActions"
import { HoldingRowActions } from "@/components/manual/holdings/HoldingRowActions"
import {
  useManualHoldingActions,
  type HoldingDraftLike,
} from "@/components/manual/holdings/useManualHoldingActions"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { cn } from "@/lib/utils"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { WalletAddressesDialog } from "@/components/WalletAddressesDialog"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"

const STABLECOIN_CURRENCIES: Record<string, string> = { BNFCR: "USD" }
const normalizeDerivativeCurrency = (currency: string) =>
  STABLECOIN_CURRENCIES[currency] || currency

interface WalletAssetView {
  asset: CryptoCurrencyPosition
  symbol: string
  displayName: string
  value: number
  valueAvailable: boolean
  initialInvestment: number
  roi: number | null
  amount: number
  currentPrice: number
  isToken: boolean
  isDefi: boolean
  protocol: string | null
  chain: string | null
  positionType: CryptoPositionType | null
  iconUrl: string | null
  hasAssetDetails: boolean
  groupingKey: string
  isManual: boolean
  originalId?: string
  localId?: string
}

interface WalletWithComputed {
  wallet: CryptoCurrencyWallet
  assets: WalletAssetView[]
  nativeAssets: WalletAssetView[]
  tokenAssets: WalletAssetView[]
  defiAssets: WalletAssetView[]
  totalValue: number
  totalInitialInvestment: number
  accountId?: string | null
  accountName?: string | null
}

interface EntityWalletGroup {
  entity: Pick<Entity, "id" | "name"> & {
    type?: EntityType
    origin?: EntityOrigin
    icon_url?: string | null
  }
  wallets: WalletWithComputed[]
  totalValue: number
  totalInitialInvestment: number
}

interface NetworkAssetSummary {
  key: string
  groupingKey: string
  displayName: string
  symbol: string
  iconUrl: string | null
  totalValue: number
  valueAvailable: boolean
  totalInitialInvestment: number
  roi: number | null
  totalAmount: number
  currentPrice: number
  isDefi: boolean
  protocol: string | null
  chain: string | null
  positionType: CryptoPositionType | null
  wallets: Array<{
    id: string
    name: string
    displayValue: string
  }>
}

interface EntityNetworkGroup {
  entity: Pick<Entity, "id" | "name"> & {
    origin?: EntityOrigin
    icon_url?: string | null
  }
  totalValue: number
  assets: NetworkAssetSummary[]
}

type ViewMode = "wallets" | "network"

const getWalletAddresses = (
  wallet: CryptoCurrencyWallet | null | undefined,
): string[] => {
  return (wallet?.addresses ?? []).filter(Boolean)
}

const getPrimaryWalletAddress = (
  wallet: CryptoCurrencyWallet | null | undefined,
): string | null => {
  const addresses = getWalletAddresses(wallet)
  return addresses.length > 0 ? addresses[0] : null
}

const getPrimaryWalletDisplayValue = (
  wallet: CryptoCurrencyWallet | null | undefined,
): string | null => {
  return wallet?.hd_wallet?.xpub ?? getPrimaryWalletAddress(wallet)
}

const getWalletIdentifier = (wallet: CryptoCurrencyWallet): string => {
  return (
    wallet.id ??
    wallet.hd_wallet?.xpub ??
    getPrimaryWalletAddress(wallet) ??
    `wallet-${Math.random().toString(36).slice(2)}`
  )
}

const isWalletlessEntry = (wallet: CryptoCurrencyWallet): boolean => {
  return (
    !wallet.id &&
    getWalletAddresses(wallet).length === 0 &&
    !wallet.hd_wallet?.xpub
  )
}

const hasExchangeRateEntry = (
  exchangeRates: ExchangeRates | null | undefined,
  targetCurrency: string,
  key: string | null | undefined,
): boolean => {
  if (!exchangeRates || !key) {
    return false
  }

  const normalizedTarget = targetCurrency.toUpperCase()
  const targetRates =
    exchangeRates[targetCurrency] ?? exchangeRates[normalizedTarget]
  if (!targetRates) {
    return false
  }

  const variants = [key, key.toUpperCase(), key.toLowerCase()]
  return variants.some(variant => targetRates[variant] != null)
}

const hasSymbolConversion = (
  symbol: string | null | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates | null | undefined,
) => {
  if (!symbol) return false
  return hasExchangeRateEntry(exchangeRates, targetCurrency, symbol)
}

const canConvertMarketValue = (
  currency: string | null | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates | null | undefined,
) => {
  if (!currency) return false
  if (currency === targetCurrency) return true
  return hasExchangeRateEntry(exchangeRates, targetCurrency, currency)
}

interface WalletOwnershipBadgeProps {
  wallets: NetworkAssetSummary["wallets"]
  label: string
  countLabel: string
}

function WalletOwnershipBadge({
  wallets,
  label,
  countLabel,
}: WalletOwnershipBadgeProps) {
  const [open, setOpen] = useState(false)
  const closeTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const clearCloseTimeout = useCallback(() => {
    if (closeTimeoutRef.current) {
      clearTimeout(closeTimeoutRef.current)
      closeTimeoutRef.current = null
    }
  }, [])

  const handleOpenChange = useCallback(
    (nextOpen: boolean) => {
      setOpen(nextOpen)
      if (!nextOpen) {
        clearCloseTimeout()
      }
    },
    [clearCloseTimeout],
  )

  const handlePointerEnter = useCallback(() => {
    clearCloseTimeout()
    setOpen(true)
  }, [clearCloseTimeout])

  const handlePointerLeave = useCallback(() => {
    clearCloseTimeout()
    closeTimeoutRef.current = setTimeout(() => setOpen(false), 120)
  }, [clearCloseTimeout])

  useEffect(() => {
    return () => {
      clearCloseTimeout()
    }
  }, [clearCloseTimeout])

  if (wallets.length === 0) {
    return null
  }

  const walletCount = wallets.length

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <button
          type="button"
          onMouseEnter={handlePointerEnter}
          onMouseLeave={handlePointerLeave}
          className="inline-flex items-center gap-1 rounded-full border border-border bg-muted/60 px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
          aria-label={`${label} · ${walletCount} ${countLabel}`}
        >
          <Wallet className="h-3 w-3" />
          {walletCount}
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        sideOffset={8}
        className="w-64 space-y-3 p-3"
        onMouseEnter={handlePointerEnter}
        onMouseLeave={handlePointerLeave}
      >
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        <ul className="space-y-2">
          {wallets.map(wallet => (
            <li key={wallet.id} className="flex flex-col gap-1">
              <span className="text-sm font-medium text-foreground">
                {wallet.name}
              </span>
              {wallet.displayValue && (
                <span className="text-xs font-mono text-muted-foreground">
                  ...{wallet.displayValue.slice(-6)}
                </span>
              )}
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  )
}

interface WalletActionsMenuProps {
  onEdit: () => void
  onDelete: () => void
  disabled?: boolean
}

function WalletActionsMenu({
  onEdit,
  onDelete,
  disabled,
}: WalletActionsMenuProps) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)

  const handleEdit = useCallback(() => {
    onEdit()
    setOpen(false)
  }, [onEdit])

  const handleDelete = useCallback(() => {
    onDelete()
    setOpen(false)
  }, [onDelete])

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
          disabled={disabled}
          type="button"
        >
          <MoreVertical className="h-4 w-4" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" sideOffset={8} className="w-44 p-2 space-y-1">
        <button
          type="button"
          onClick={handleEdit}
          className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-sm font-medium text-left transition-colors hover:bg-accent hover:text-accent-foreground"
        >
          <Edit3 className="h-3.5 w-3.5" />
          {t.common.edit}
        </button>
        <button
          type="button"
          onClick={handleDelete}
          className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-sm font-medium text-left text-red-600 transition-colors hover:bg-red-50 hover:text-red-700 dark:hover:bg-red-500/10"
        >
          <Trash2 className="h-3.5 w-3.5" />
          {t.common.delete}
        </button>
      </PopoverContent>
    </Popover>
  )
}

export default function CryptoInvestmentPage() {
  const { positionsData, isLoading } = useFinancialData()
  const { settings, exchangeRates, entities, fetchEntities } = useAppContext()

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <ManualPositionsManager asset="crypto">
      <CryptoInvestmentContent
        positionsData={positionsData}
        settings={settings}
        exchangeRates={exchangeRates}
        entities={entities}
        fetchEntities={fetchEntities}
      />
    </ManualPositionsManager>
  )
}

interface CryptoInvestmentContentProps {
  positionsData: ReturnType<typeof useFinancialData>["positionsData"]
  settings: ReturnType<typeof useAppContext>["settings"]
  exchangeRates: ReturnType<typeof useAppContext>["exchangeRates"]
  entities: ReturnType<typeof useAppContext>["entities"]
  fetchEntities: ReturnType<typeof useAppContext>["fetchEntities"]
}

function CryptoInvestmentContent({
  positionsData,
  settings,
  exchangeRates,
  entities,
  fetchEntities,
}: CryptoInvestmentContentProps) {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { refreshEntity } = useFinancialData()
  const {
    drafts,
    isEntryDeleted,
    isDraftDirty,
    isEditMode,
    hasLocalChanges,
    requestCancel,
    editByOriginalId,
    editByLocalId,
    deleteByOriginalId,
    deleteByLocalId,
  } = useManualPositions()

  const cryptoDrafts = drafts as ManualPositionDraft<CryptoCurrencyPosition>[]

  const draftsByOriginalId = useMemo(() => {
    const map = new Map<string, ManualPositionDraft<CryptoCurrencyPosition>>()
    cryptoDrafts.forEach(draft => {
      const id = draft.originalId
      if (!id) return
      if (isEntryDeleted(id)) return
      map.set(id, draft)
    })
    return map
  }, [cryptoDrafts, isEntryDeleted])

  const holdings = useManualHoldingActions(ProductType.CRYPTO)
  // the saved coin as its trades see it: in the currency of its cost
  const holdingDraftOf = (
    assetView: WalletAssetView,
  ): HoldingDraftLike | null => {
    const draft = assetView.originalId
      ? draftsByOriginalId.get(assetView.originalId)
      : undefined
    if (!draft || isDraftDirty(draft)) return null
    const { defaultCurrency } = settings.general
    const currency =
      draft.investment_currency || draft.currency || defaultCurrency
    const identity = cryptoAssetIdentity(draft.crypto_asset)
    return {
      originalId: draft.originalId,
      entityId: draft.entityId,
      entityName: draft.entityName,
      name: draft.name || draft.symbol,
      symbol: draft.symbol,
      contract_address: draft.contract_address,
      provider: identity?.provider,
      providerId: identity?.providerId,
      currency,
      shares: draft.amount,
      market_value: assetView.valueAvailable
        ? tryConvertCurrency(
            assetView.value,
            defaultCurrency,
            currency,
            exchangeRates,
          )
        : null,
      initial_investment: draft.initial_investment,
    }
  }

  const [selectedEntities, setSelectedEntities] = useState<string[]>([])
  const [selectedWalletFilters, setSelectedWalletFilters] = useState<string[]>(
    [],
  )
  const [copiedAddress, setCopiedAddress] = useState<string | null>(null)
  const symbolRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const [highlightedAsset, setHighlightedAsset] = useState<string | null>(null)
  const [viewMode, setViewMode] = useState<ViewMode>("wallets")
  const [showEditDialog, setShowEditDialog] = useState(false)
  const [walletToEdit, setWalletToEdit] = useState<CryptoCurrencyWallet | null>(
    null,
  )
  const [editWalletName, setEditWalletName] = useState("")
  const [isUpdatingWallet, setIsUpdatingWallet] = useState(false)
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [walletToDelete, setWalletToDelete] =
    useState<CryptoCurrencyWallet | null>(null)
  const [isDeletingWallet, setIsDeletingWallet] = useState(false)
  const [editWalletEntityId, setEditWalletEntityId] = useState<string | null>(
    null,
  )
  const [deleteWalletEntityId, setDeleteWalletEntityId] = useState<
    string | null
  >(null)
  const [showConnectConfirm, setShowConnectConfirm] = useState(false)
  const [showAddressesDialog, setShowAddressesDialog] = useState(false)
  const [addressesDialogWalletId, setAddressesDialogWalletId] = useState<
    string | null
  >(null)
  const [addressesDialogWalletName, setAddressesDialogWalletName] = useState("")

  useModalBackHandler(showEditDialog, () => setShowEditDialog(false))
  useModalBackHandler(showDeleteConfirm, () => setShowDeleteConfirm(false))
  useModalBackHandler(showConnectConfirm, () => setShowConnectConfirm(false))
  useModalBackHandler(showAddressesDialog, () => setShowAddressesDialog(false))
  const [selectedDerivative, setSelectedDerivative] =
    useState<DerivativeDetail | null>(null)
  useModalBackHandler(!!selectedDerivative, () => setSelectedDerivative(null))
  const registerAssetRef = useCallback(
    (identifier: string, element: HTMLDivElement | null) => {
      if (!identifier) return
      if (element) {
        symbolRefs.current[identifier] = element
      } else {
        delete symbolRefs.current[identifier]
      }
    },
    [],
  )

  const copyTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const [includeDerivatives, setIncludeDerivatives] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      try {
        const raw = localStorage.getItem("cryptoIncludeDerivatives")
        if (raw !== null) return JSON.parse(raw)
      } catch {
        /* ignore */
      }
    }
    return true
  })

  useEffect(() => {
    try {
      localStorage.setItem(
        "cryptoIncludeDerivatives",
        JSON.stringify(includeDerivatives),
      )
    } catch {
      /* ignore */
    }
  }, [includeDerivatives])

  interface CryptoDerivativeEntry {
    derivative: DerivativeDetail
    entityName: string
    entityId: string
  }

  const cryptoDerivatives = useMemo<CryptoDerivativeEntry[]>(() => {
    if (!positionsData?.positions) return []
    const entries: CryptoDerivativeEntry[] = []
    Object.values(positionsData.positions)
      .flat()
      .forEach(entityPosition => {
        const derivProduct = entityPosition.products[ProductType.DERIVATIVE] as
          DerivativePositions | undefined
        if (
          !derivProduct ||
          !("entries" in derivProduct) ||
          derivProduct.entries.length === 0
        )
          return
        derivProduct.entries.forEach((d: DerivativeDetail) => {
          if (d.underlying_asset === ProductType.CRYPTO) {
            entries.push({
              derivative: d,
              entityName: entityPosition.entity?.name || "",
              entityId: entityPosition.entity?.id || "",
            })
          }
        })
      })
    return entries
  }, [positionsData])

  const walletGroups = useMemo<EntityWalletGroup[]>(() => {
    if (!positionsData?.positions) {
      return []
    }

    const rates = (exchangeRates ?? {}) as ExchangeRates
    const defaultCurrency = settings.general.defaultCurrency
    const hideUnknownTokens =
      settings.assets?.crypto?.hideUnknownTokens ?? false

    return Object.values(positionsData.positions)
      .flat()
      .reduce<EntityWalletGroup[]>((acc, entityPosition) => {
        const entityId = entityPosition.entity?.id
        const entityName = entityPosition.entity?.name

        if (!entityId || !entityName) {
          return acc
        }

        const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
        if (
          !cryptoProduct ||
          !("entries" in cryptoProduct) ||
          !Array.isArray(cryptoProduct.entries) ||
          cryptoProduct.entries.length === 0
        ) {
          return acc
        }

        const entityData = entities?.find(e => e.id === entityId)
        const entityType = entityData?.type
        const entityOrigin = entityData?.origin
        const entityIconUrl = entityData?.icon_url
        const isCryptoWalletEntity = entityType === "CRYPTO_WALLET"
        const nativeEntityIconPath = `entities/${entityId}.png`

        const accountId = entityPosition.entity_account_id ?? null
        const accountInfo = entityData?.accounts?.find(a => a.id === accountId)
        const accountName = accountInfo?.name ?? null

        const wallets = (cryptoProduct.entries as CryptoCurrencyWallet[])
          .map(wallet => {
            const walletIdentifier = getWalletIdentifier(wallet)
            const assets = getWalletAssets(wallet, { hideUnknownTokens })

            const assetViews = assets
              .map((asset): WalletAssetView | null => {
                if (asset.id && isEntryDeleted(asset.id)) {
                  return null
                }

                const draftOverride = asset.id
                  ? draftsByOriginalId.get(asset.id)
                  : undefined
                const effectiveAsset = (draftOverride ?? asset) as
                  | CryptoCurrencyPosition
                  | ManualPositionDraft<CryptoCurrencyPosition>

                const symbol =
                  effectiveAsset.symbol?.toUpperCase() ||
                  effectiveAsset.crypto_asset?.symbol?.toUpperCase() ||
                  ""
                const displayName =
                  effectiveAsset.crypto_asset?.name ||
                  effectiveAsset.name ||
                  symbol
                const hasAssetDetails = Boolean(effectiveAsset.crypto_asset)
                // DeFi/Zerion positions are value-passthrough: the backend
                // intentionally skips CoinGecko/registry enrichment for them,
                // so they carry a market_value but no crypto_asset. Gate the
                // value fields on hasValue (not hasAssetDetails) so those
                // positions still display and count toward totals; icon/name
                // still degrade on hasAssetDetails alone.
                const hasValue =
                  hasAssetDetails || effectiveAsset.market_value != null
                const rateKey = getCryptoRateKey(
                  effectiveAsset as CryptoCurrencyPosition,
                )
                const value = hasValue
                  ? calculateCryptoAssetValue(
                      effectiveAsset as CryptoCurrencyPosition,
                      defaultCurrency,
                      rates,
                    )
                  : 0
                const initialInvestment = hasValue
                  ? calculateCryptoAssetInitialInvestment(
                      effectiveAsset as CryptoCurrencyPosition,
                      defaultCurrency,
                      rates,
                    )
                  : 0
                const hasSymbolRate =
                  hasAssetDetails &&
                  hasSymbolConversion(rateKey, defaultCurrency, rates)
                const marketCurrency =
                  effectiveAsset.currency ||
                  effectiveAsset.investment_currency ||
                  null
                const hasMarketValue =
                  hasValue && effectiveAsset.market_value != null
                const marketValueConvertible =
                  hasValue && hasMarketValue
                    ? canConvertMarketValue(
                        marketCurrency,
                        defaultCurrency,
                        rates,
                      )
                    : false
                const valueAvailable =
                  hasValue && (hasSymbolRate || marketValueConvertible)
                const roi =
                  initialInvestment > 0
                    ? ((value - initialInvestment) / initialInvestment) * 100
                    : null
                const isDefi =
                  classifyCryptoPositionKind(
                    effectiveAsset as CryptoCurrencyPosition,
                  ) === "defi"
                const isToken =
                  (effectiveAsset.type ?? CryptoCurrencyType.NATIVE) ===
                    CryptoCurrencyType.TOKEN ||
                  Boolean(effectiveAsset.contract_address)
                const iconUrl =
                  isDefi || isToken
                    ? (effectiveAsset.crypto_asset?.icon_urls?.[0] ??
                      effectiveAsset.icon_url ??
                      null)
                    : isCryptoWalletEntity && entityOrigin === "NATIVE"
                      ? (effectiveAsset.crypto_asset?.icon_urls?.[0] ??
                        effectiveAsset.icon_url ??
                        nativeEntityIconPath)
                      : (effectiveAsset.crypto_asset?.icon_urls?.[0] ??
                        effectiveAsset.icon_url ??
                        null)

                const normalizedSymbol =
                  symbol ||
                  effectiveAsset.crypto_asset?.symbol?.toUpperCase() ||
                  effectiveAsset.name?.toUpperCase() ||
                  effectiveAsset.id
                const contractAddress = effectiveAsset.contract_address
                  ? effectiveAsset.contract_address.toLowerCase()
                  : null
                const normalizedChain =
                  normalizeCryptoChain(effectiveAsset.chain) ?? "nochain"
                const tokenKey =
                  contractAddress ??
                  effectiveAsset.crypto_asset?.id?.toLowerCase() ??
                  (normalizedSymbol?.toLowerCase() || effectiveAsset.id)

                if (isToken && !tokenKey) {
                  return null
                }

                const groupingKey = isDefi
                  ? `defi:${normalizedChain}:${effectiveAsset.protocol ?? "unknown"}:${
                      effectiveAsset.position_type ?? "OTHER"
                    }:${tokenKey ?? normalizedSymbol ?? effectiveAsset.id ?? asset.id}`
                  : isToken
                    ? `token:${normalizedChain}:${tokenKey}`
                    : normalizedSymbol
                      ? `native:${normalizedChain}:${normalizedSymbol}`
                      : `native:${normalizedChain}:${walletIdentifier}:${effectiveAsset.id ?? asset.id}`

                return {
                  asset: effectiveAsset as CryptoCurrencyPosition,
                  symbol,
                  displayName,
                  value,
                  valueAvailable,
                  initialInvestment,
                  roi,
                  amount: effectiveAsset.amount ?? 0,
                  currentPrice: calculateCryptoValue(
                    1,
                    rateKey ?? symbol,
                    defaultCurrency,
                    rates,
                  ),
                  isToken,
                  isDefi,
                  protocol: effectiveAsset.protocol ?? null,
                  chain: effectiveAsset.chain ?? null,
                  positionType: effectiveAsset.position_type ?? null,
                  iconUrl,
                  hasAssetDetails,
                  groupingKey,
                  isManual: effectiveAsset.source === DataSource.MANUAL,
                  originalId: asset.id,
                }
              })
              .filter((view): view is WalletAssetView => view !== null)

            const sortedAssetViews = [...assetViews].sort((a, b) => {
              if (a.valueAvailable !== b.valueAvailable) {
                return a.valueAvailable ? -1 : 1
              }
              return b.value - a.value
            })

            const nativeAssets = sortedAssetViews.filter(
              view => !view.isDefi && !view.isToken,
            )
            const tokenAssets = sortedAssetViews.filter(
              view => !view.isDefi && view.isToken,
            )
            const defiAssets = sortedAssetViews.filter(view => view.isDefi)

            const totalValue = sortedAssetViews.reduce(
              (sum, view) => sum + view.value,
              0,
            )
            const totalInitialInvestment = sortedAssetViews.reduce(
              (sum, view) => sum + view.initialInvestment,
              0,
            )

            return {
              wallet,
              assets: sortedAssetViews,
              nativeAssets,
              tokenAssets,
              defiAssets,
              totalValue,
              totalInitialInvestment,
              accountId,
              accountName,
            }
          })
          .sort((a, b) => b.totalValue - a.totalValue)

        const existingGroup = acc.find(g => g.entity.id === entityId)
        if (existingGroup) {
          existingGroup.wallets.push(...wallets)
          existingGroup.wallets.sort((a, b) => b.totalValue - a.totalValue)
          const addedValue = wallets.reduce((s, w) => s + w.totalValue, 0)
          const addedInvestment = wallets.reduce(
            (s, w) => s + w.totalInitialInvestment,
            0,
          )
          existingGroup.totalValue += addedValue
          existingGroup.totalInitialInvestment += addedInvestment
        } else {
          const entityTotalValue = wallets.reduce(
            (sum, wallet) => sum + wallet.totalValue,
            0,
          )
          const entityTotalInitialInvestment = wallets.reduce(
            (sum, wallet) => sum + wallet.totalInitialInvestment,
            0,
          )

          acc.push({
            entity: {
              id: entityId,
              name: entityName,
              type: entityType,
              origin: entityOrigin,
              icon_url: entityIconUrl,
            },
            wallets,
            totalValue: entityTotalValue,
            totalInitialInvestment: entityTotalInitialInvestment,
          })
        }

        return acc
      }, [])
  }, [
    positionsData,
    exchangeRates,
    settings.general.defaultCurrency,
    settings.assets?.crypto?.hideUnknownTokens,
    entities,
    draftsByOriginalId,
    isEntryDeleted,
  ])

  const walletGroupsWithDrafts = useMemo<EntityWalletGroup[]>(() => {
    const result: EntityWalletGroup[] = walletGroups.map(group => ({
      ...group,
      wallets: [...group.wallets],
    }))
    const defaultCurrency = settings.general.defaultCurrency
    const rates = (exchangeRates ?? {}) as ExchangeRates

    const draftsByEntity = new Map<
      string,
      ManualPositionDraft<CryptoCurrencyPosition>[]
    >()

    cryptoDrafts.forEach(draft => {
      if (isEntryDeleted(draft.originalId ?? "")) return
      const entityId = draft.entityId
      if (!entityId) return
      if (!draftsByEntity.has(entityId)) {
        draftsByEntity.set(entityId, [])
      }
      draftsByEntity.get(entityId)!.push(draft)
    })

    draftsByEntity.forEach((entityDrafts, entityId) => {
      const existingGroup = result.find(g => g.entity.id === entityId)

      const draftAssets: WalletAssetView[] = entityDrafts
        .filter(draft => !draft.originalId)
        .map(draft => {
          const symbol = draft.symbol?.toUpperCase() || ""
          const displayName = draft.name || symbol
          const hasAssetDetails = Boolean(draft.crypto_asset)
          const isDefi =
            classifyCryptoPositionKind(
              draft as unknown as CryptoCurrencyPosition,
            ) === "defi"
          const isToken =
            (draft.type ?? CryptoCurrencyType.NATIVE) ===
              CryptoCurrencyType.TOKEN || Boolean(draft.contract_address)
          const rateKey = getCryptoRateKey(
            draft as unknown as CryptoCurrencyPosition,
          )
          const normalizedChain = normalizeCryptoChain(draft.chain) ?? "nochain"
          const groupingKey = isDefi
            ? `defi:${normalizedChain}:${draft.protocol ?? "unknown"}:${draft.position_type ?? "OTHER"}:${
                draft.contract_address?.toLowerCase() || symbol || draft.localId
              }`
            : isToken
              ? `token:${normalizedChain}:${draft.contract_address?.toLowerCase() || draft.localId}`
              : `native:${normalizedChain}:${symbol || draft.localId}`

          let value = 0
          let valueAvailable = false

          // DeFi/Zerion drafts are value-passthrough (market_value set, no
          // crypto_asset) and a BORROWED position's market_value is
          // negative — flow it through as-is rather than requiring > 0, so
          // it isn't clamped to 0 / "Not available".
          if (draft.market_value != null) {
            const draftCurrency = draft.currency || defaultCurrency
            if (draftCurrency === defaultCurrency) {
              value = draft.market_value
            } else {
              value = convertCurrency(
                draft.market_value,
                draftCurrency,
                defaultCurrency,
                rates,
              )
            }
            valueAvailable = true
          } else if (hasAssetDetails && symbol) {
            value = calculateCryptoAssetValue(
              draft as unknown as CryptoCurrencyPosition,
              defaultCurrency,
              rates,
            )
            valueAvailable = value > 0
          }

          const initialInvestment = calculateCryptoAssetInitialInvestment(
            draft as unknown as CryptoCurrencyPosition,
            defaultCurrency,
            rates,
          )

          const roi =
            initialInvestment > 0 && value > 0
              ? ((value - initialInvestment) / initialInvestment) * 100
              : null

          return {
            asset: draft as unknown as CryptoCurrencyPosition,
            symbol,
            displayName,
            value,
            valueAvailable,
            initialInvestment,
            roi,
            amount: draft.amount ?? 0,
            currentPrice: calculateCryptoValue(
              1,
              rateKey ?? symbol,
              defaultCurrency,
              rates,
            ),
            isToken,
            isDefi,
            protocol: draft.protocol ?? null,
            chain: draft.chain ?? null,
            positionType: draft.position_type ?? null,
            iconUrl: draft.crypto_asset?.icon_urls?.[0] ?? null,
            hasAssetDetails,
            groupingKey,
            isManual: true,
            originalId: draft.originalId,
            localId: draft.localId,
          }
        })

      if (draftAssets.length === 0) return

      const totalValue = draftAssets.reduce((sum, a) => sum + a.value, 0)
      const totalInitialInvestment = draftAssets.reduce(
        (sum, a) => sum + a.initialInvestment,
        0,
      )

      if (existingGroup) {
        const walletWithDrafts: WalletWithComputed = {
          wallet: { name: null, assets: [], hd_wallet: null },
          assets: draftAssets,
          nativeAssets: draftAssets.filter(a => !a.isDefi && !a.isToken),
          tokenAssets: draftAssets.filter(a => !a.isDefi && a.isToken),
          defiAssets: draftAssets.filter(a => a.isDefi),
          totalValue,
          totalInitialInvestment,
        }
        existingGroup.wallets.push(walletWithDrafts)
        existingGroup.totalValue += totalValue
        existingGroup.totalInitialInvestment += totalInitialInvestment
      } else {
        const entityData = entities?.find(e => e.id === entityId)
        const draftEntity = entityDrafts[0]
        const draftAny = draftEntity as any
        const entityName =
          entityData?.name ||
          draftEntity.entityName ||
          draftEntity.newEntityName ||
          "New Entity"
        const entityIconUrl =
          entityData?.icon_url || draftAny._new_entity_icon_url || null
        const entityType =
          entityData?.type || draftAny._entity_type || "CRYPTO_WALLET"
        const entityOrigin = entityData?.origin ?? ("MANUAL" as EntityOrigin)

        const newGroup: EntityWalletGroup = {
          entity: {
            id: entityId,
            name: entityName,
            type: entityType,
            origin: entityOrigin,
            icon_url: entityIconUrl,
          },
          wallets: [
            {
              wallet: { name: null, assets: [], hd_wallet: null },
              assets: draftAssets,
              nativeAssets: draftAssets.filter(a => !a.isDefi && !a.isToken),
              tokenAssets: draftAssets.filter(a => !a.isDefi && a.isToken),
              defiAssets: draftAssets.filter(a => a.isDefi),
              totalValue,
              totalInitialInvestment,
            },
          ],
          totalValue,
          totalInitialInvestment,
        }
        result.push(newGroup)
      }
    })

    return result
  }, [
    walletGroups,
    cryptoDrafts,
    entities,
    isEntryDeleted,
    settings.general.defaultCurrency,
    exchangeRates,
  ])

  const filteredEntities = useMemo(() => {
    const unique = new Set<string>()
    walletGroupsWithDrafts.forEach(group => unique.add(group.entity.id))
    return entities?.filter(e => unique.has(e.id)) ?? []
  }, [walletGroupsWithDrafts, entities])

  const cryptoEntityImageOverride = useCallback(
    (entity: Entity) => {
      if (
        entity.origin === EntityOrigin.NATIVE &&
        entity.type === EntityType.CRYPTO_WALLET
      ) {
        return `entities/${entity.id}.png`
      }
      if (entity.origin !== EntityOrigin.MANUAL) return undefined
      const nativeMatch = entities?.find(
        e =>
          e.id !== entity.id &&
          e.origin === EntityOrigin.NATIVE &&
          e.type === EntityType.CRYPTO_WALLET &&
          e.name.toLowerCase() === entity.name.toLowerCase(),
      )
      if (nativeMatch) return `entities/${nativeMatch.id}.png`
      return undefined
    },
    [entities],
  )

  const entityFilteredWalletGroups = useMemo<EntityWalletGroup[]>(() => {
    const groups =
      selectedEntities.length === 0
        ? walletGroupsWithDrafts
        : walletGroupsWithDrafts.filter(group =>
            selectedEntities.includes(group.entity.id),
          )
    return [...groups].sort((a, b) => b.totalValue - a.totalValue)
  }, [walletGroupsWithDrafts, selectedEntities])

  const walletFilterOptions = useMemo<MultiSelectOption[]>(() => {
    return entityFilteredWalletGroups.flatMap(group =>
      group.wallets
        .filter(walletGroup => !isWalletlessEntry(walletGroup.wallet))
        .map(walletGroup => {
          const wallet = walletGroup.wallet
          const walletDisplayValue = getPrimaryWalletDisplayValue(wallet)
          const walletName =
            wallet.name ?? walletDisplayValue ?? group.entity.name
          return {
            value: getWalletIdentifier(wallet),
            label: `${group.entity.name} - ${walletName}`,
          }
        }),
    )
  }, [entityFilteredWalletGroups])

  const filteredCryptoWallets = useMemo<EntityWalletGroup[]>(() => {
    if (selectedWalletFilters.length === 0) {
      return entityFilteredWalletGroups
    }

    const selected = new Set(selectedWalletFilters)

    return entityFilteredWalletGroups
      .map(group => {
        const filteredWallets = group.wallets.filter(walletGroup =>
          selected.has(getWalletIdentifier(walletGroup.wallet)),
        )

        if (filteredWallets.length === 0) {
          return null
        }

        const totalValue = filteredWallets.reduce(
          (sum, wallet) => sum + wallet.totalValue,
          0,
        )
        const totalInitialInvestment = filteredWallets.reduce(
          (sum, wallet) => sum + wallet.totalInitialInvestment,
          0,
        )

        return {
          entity: group.entity,
          wallets: filteredWallets,
          totalValue,
          totalInitialInvestment,
        }
      })
      .filter((group): group is EntityWalletGroup => group !== null)
      .sort((a, b) => b.totalValue - a.totalValue)
  }, [entityFilteredWalletGroups, selectedWalletFilters])

  const { selectedPersistedWalletIds, hasUnsupportedWalletScope } =
    useMemo(() => {
      const walletIdsByIdentifier = new Map<string, string>()
      entityFilteredWalletGroups.forEach(group => {
        group.wallets.forEach(({ wallet }) => {
          if (!wallet.id) return
          walletIdsByIdentifier.set(getWalletIdentifier(wallet), wallet.id)
        })
      })

      const walletIds = selectedWalletFilters.flatMap(identifier => {
        const walletId = walletIdsByIdentifier.get(identifier)
        return walletId ? [walletId] : []
      })

      return {
        selectedPersistedWalletIds: [...new Set(walletIds)],
        hasUnsupportedWalletScope:
          walletIds.length !== selectedWalletFilters.length,
      }
    }, [entityFilteredWalletGroups, selectedWalletFilters])

  const gainsQuery = useMemo<GainsTimelineQuery | null>(() => {
    if (hasUnsupportedWalletScope) return null

    return {
      assets: [
        {
          product_type: ProductType.CRYPTO,
          wallet_ids:
            selectedWalletFilters.length > 0
              ? selectedPersistedWalletIds
              : undefined,
        },
      ],
      base_currency: settings.general.defaultCurrency,
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
      calculation_mode: "SNAPSHOTS",
    }
  }, [
    hasUnsupportedWalletScope,
    selectedEntities,
    selectedPersistedWalletIds,
    selectedWalletFilters.length,
    settings.general.defaultCurrency,
  ])

  const filteredDerivativeEntityIds = useMemo(() => {
    return new Set(filteredCryptoWallets.map(g => g.entity.id))
  }, [filteredCryptoWallets])

  const derivativesTotalValue = useMemo(() => {
    if (!includeDerivatives) return 0
    const rates = (exchangeRates ?? {}) as ExchangeRates
    const targetCurrency = settings.general.defaultCurrency
    return cryptoDerivatives
      .filter(entry => filteredDerivativeEntityIds.has(entry.entityId))
      .reduce((sum, entry) => {
        const mv = entry.derivative.market_value || 0
        const currency = normalizeDerivativeCurrency(entry.derivative.currency)
        return sum + convertCurrency(mv, currency, targetCurrency, rates)
      }, 0)
  }, [
    cryptoDerivatives,
    includeDerivatives,
    exchangeRates,
    settings.general.defaultCurrency,
    filteredDerivativeEntityIds,
  ])

  const derivativeValueByEntity = useMemo(() => {
    const map = new Map<string, number>()
    if (!includeDerivatives) return map
    const rates = (exchangeRates ?? {}) as ExchangeRates
    const targetCurrency = settings.general.defaultCurrency
    cryptoDerivatives.forEach(({ derivative, entityId }) => {
      const mv = derivative.market_value || 0
      const currency = normalizeDerivativeCurrency(derivative.currency)
      const converted = convertCurrency(mv, currency, targetCurrency, rates)
      map.set(entityId, (map.get(entityId) || 0) + converted)
    })
    return map
  }, [
    cryptoDerivatives,
    includeDerivatives,
    exchangeRates,
    settings.general.defaultCurrency,
  ])

  useEffect(() => {
    setSelectedWalletFilters(prevFilters => {
      if (prevFilters.length === 0) {
        return prevFilters
      }

      const availableWalletIds = new Set(
        entityFilteredWalletGroups.flatMap(group =>
          group.wallets.map(walletGroup =>
            getWalletIdentifier(walletGroup.wallet),
          ),
        ),
      )

      const nextFilters = prevFilters.filter(id => availableWalletIds.has(id))

      return nextFilters.length === prevFilters.length
        ? prevFilters
        : nextFilters
    })
  }, [entityFilteredWalletGroups])

  const networkGroups = useMemo<EntityNetworkGroup[]>(() => {
    return filteredCryptoWallets.map(entityGroup => {
      const assetMap = new Map<
        string,
        {
          groupingKey: string
          displayName: string
          symbol: string
          iconUrl: string | null
          totalValue: number
          valueAvailable: boolean
          totalInitialInvestment: number
          totalAmount: number
          currentPrice: number
          isDefi: boolean
          protocol: string | null
          chain: string | null
          positionType: CryptoPositionType | null
          wallets: Map<
            string,
            {
              id: string
              name: string
              displayValue: string
            }
          >
        }
      >()
      entityGroup.wallets.forEach(walletGroup => {
        const walletAddress = getPrimaryWalletDisplayValue(walletGroup.wallet)
        const walletName =
          walletGroup.wallet.name ?? walletAddress ?? entityGroup.entity.name
        const walletId = getWalletIdentifier(walletGroup.wallet)
        const walletKey = walletAddress ? walletAddress.toLowerCase() : walletId

        walletGroup.assets.forEach(assetView => {
          const assetKey = assetView.groupingKey
          const existing = assetMap.get(assetKey)
          if (existing) {
            existing.totalValue += assetView.value
            existing.totalInitialInvestment += assetView.initialInvestment
            existing.totalAmount += assetView.amount
            existing.valueAvailable =
              existing.valueAvailable || assetView.valueAvailable
            if (walletAddress) {
              existing.wallets.set(walletKey, {
                id: walletId,
                name: walletName,
                displayValue: walletAddress,
              })
            }
          } else {
            const wallets = new Map<
              string,
              {
                id: string
                name: string
                displayValue: string
              }
            >()
            if (walletAddress) {
              wallets.set(walletKey, {
                id: walletId,
                name: walletName,
                displayValue: walletAddress,
              })
            }
            assetMap.set(assetKey, {
              groupingKey: assetKey,
              displayName: assetView.displayName,
              symbol: assetView.symbol || assetView.displayName || assetKey,
              iconUrl: assetView.iconUrl,
              totalValue: assetView.value,
              valueAvailable: assetView.valueAvailable,
              totalInitialInvestment: assetView.initialInvestment,
              totalAmount: assetView.amount,
              currentPrice: assetView.currentPrice,
              isDefi: assetView.isDefi,
              protocol: assetView.protocol,
              chain: assetView.chain,
              positionType: assetView.positionType,
              wallets,
            })
          }
        })
      })

      const assets: NetworkAssetSummary[] = Array.from(assetMap.values())
        .map(entry => {
          const wallets = Array.from(entry.wallets.values())
          const roi =
            entry.valueAvailable && entry.totalInitialInvestment > 0
              ? ((entry.totalValue - entry.totalInitialInvestment) /
                  entry.totalInitialInvestment) *
                100
              : null

          return {
            key: `${entityGroup.entity.id}-${entry.groupingKey}`,
            groupingKey: entry.groupingKey,
            displayName: entry.displayName,
            symbol: entry.symbol,
            iconUrl: entry.iconUrl,
            totalValue: entry.totalValue,
            valueAvailable: entry.valueAvailable,
            totalInitialInvestment: entry.totalInitialInvestment,
            roi,
            totalAmount: entry.totalAmount,
            currentPrice: entry.currentPrice,
            isDefi: entry.isDefi,
            protocol: entry.protocol,
            chain: entry.chain,
            positionType: entry.positionType,
            wallets,
          }
        })
        .sort((a, b) => b.totalValue - a.totalValue)

      return {
        entity: entityGroup.entity,
        totalValue: entityGroup.totalValue,
        assets,
      }
    })
  }, [filteredCryptoWallets])

  const totalFilteredWallets = useMemo(
    () =>
      filteredCryptoWallets.reduce(
        (sum, group) =>
          sum +
          group.wallets.filter(
            walletGroup => !isWalletlessEntry(walletGroup.wallet),
          ).length,
        0,
      ),
    [filteredCryptoWallets],
  )

  const allAssets = useMemo(() => {
    return filteredCryptoWallets.flatMap(group =>
      group.wallets.flatMap(wallet => wallet.assets),
    )
  }, [filteredCryptoWallets])

  const totalValue = useMemo(
    () =>
      filteredCryptoWallets.reduce((sum, group) => sum + group.totalValue, 0) +
      derivativesTotalValue,
    [filteredCryptoWallets, derivativesTotalValue],
  )

  const totalGain = useMemo(() => {
    let investedValue = 0
    let currentValue = 0
    allAssets.forEach(asset => {
      if (asset.initialInvestment > 0) {
        investedValue += asset.initialInvestment
        currentValue += asset.value
      }
    })
    if (investedValue === 0) return null
    return currentValue - investedValue
  }, [allAssets])

  const { activesValue, passivesValue } = useMemo(() => {
    let actives = 0
    let passives = 0
    const defaultCurrency = settings.general.defaultCurrency
    const rates = (exchangeRates ?? {}) as ExchangeRates
    allAssets.forEach(asset => {
      if (asset.value >= 0) actives += asset.value
      else passives += asset.value
    })
    if (includeDerivatives) {
      cryptoDerivatives
        .filter(entry => filteredDerivativeEntityIds.has(entry.entityId))
        .forEach(({ derivative }) => {
          const mv = derivative.market_value || 0
          const currency = normalizeDerivativeCurrency(derivative.currency)
          const converted = convertCurrency(
            mv,
            currency,
            defaultCurrency,
            rates,
          )
          if (converted >= 0) actives += converted
          else passives += converted
        })
    }
    return { activesValue: actives, passivesValue: passives }
  }, [
    allAssets,
    cryptoDerivatives,
    includeDerivatives,
    exchangeRates,
    settings.general.defaultCurrency,
    filteredDerivativeEntityIds,
  ])

  const hasNegativePositions = passivesValue < 0

  const totalCryptoAssets = useMemo(() => {
    const uniqueIdentifiers = new Set<string>()
    filteredCryptoWallets.forEach(group =>
      group.wallets.forEach(wallet =>
        wallet.assets.forEach(asset => {
          uniqueIdentifiers.add(asset.groupingKey)
        }),
      ),
    )
    return uniqueIdentifiers.size
  }, [filteredCryptoWallets])

  const chartPositions = useMemo(
    () =>
      allAssets
        .filter(asset => asset.value > 0)
        .map(asset => ({
          symbol: asset.groupingKey,
          name: asset.displayName,
          currentValue: asset.value,
        })),
    [allAssets],
  )

  const chartLabelMap = useMemo(() => {
    const map = new Map<string, string>()
    chartPositions.forEach(position => {
      if (!map.has(position.symbol)) {
        map.set(position.symbol, position.name ?? position.symbol)
      }
    })
    return map
  }, [chartPositions])

  const chartData = useMemo(() => {
    const distribution = calculateInvestmentDistribution(
      chartPositions,
      "symbol",
    )
    return distribution.map(item => {
      const identifier = item.name
      const label = chartLabelMap.get(identifier) ?? identifier
      return {
        ...item,
        name: label,
        id: identifier,
      }
    })
  }, [chartPositions, chartLabelMap])

  const chartColorMap = useMemo(() => {
    const colorMap = new Map<string, string>()
    chartData.forEach(item => {
      const key = (item as { id?: string }).id ?? item.name
      colorMap.set(key, item.color)
    })
    return colorMap
  }, [chartData])

  const orbitBubbleData = useMemo<OrbitBubbleItem[]>(() => {
    const cryptoIconMap = new Map<string, string>()
    const cardIconMap = new Map<string, string>()
    allAssets.forEach(asset => {
      const key = asset.groupingKey
      const cryptoIcon = asset.asset.crypto_asset?.icon_urls?.[0]
      if (cryptoIcon && !cryptoIconMap.has(key)) {
        cryptoIconMap.set(key, cryptoIcon)
      }
      if (asset.iconUrl && !cardIconMap.has(key)) {
        cardIconMap.set(key, asset.iconUrl)
      }
    })
    return chartData.map(entry => {
      const id = (entry as { id?: string }).id ?? entry.name
      const cryptoIcon = cryptoIconMap.get(id)
      const cardIcon = cardIconMap.get(id)
      return {
        ...entry,
        iconUrl: cryptoIcon ?? cardIcon ?? null,
        fallbackIconUrl:
          cryptoIcon && cardIcon && cryptoIcon !== cardIcon ? cardIcon : null,
      }
    })
  }, [chartData, allAssets])

  const handleCopyAddress = useCallback(
    (address: string) => {
      if (!address) return

      const performCopy = async () => {
        try {
          const ok = await copyToClipboard(address)
          if (!ok) return

          setCopiedAddress(address)
          if (copyTimeoutRef.current) {
            clearTimeout(copyTimeoutRef.current)
          }
          copyTimeoutRef.current = setTimeout(() => {
            setCopiedAddress(prev => (prev === address ? null : prev))
          }, 1500)
        } catch (error) {
          console.warn("Failed to copy wallet address", error)
        }
      }

      void performCopy()
    },
    [setCopiedAddress],
  )

  const handleEditWallet = (wallet: CryptoCurrencyWallet, entityId: string) => {
    setWalletToEdit(wallet)
    setEditWalletName(wallet.name ?? getPrimaryWalletDisplayValue(wallet) ?? "")
    setEditWalletEntityId(entityId)
    setShowEditDialog(true)
  }

  const confirmEditWallet = async () => {
    const trimmedName = editWalletName.trim()
    if (!walletToEdit || !trimmedName || !walletToEdit.id) {
      return
    }

    if (trimmedName === walletToEdit.name) {
      setShowEditDialog(false)
      setWalletToEdit(null)
      setEditWalletName("")
      setEditWalletEntityId(null)
      return
    }

    setIsUpdatingWallet(true)
    try {
      await updateCryptoWallet({
        id: walletToEdit.id,
        name: trimmedName,
      })

      try {
        if (editWalletEntityId) {
          await refreshEntity(editWalletEntityId)
        } else {
          await refreshEntity("crypto")
        }
      } catch (refreshError) {
        console.error(
          "Error refreshing crypto data after wallet update:",
          refreshError,
        )
      }

      setShowEditDialog(false)
      setWalletToEdit(null)
      setEditWalletName("")
      setEditWalletEntityId(null)
    } catch (error) {
      console.error("Error updating wallet:", error)
    } finally {
      setIsUpdatingWallet(false)
    }
  }

  const handleDeleteWallet = (
    wallet: CryptoCurrencyWallet,
    entityId: string,
  ) => {
    if (!wallet.id) {
      console.error("Cannot delete wallet without ID", wallet)
      return
    }
    setWalletToDelete(wallet)
    setShowDeleteConfirm(true)
    setDeleteWalletEntityId(entityId)
  }

  const confirmDeleteWallet = async () => {
    if (!walletToDelete?.id) {
      return
    }

    setIsDeletingWallet(true)
    try {
      await deleteCryptoWallet(walletToDelete.id)
      try {
        if (deleteWalletEntityId) {
          await refreshEntity(deleteWalletEntityId)
        } else {
          await refreshEntity("crypto")
        }
        await fetchEntities()
      } catch (refreshError) {
        console.error(
          "Error refreshing crypto data after wallet deletion:",
          refreshError,
        )
      }

      setShowDeleteConfirm(false)
      setWalletToDelete(null)
      setDeleteWalletEntityId(null)
    } catch (error) {
      console.error("Error deleting wallet:", error)
    } finally {
      setIsDeletingWallet(false)
    }
  }

  const handleViewAllTokens = useCallback((wallet: CryptoCurrencyWallet) => {
    setSelectedWalletFilters([getWalletIdentifier(wallet)])
    setViewMode("network")
  }, [])

  useEffect(() => {
    return () => {
      if (copyTimeoutRef.current) {
        clearTimeout(copyTimeoutRef.current)
      }
    }
  }, [])

  const noResults = filteredCryptoWallets.length === 0
  const hasActiveFilters =
    selectedEntities.length > 0 || selectedWalletFilters.length > 0
  const cryptoWalletsLabel =
    t.entities?.cryptoWallets ?? t.walletManagement.wallets
  const noResultsTitle = hasActiveFilters
    ? t.investments.noPositionsFound.replace(
        "{type}",
        cryptoWalletsLabel.toLowerCase(),
      )
    : t.investments.noInvestmentsRegistered

  const walletView = (
    <motion.div
      key={`wallets-${filteredCryptoWallets.length}-${totalFilteredWallets}`}
      variants={fadeListContainer}
      initial="hidden"
      animate="show"
      className="space-y-8"
    >
      {filteredCryptoWallets.map(entityGroup => (
        <motion.section
          key={entityGroup.entity.id}
          variants={fadeListItem}
          className="space-y-4"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              {(entityGroup.entity.origin === "NATIVE" ||
                entityGroup.entity.icon_url) && (
                <div
                  className={`w-10 h-10 flex-shrink-0 overflow-hidden ${
                    entityGroup.entity.origin === "MANUAL"
                      ? "rounded-full"
                      : "rounded-md"
                  }`}
                >
                  <img
                    src={
                      entityGroup.entity.origin !== "NATIVE" &&
                      entityGroup.entity.icon_url
                        ? entityGroup.entity.icon_url
                        : `entities/${entityGroup.entity.id}.png`
                    }
                    alt={entityGroup.entity.name}
                    className={`h-full w-full ${
                      entityGroup.entity.origin === "MANUAL"
                        ? "object-cover"
                        : "object-contain"
                    } pointer-events-none select-none`}
                    draggable={false}
                    style={{ WebkitUserSelect: "none" }}
                    onError={event => {
                      event.currentTarget.style.display = "none"
                    }}
                  />
                </div>
              )}
              <div>
                <h3 className="text-xl font-semibold">
                  {entityGroup.entity.name}
                </h3>
                {(() => {
                  const walletCount = entityGroup.wallets.filter(
                    walletGroup => !isWalletlessEntry(walletGroup.wallet),
                  ).length
                  const accountIdSet = new Set(
                    entityGroup.wallets.map(w => w.accountId).filter(Boolean),
                  )
                  const accountCount = accountIdSet.size
                  if (walletCount === 0 && accountCount <= 1) return null
                  return (
                    <p className="text-sm text-gray-600 dark:text-gray-400">
                      {walletCount > 0 && (
                        <>
                          {walletCount}{" "}
                          {walletCount !== 1
                            ? t.walletManagement.wallets
                            : t.walletManagement.wallet}
                        </>
                      )}
                      {walletCount > 0 && accountCount > 1 && " · "}
                      {accountCount > 1 && (
                        <>
                          {accountCount} {t.entities.account}s
                        </>
                      )}
                    </p>
                  )
                })()}
              </div>
            </div>
            <div className="text-right">
              <div className="text-2xl font-bold">
                <Sensitive>
                  <FormattedMarketValue
                    value={formatCurrency(
                      entityGroup.totalValue +
                        (derivativeValueByEntity.get(entityGroup.entity.id) ||
                          0),
                      locale,
                      settings.general.defaultCurrency,
                    )}
                    locale={locale}
                  />
                </Sensitive>
              </div>
              <div className="text-sm text-gray-600 dark:text-gray-400">
                {t.walletManagement.totalValue}
              </div>
            </div>
          </div>
          <div className="grid gap-4 grid-cols-1 md:grid-cols-2 xl:grid-cols-3">
            {entityGroup.wallets
              .filter(walletGroup => !isWalletlessEntry(walletGroup.wallet))
              .map(walletGroup => {
                const {
                  wallet,
                  nativeAssets,
                  tokenAssets,
                  defiAssets,
                  totalValue: walletTotalValue,
                } = walletGroup
                const hasAssets = walletGroup.assets.length > 0
                const walletAddress = getPrimaryWalletAddress(wallet)
                const walletXpub = wallet.hd_wallet?.xpub ?? null
                const walletDisplayValue = walletXpub ?? walletAddress
                const walletAddresses = getWalletAddresses(wallet)
                const extraAddressCount =
                  walletAddresses.length > 1 ? walletAddresses.length - 1 : 0
                const walletName =
                  wallet.name ?? walletDisplayValue ?? entityGroup.entity.name
                const walletKey = getWalletIdentifier(wallet)
                return (
                  <div
                    key={walletKey}
                    className={`flex h-full flex-col gap-4 rounded-lg border p-4 transition-all ${hasAssets ? "bg-white dark:bg-gray-900 hover:shadow-sm" : "border-dashed bg-gray-50 dark:bg-gray-900/50 opacity-75"}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-3 flex-1 min-w-0">
                        <div className="w-8 h-8 flex items-center justify-center flex-shrink-0">
                          <div className="p-1.5 bg-blue-100 dark:bg-blue-900 rounded-lg">
                            <Wallet className="h-5 w-5 text-blue-600 dark:text-blue-400" />
                          </div>
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <h4 className="font-medium truncate">
                              {walletName}
                            </h4>
                            {!hasAssets && (
                              <span className="text-xs bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-400 px-2 py-1 rounded flex-shrink-0">
                                {t.common.noDataAvailable}
                              </span>
                            )}
                          </div>
                          {walletXpub ? (
                            <div className="flex items-center gap-2 group">
                              <p className="text-sm text-gray-600 dark:text-gray-400 font-mono truncate">
                                {walletXpub.slice(0, 12)}...
                                {walletXpub.slice(-6)}
                              </p>
                              <Button
                                variant="ghost"
                                size="sm"
                                className={`p-1 h-6 w-6 opacity-70 hover:opacity-100 transition-all duration-200 flex-shrink-0 ${
                                  copiedAddress === walletXpub
                                    ? "text-green-600 dark:text-green-400"
                                    : "text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                                }`}
                                onClick={() => handleCopyAddress(walletXpub)}
                                title={
                                  copiedAddress === walletXpub
                                    ? t.common.copied
                                    : t.common.copy
                                }
                              >
                                {copiedAddress === walletXpub ? (
                                  <Check className="h-3 w-3" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                              </Button>
                            </div>
                          ) : walletAddress ? (
                            <div className="flex items-center gap-2 group">
                              <p className="text-sm text-gray-600 dark:text-gray-400 font-mono truncate">
                                {walletAddress.slice(0, 8)}...
                                {walletAddress.slice(-6)}
                              </p>
                              {extraAddressCount > 0 && (
                                <Popover>
                                  <PopoverTrigger asChild>
                                    <button
                                      type="button"
                                      className="text-xs rounded-full border border-gray-300 dark:border-gray-600 px-2 py-0.5 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700"
                                    >
                                      +{extraAddressCount}
                                    </button>
                                  </PopoverTrigger>
                                  <PopoverContent
                                    align="start"
                                    sideOffset={8}
                                    className="w-72 space-y-2 p-3"
                                  >
                                    <ul className="space-y-2">
                                      {walletAddresses.map(address => (
                                        <li
                                          key={address}
                                          className="flex items-center justify-between gap-2"
                                        >
                                          <span className="text-xs font-mono text-muted-foreground break-all">
                                            {address}
                                          </span>
                                          <Button
                                            variant="ghost"
                                            size="sm"
                                            className={`p-1 h-6 w-6 flex-shrink-0 ${
                                              copiedAddress === address
                                                ? "text-green-600 dark:text-green-400"
                                                : "text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                                            }`}
                                            onClick={() =>
                                              handleCopyAddress(address)
                                            }
                                            title={
                                              copiedAddress === address
                                                ? t.common.copied
                                                : t.common.copy
                                            }
                                          >
                                            {copiedAddress === address ? (
                                              <Check className="h-3 w-3" />
                                            ) : (
                                              <Copy className="h-3 w-3" />
                                            )}
                                          </Button>
                                        </li>
                                      ))}
                                    </ul>
                                  </PopoverContent>
                                </Popover>
                              )}
                              <Button
                                variant="ghost"
                                size="sm"
                                className={`p-1 h-6 w-6 opacity-70 hover:opacity-100 transition-all duration-200 flex-shrink-0 ${
                                  copiedAddress === walletAddress
                                    ? "text-green-600 dark:text-green-400"
                                    : "text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
                                }`}
                                onClick={() => handleCopyAddress(walletAddress)}
                                title={
                                  copiedAddress === walletAddress
                                    ? t.common.copied
                                    : t.common.copy
                                }
                              >
                                {copiedAddress === walletAddress ? (
                                  <Check className="h-3 w-3" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                              </Button>
                            </div>
                          ) : null}
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        {walletXpub && wallet.id && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="p-1 h-7 w-7 text-amber-600 dark:text-amber-400 hover:text-amber-700 dark:hover:text-amber-300"
                            onClick={() => {
                              setAddressesDialogWalletId(wallet.id!)
                              setAddressesDialogWalletName(walletName)
                              setShowAddressesDialog(true)
                            }}
                            title={
                              (t.walletManagement as Record<string, string>)
                                .viewAddresses
                            }
                          >
                            <List className="h-3.5 w-3.5" />
                          </Button>
                        )}
                        <WalletActionsMenu
                          onEdit={() =>
                            handleEditWallet(wallet, entityGroup.entity.id)
                          }
                          onDelete={() =>
                            handleDeleteWallet(wallet, entityGroup.entity.id)
                          }
                          disabled={isUpdatingWallet || isDeletingWallet}
                        />
                      </div>
                    </div>
                    <div className="text-lg font-medium">
                      <Sensitive>
                        {formatCurrency(
                          walletTotalValue,
                          locale,
                          settings.general.defaultCurrency,
                        )}
                      </Sensitive>
                    </div>

                    {hasAssets ? (
                      <div className="space-y-4">
                        {nativeAssets.length > 0 && (
                          <div className="space-y-2">
                            {nativeAssets.map(assetView => {
                              const assetSymbol =
                                assetView.symbol || assetView.displayName || ""
                              const amountText =
                                assetView.asset.amount != null
                                  ? `${assetView.asset.amount.toLocaleString(locale)} ${assetSymbol}`
                                  : assetSymbol
                              const color =
                                chartColorMap.get(assetView.groupingKey) ??
                                "transparent"
                              const hasAccent = color !== "transparent"
                              const isHighlighted =
                                highlightedAsset === assetView.groupingKey

                              return (
                                <div
                                  key={assetView.asset.id}
                                  ref={element =>
                                    registerAssetRef(
                                      assetView.groupingKey,
                                      element,
                                    )
                                  }
                                  className={`rounded-lg border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-3 ${
                                    hasAccent ? "border-l-[6px]" : ""
                                  } ${
                                    isHighlighted
                                      ? "border-primary/60 dark:border-primary/60 bg-primary/10 dark:bg-primary/20"
                                      : ""
                                  }`}
                                  style={
                                    hasAccent
                                      ? {
                                          borderLeftColor: color,
                                          borderLeftWidth: 6,
                                        }
                                      : undefined
                                  }
                                >
                                  <div className="flex items-center justify-between gap-3">
                                    <div className="flex items-center gap-3 min-w-0">
                                      <div className="relative w-8 h-8 flex-shrink-0">
                                        {assetView.iconUrl && (
                                          <img
                                            src={assetView.iconUrl}
                                            alt={assetView.displayName}
                                            className="h-full w-full object-contain pointer-events-none select-none"
                                            draggable={false}
                                            style={{ WebkitUserSelect: "none" }}
                                            onError={event => {
                                              event.currentTarget.classList.add(
                                                "hidden",
                                              )
                                              const fallback =
                                                event.currentTarget
                                                  .nextElementSibling
                                              if (
                                                fallback instanceof HTMLElement
                                              ) {
                                                fallback.classList.remove(
                                                  "hidden",
                                                )
                                              }
                                            }}
                                          />
                                        )}
                                        <div
                                          className={`absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600 ${
                                            assetView.iconUrl ? "hidden" : ""
                                          }`}
                                        >
                                          <span className="text-gray-700 dark:text-gray-300 text-sm font-bold">
                                            {assetSymbol
                                              .slice(0, 2)
                                              .toUpperCase()}
                                          </span>
                                        </div>
                                      </div>
                                      <div className="min-w-0">
                                        <p
                                          className="font-medium truncate"
                                          title={assetView.displayName}
                                        >
                                          {assetView.displayName}
                                        </p>
                                        <p
                                          className="text-sm text-gray-600 dark:text-gray-400 truncate"
                                          title={amountText}
                                        >
                                          <Sensitive>{amountText}</Sensitive>
                                        </p>
                                        {assetView.valueAvailable &&
                                          assetView.currentPrice > 0 && (
                                            <p className="text-xs text-muted-foreground truncate">
                                              {formatCurrency(
                                                assetView.currentPrice,
                                                locale,
                                                settings.general
                                                  .defaultCurrency,
                                              )}
                                            </p>
                                          )}
                                        {assetView.chain && (
                                          <div className="flex items-center gap-1 flex-wrap mt-1">
                                            <span
                                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                              title={`${t.investments.cryptoView.defi.chainLabel}: ${formatChainName(assetView.chain)}`}
                                            >
                                              <Tag className="h-2.5 w-2.5" />
                                              {formatChainName(assetView.chain)}
                                            </span>
                                          </div>
                                        )}
                                      </div>
                                    </div>
                                    <div className="text-right">
                                      <p
                                        className={`font-medium ${assetView.value < 0 ? "text-red-600 dark:text-red-400" : ""}`}
                                      >
                                        <Sensitive>
                                          {assetView.valueAvailable ? (
                                            <FormattedMarketValue
                                              value={formatCurrency(
                                                assetView.value,
                                                locale,
                                                settings.general
                                                  .defaultCurrency,
                                              )}
                                              locale={locale}
                                            />
                                          ) : (
                                            t.common.notAvailable
                                          )}
                                        </Sensitive>
                                      </p>
                                      {assetView.roi !== null && (
                                        <InvestmentPerformanceIndicator
                                          value={assetView.roi}
                                          locale={locale}
                                          className="justify-end"
                                        />
                                      )}
                                    </div>
                                  </div>
                                </div>
                              )
                            })}
                          </div>
                        )}

                        {tokenAssets.length > 0 && (
                          <div className="space-y-2">
                            <div className="flex items-center justify-between">
                              <h5 className="text-sm font-medium text-gray-700 dark:text-gray-300">
                                {t.walletManagement.tokens} (
                                {tokenAssets.length})
                              </h5>
                              <Button
                                variant="link"
                                size="sm"
                                className="h-auto px-0 text-xs"
                                onClick={() => handleViewAllTokens(wallet)}
                                type="button"
                              >
                                {t.walletManagement.viewAllTokens}
                              </Button>
                            </div>
                            <div className="space-y-2 max-h-40 overflow-y-auto">
                              {tokenAssets.map(assetView => {
                                const assetSymbol =
                                  assetView.symbol ||
                                  assetView.displayName ||
                                  ""
                                const amountText =
                                  assetView.asset.amount != null
                                    ? `${assetView.asset.amount.toLocaleString(locale)} ${assetSymbol}`
                                    : assetSymbol
                                const color =
                                  chartColorMap.get(assetView.groupingKey) ??
                                  "transparent"
                                const hasAccent = color !== "transparent"
                                const isHighlighted =
                                  highlightedAsset === assetView.groupingKey

                                return (
                                  <div
                                    key={assetView.asset.id}
                                    ref={element =>
                                      registerAssetRef(
                                        assetView.groupingKey,
                                        element,
                                      )
                                    }
                                    className={`flex items-center justify-between gap-3 p-2 bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 rounded ${
                                      hasAccent ? "border-l-[6px]" : ""
                                    } ${
                                      isHighlighted
                                        ? "border-primary/60 dark:border-primary/60 bg-primary/10 dark:bg-primary/20"
                                        : ""
                                    }`}
                                    style={
                                      hasAccent
                                        ? {
                                            borderLeftColor: color,
                                            borderLeftWidth: 6,
                                          }
                                        : undefined
                                    }
                                  >
                                    <div className="flex items-center gap-2 min-w-0">
                                      <div className="relative w-6 h-6 flex-shrink-0">
                                        {assetView.iconUrl && (
                                          <img
                                            src={assetView.iconUrl}
                                            alt={assetView.displayName}
                                            className="h-full w-full object-contain pointer-events-none select-none"
                                            draggable={false}
                                            style={{ WebkitUserSelect: "none" }}
                                            onError={event => {
                                              event.currentTarget.classList.add(
                                                "hidden",
                                              )
                                              const fallback =
                                                event.currentTarget
                                                  .nextElementSibling
                                              if (
                                                fallback instanceof HTMLElement
                                              ) {
                                                fallback.classList.remove(
                                                  "hidden",
                                                )
                                              }
                                            }}
                                          />
                                        )}
                                        <div
                                          className={`absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600 ${
                                            assetView.iconUrl ? "hidden" : ""
                                          }`}
                                        >
                                          <span className="text-gray-700 dark:text-gray-300 text-xs font-bold">
                                            {assetSymbol
                                              .slice(0, 2)
                                              .toUpperCase()}
                                          </span>
                                        </div>
                                      </div>
                                      <div className="min-w-0">
                                        <p
                                          className="text-sm font-medium truncate"
                                          title={assetView.displayName}
                                        >
                                          {assetView.displayName}
                                        </p>
                                        <p
                                          className="text-xs text-gray-600 dark:text-gray-400 truncate"
                                          title={amountText}
                                        >
                                          <Sensitive>{amountText}</Sensitive>
                                        </p>
                                        {assetView.valueAvailable &&
                                          assetView.currentPrice > 0 && (
                                            <p className="text-xs text-muted-foreground truncate">
                                              {formatCurrency(
                                                assetView.currentPrice,
                                                locale,
                                                settings.general
                                                  .defaultCurrency,
                                              )}
                                            </p>
                                          )}
                                        {assetView.chain && (
                                          <div className="flex items-center gap-1 flex-wrap mt-1">
                                            <span
                                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                              title={`${t.investments.cryptoView.defi.chainLabel}: ${formatChainName(assetView.chain)}`}
                                            >
                                              <Tag className="h-2.5 w-2.5" />
                                              {formatChainName(assetView.chain)}
                                            </span>
                                          </div>
                                        )}
                                      </div>
                                    </div>
                                    <div className="text-right">
                                      <p
                                        className={`text-sm font-medium ${assetView.value < 0 ? "text-red-600 dark:text-red-400" : ""}`}
                                      >
                                        <Sensitive>
                                          {assetView.valueAvailable
                                            ? formatCurrency(
                                                assetView.value,
                                                locale,
                                                settings.general
                                                  .defaultCurrency,
                                              )
                                            : t.common.notAvailable}
                                        </Sensitive>
                                      </p>
                                    </div>
                                  </div>
                                )
                              })}
                            </div>
                          </div>
                        )}

                        {defiAssets.length > 0 && (
                          <div className="space-y-2">
                            <h5 className="text-sm font-medium text-gray-700 dark:text-gray-300 flex items-center gap-1.5">
                              <Layers className="h-3.5 w-3.5" />
                              {t.investments.cryptoView.defi.title} (
                              {defiAssets.length})
                            </h5>
                            <div className="space-y-3">
                              {Array.from(
                                defiAssets.reduce((groups, view) => {
                                  const key =
                                    view.protocol ||
                                    t.investments.cryptoView.defi
                                      .unknownProtocol
                                  const list = groups.get(key)
                                  if (list) {
                                    list.push(view)
                                  } else {
                                    groups.set(key, [view])
                                  }
                                  return groups
                                }, new Map<string, WalletAssetView[]>()),
                              ).map(([protocolName, protocolAssets]) => (
                                <div key={protocolName} className="space-y-2">
                                  <p
                                    className="text-xs font-medium text-muted-foreground truncate"
                                    title={protocolName}
                                  >
                                    {protocolName}
                                  </p>
                                  <div className="space-y-2">
                                    {protocolAssets.map(assetView => {
                                      const assetSymbol =
                                        assetView.symbol ||
                                        assetView.displayName ||
                                        ""
                                      const amountText =
                                        assetView.asset.amount != null
                                          ? `${assetView.asset.amount.toLocaleString(locale)} ${assetSymbol}`
                                          : assetSymbol
                                      const color =
                                        chartColorMap.get(
                                          assetView.groupingKey,
                                        ) ?? "transparent"
                                      const hasAccent = color !== "transparent"
                                      const isHighlighted =
                                        highlightedAsset ===
                                        assetView.groupingKey
                                      const roleLabel = assetView.positionType
                                        ? (
                                            t.investments.cryptoView.defi
                                              .roles as Record<string, string>
                                          )[assetView.positionType] ||
                                          assetView.positionType
                                        : null
                                      const chainLabel = assetView.chain
                                        ? formatChainName(assetView.chain)
                                        : null
                                      const isBorrowed =
                                        assetView.positionType ===
                                        CryptoPositionType.BORROWED

                                      return (
                                        <div
                                          key={assetView.asset.id}
                                          ref={element =>
                                            registerAssetRef(
                                              assetView.groupingKey,
                                              element,
                                            )
                                          }
                                          className={`flex items-center justify-between gap-3 p-2 bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-700 rounded ${
                                            hasAccent ? "border-l-[6px]" : ""
                                          } ${
                                            isHighlighted
                                              ? "border-primary/60 dark:border-primary/60 bg-primary/10 dark:bg-primary/20"
                                              : ""
                                          }`}
                                          style={
                                            hasAccent
                                              ? {
                                                  borderLeftColor: color,
                                                  borderLeftWidth: 6,
                                                }
                                              : undefined
                                          }
                                        >
                                          <div className="flex items-center gap-2 min-w-0">
                                            <div className="relative w-6 h-6 flex-shrink-0">
                                              {assetView.iconUrl && (
                                                <img
                                                  src={assetView.iconUrl}
                                                  alt={assetView.displayName}
                                                  className="h-full w-full object-contain pointer-events-none select-none"
                                                  draggable={false}
                                                  style={{
                                                    WebkitUserSelect: "none",
                                                  }}
                                                  onError={event => {
                                                    event.currentTarget.classList.add(
                                                      "hidden",
                                                    )
                                                    const fallback =
                                                      event.currentTarget
                                                        .nextElementSibling
                                                    if (
                                                      fallback instanceof
                                                      HTMLElement
                                                    ) {
                                                      fallback.classList.remove(
                                                        "hidden",
                                                      )
                                                    }
                                                  }}
                                                />
                                              )}
                                              <div
                                                className={`absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600 ${
                                                  assetView.iconUrl
                                                    ? "hidden"
                                                    : ""
                                                }`}
                                              >
                                                <span className="text-gray-700 dark:text-gray-300 text-xs font-bold">
                                                  {assetSymbol
                                                    .slice(0, 2)
                                                    .toUpperCase()}
                                                </span>
                                              </div>
                                            </div>
                                            <div className="min-w-0">
                                              <p
                                                className="text-sm font-medium truncate"
                                                title={assetView.displayName}
                                              >
                                                {assetView.displayName}
                                              </p>
                                              <p
                                                className="text-xs text-gray-600 dark:text-gray-400 truncate"
                                                title={amountText}
                                              >
                                                <Sensitive>
                                                  {amountText}
                                                </Sensitive>
                                              </p>
                                              <div className="flex items-center gap-1 flex-wrap mt-1">
                                                {chainLabel && (
                                                  <span
                                                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                                    title={`${t.investments.cryptoView.defi.chainLabel}: ${chainLabel}`}
                                                  >
                                                    <Tag className="h-2.5 w-2.5" />
                                                    {chainLabel}
                                                  </span>
                                                )}
                                                {roleLabel && (
                                                  <span
                                                    className={`inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium ${
                                                      isBorrowed
                                                        ? "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
                                                        : "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                                    }`}
                                                  >
                                                    {roleLabel}
                                                  </span>
                                                )}
                                              </div>
                                            </div>
                                          </div>
                                          <div className="text-right">
                                            <p
                                              className={`text-sm font-medium ${assetView.value < 0 ? "text-red-600 dark:text-red-400" : ""}`}
                                            >
                                              <Sensitive>
                                                {assetView.valueAvailable
                                                  ? formatCurrency(
                                                      assetView.value,
                                                      locale,
                                                      settings.general
                                                        .defaultCurrency,
                                                    )
                                                  : t.common.notAvailable}
                                              </Sensitive>
                                            </p>
                                          </div>
                                        </div>
                                      )
                                    })}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="rounded-lg border border-dashed border-gray-300 dark:border-gray-700 py-6 text-center text-sm text-gray-500 dark:text-gray-400">
                        {t.common.noDataAvailable}
                      </div>
                    )}
                  </div>
                )
              })}

            {(() => {
              const walletlessGroups = entityGroup.wallets.filter(walletGroup =>
                isWalletlessEntry(walletGroup.wallet),
              )
              if (walletlessGroups.length === 0) return null

              const accountIds = new Set(
                walletlessGroups.map(w => w.accountId).filter(Boolean),
              )
              const showAccountHeaders = accountIds.size > 1

              const renderAssetCard = (
                assetView: WalletAssetView,
                cardKey: string,
              ) => {
                const assetSymbol =
                  assetView.symbol || assetView.displayName || ""
                const amountText =
                  assetView.asset.amount != null
                    ? `${formatNumber(assetView.asset.amount, locale)} ${assetSymbol}`
                    : assetSymbol
                const color =
                  chartColorMap.get(assetView.groupingKey) ?? "transparent"
                const hasAccent = color !== "transparent"
                const isHighlighted = highlightedAsset === assetView.groupingKey
                const holding =
                  isEditMode && assetView.isManual
                    ? holdingDraftOf(assetView)
                    : null
                return (
                  <div
                    key={cardKey}
                    ref={element =>
                      registerAssetRef(assetView.groupingKey, element)
                    }
                    className="self-start"
                  >
                    <Card
                      className={`overflow-hidden ${hasAccent ? "border-l-[6px]" : ""} ${
                        isHighlighted
                          ? "border-primary/60 dark:border-primary/60 bg-primary/10 dark:bg-primary/20"
                          : ""
                      }`}
                      style={
                        hasAccent
                          ? { borderLeftColor: color, borderLeftWidth: 6 }
                          : undefined
                      }
                    >
                      <CardContent className="space-y-4 pt-4">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <div className="relative w-8 h-8 flex-shrink-0">
                              {assetView.iconUrl && (
                                <img
                                  src={assetView.iconUrl}
                                  alt={assetView.displayName}
                                  className="h-full w-full object-contain pointer-events-none select-none"
                                  draggable={false}
                                  style={{ WebkitUserSelect: "none" }}
                                  onError={event => {
                                    event.currentTarget.classList.add("hidden")
                                    const fallback =
                                      event.currentTarget.nextElementSibling
                                    if (fallback instanceof HTMLElement) {
                                      fallback.classList.remove("hidden")
                                    }
                                  }}
                                />
                              )}
                              <div
                                className={`absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600 ${
                                  assetView.iconUrl ? "hidden" : ""
                                }`}
                              >
                                <span className="text-gray-700 dark:text-gray-300 text-sm font-bold">
                                  {assetSymbol.slice(0, 2).toUpperCase()}
                                </span>
                              </div>
                            </div>
                            <div className="min-w-0 flex flex-col gap-1">
                              <p
                                className="font-medium truncate"
                                title={assetView.displayName}
                              >
                                {assetView.displayName}
                              </p>
                              <p
                                className="text-sm text-gray-600 dark:text-gray-400 truncate"
                                title={amountText}
                              >
                                <Sensitive>{amountText}</Sensitive>
                              </p>
                              {assetView.valueAvailable &&
                                assetView.currentPrice > 0 && (
                                  <p className="text-xs text-muted-foreground truncate">
                                    {formatCurrency(
                                      assetView.currentPrice,
                                      locale,
                                      settings.general.defaultCurrency,
                                    )}
                                  </p>
                                )}
                            </div>
                          </div>
                          <div className="text-right">
                            <p
                              className={`text-lg font-semibold ${assetView.value < 0 ? "text-red-600 dark:text-red-400" : ""}`}
                            >
                              <Sensitive>
                                {assetView.valueAvailable ? (
                                  <FormattedMarketValue
                                    value={formatCurrency(
                                      assetView.value,
                                      locale,
                                      settings.general.defaultCurrency,
                                    )}
                                    locale={locale}
                                  />
                                ) : (
                                  t.common.notAvailable
                                )}
                              </Sensitive>
                            </p>
                            {assetView.roi !== null && (
                              <InvestmentPerformanceIndicator
                                value={assetView.roi}
                                locale={locale}
                                className="justify-end"
                              />
                            )}
                          </div>
                        </div>
                        {isEditMode && assetView.isManual && (
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-gray-200 dark:border-gray-700">
                            {holding ? (
                              <HoldingRowActions
                                transactionIds={holdings.transactionsOf(
                                  holding.originalId,
                                )}
                                transactionsLink={holdings.transactionsLinkOf(
                                  holding,
                                )}
                                canCompleteHistory={holdings.canCompleteHistoryOf(
                                  holding.originalId,
                                )}
                                blocked={holdings.blocked}
                                onBuy={() => holdings.openTrade(holding, "BUY")}
                                onSell={() =>
                                  holdings.openTrade(holding, "SELL")
                                }
                                onCompleteHistory={() =>
                                  holdings.openHistory(holding)
                                }
                              />
                            ) : (
                              <span />
                            )}
                            <div className="flex items-center gap-0.5">
                              <ManualPositionActions
                                onEdit={() => {
                                  if (assetView.originalId) {
                                    editByOriginalId(assetView.originalId)
                                  } else if (assetView.localId) {
                                    editByLocalId(assetView.localId)
                                  }
                                }}
                                onDelete={() => {
                                  if (holding && holdings.openDelete(holding)) {
                                    return
                                  }
                                  if (assetView.originalId) {
                                    deleteByOriginalId(assetView.originalId)
                                  } else if (assetView.localId) {
                                    deleteByLocalId(assetView.localId)
                                  }
                                }}
                              />
                            </div>
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  </div>
                )
              }

              if (showAccountHeaders) {
                const accountGroups = new Map<
                  string,
                  { name: string; assets: WalletAssetView[] }
                >()
                walletlessGroups.forEach(wg => {
                  const key = wg.accountId ?? "default"
                  const existing = accountGroups.get(key)
                  if (existing) {
                    existing.assets.push(...wg.assets)
                  } else {
                    accountGroups.set(key, {
                      name:
                        wg.accountName ||
                        `${t.entities.account} ${accountGroups.size + 1}`,
                      assets: [...wg.assets],
                    })
                  }
                })
                return Array.from(accountGroups.entries()).map(
                  ([accountKey, group]) => (
                    <React.Fragment key={`account-${accountKey}`}>
                      <div className="col-span-full mt-2">
                        <p className="text-sm font-medium text-gray-500 dark:text-gray-400">
                          {group.name}
                        </p>
                      </div>
                      {group.assets.map(assetView =>
                        renderAssetCard(
                          assetView,
                          assetView.originalId ??
                            assetView.localId ??
                            `${accountKey}-${assetView.groupingKey}`,
                        ),
                      )}
                    </React.Fragment>
                  ),
                )
              }

              return walletlessGroups
                .flatMap(walletGroup => walletGroup.assets)
                .map(assetView =>
                  renderAssetCard(
                    assetView,
                    assetView.originalId ??
                      assetView.localId ??
                      assetView.groupingKey,
                  ),
                )
            })()}
          </div>

          {includeDerivatives &&
            (() => {
              const entityDerivs = cryptoDerivatives.filter(
                d => d.entityId === entityGroup.entity.id,
              )
              if (entityDerivs.length === 0) return null
              const rates = (exchangeRates ?? {}) as ExchangeRates
              const targetCurrency = settings.general.defaultCurrency
              return (
                <div className="space-y-3 mt-4">
                  <h4 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                    <FlaskConical className="h-3.5 w-3.5" />
                    {t.investments.derivatives.title}
                  </h4>
                  <div className="grid gap-3 grid-cols-1 md:grid-cols-2 xl:grid-cols-3">
                    {entityDerivs.map(({ derivative }) => {
                      const currency = normalizeDerivativeCurrency(
                        derivative.currency,
                      )
                      const convertedValue = convertCurrency(
                        derivative.market_value || 0,
                        currency,
                        targetCurrency,
                        rates,
                      )
                      const isLong =
                        derivative.direction === PositionDirection.LONG
                      const directionLabel = isLong
                        ? t.investments.derivatives.direction.LONG
                        : t.investments.derivatives.direction.SHORT
                      const contractLabel =
                        (
                          t.investments.derivatives.contractType as Record<
                            string,
                            string
                          >
                        )[derivative.contract_type] || derivative.contract_type

                      return (
                        <Card
                          key={derivative.id}
                          className="overflow-hidden cursor-pointer hover:shadow-sm transition-shadow"
                          onClick={() => setSelectedDerivative(derivative)}
                        >
                          <CardContent className="py-3 px-4">
                            <div className="flex items-center gap-1.5 flex-wrap mb-2">
                              <span
                                className={`inline-flex items-center px-1.5 py-0.5 rounded text-xs font-medium ${
                                  isLong
                                    ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                                    : "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
                                }`}
                              >
                                {directionLabel}
                              </span>
                              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-xs font-medium bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300">
                                {contractLabel}
                              </span>
                              {derivative.leverage != null && (
                                <span className="inline-flex items-center px-1.5 py-0.5 rounded text-xs font-medium bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400">
                                  {derivative.leverage}x
                                </span>
                              )}
                            </div>
                            <div className="flex items-end justify-between gap-3">
                              <div className="min-w-0">
                                <p className="text-sm font-medium truncate">
                                  {derivative.symbol}
                                </p>
                                <p className="text-xs text-muted-foreground">
                                  <Sensitive>
                                    {formatNumber(derivative.size, locale)}{" "}
                                    {derivative.underlying_symbol || ""}
                                  </Sensitive>
                                </p>
                              </div>
                              <div className="text-right shrink-0">
                                <p
                                  className={`text-base font-semibold ${
                                    convertedValue < 0
                                      ? "text-red-600 dark:text-red-400"
                                      : ""
                                  }`}
                                >
                                  <Sensitive>
                                    {formatCurrency(
                                      convertedValue,
                                      locale,
                                      targetCurrency,
                                    )}
                                  </Sensitive>
                                </p>
                              </div>
                            </div>
                          </CardContent>
                        </Card>
                      )
                    })}
                  </div>
                </div>
              )
            })()}
        </motion.section>
      ))}
    </motion.div>
  )

  const networkView = (
    <motion.div
      key={`network-${networkGroups.length}-${networkGroups.reduce((sum, g) => sum + g.assets.length, 0)}`}
      variants={fadeListContainer}
      initial="hidden"
      animate="show"
      className="space-y-8"
    >
      {networkGroups.map(networkGroup => (
        <motion.section
          key={networkGroup.entity.id}
          variants={fadeListItem}
          className="space-y-4"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              {(networkGroup.entity.origin === "NATIVE" ||
                networkGroup.entity.icon_url) && (
                <div
                  className={`w-10 h-10 flex-shrink-0 overflow-hidden ${
                    networkGroup.entity.origin === "MANUAL"
                      ? "rounded-full"
                      : "rounded-md"
                  }`}
                >
                  <img
                    src={
                      networkGroup.entity.origin !== "NATIVE" &&
                      networkGroup.entity.icon_url
                        ? networkGroup.entity.icon_url
                        : `entities/${networkGroup.entity.id}.png`
                    }
                    alt={networkGroup.entity.name}
                    className={`h-full w-full ${
                      networkGroup.entity.origin === "MANUAL"
                        ? "object-cover"
                        : "object-contain"
                    } pointer-events-none select-none`}
                    draggable={false}
                    style={{ WebkitUserSelect: "none" }}
                    onError={event => {
                      event.currentTarget.style.display = "none"
                    }}
                  />
                </div>
              )}
              <div>
                <h3 className="text-xl font-semibold">
                  {networkGroup.entity.name}
                </h3>
                <p className="text-sm text-gray-600 dark:text-gray-400">
                  {networkGroup.assets.length}{" "}
                  {networkGroup.assets.length === 1
                    ? t.investments.asset
                    : t.investments.assets}
                </p>
              </div>
            </div>
            <div className="text-right">
              <div className="text-2xl font-bold">
                <Sensitive>
                  <FormattedMarketValue
                    value={formatCurrency(
                      networkGroup.totalValue,
                      locale,
                      settings.general.defaultCurrency,
                    )}
                    locale={locale}
                  />
                </Sensitive>
              </div>
              <div className="text-sm text-gray-600 dark:text-gray-400">
                {t.walletManagement.totalValue}
              </div>
            </div>
          </div>

          <div className="grid gap-4 grid-cols-1 md:grid-cols-2 2xl:grid-cols-3">
            {networkGroup.assets.length === 0 ? (
              <div className="rounded-lg border border-dashed border-gray-300 dark:border-gray-700 p-6 text-center text-sm text-gray-500 dark:text-gray-400">
                {t.common.noDataAvailable}
              </div>
            ) : (
              networkGroup.assets.map(assetSummary => {
                const color =
                  chartColorMap.get(assetSummary.groupingKey) ?? "transparent"
                const hasAccent = color !== "transparent"
                const isHighlighted =
                  highlightedAsset === assetSummary.groupingKey
                const amountText = `${formatNumber(assetSummary.totalAmount, locale)} ${assetSummary.symbol}`

                return (
                  <div
                    key={assetSummary.key}
                    ref={element =>
                      registerAssetRef(assetSummary.groupingKey, element)
                    }
                  >
                    <Card
                      className={`h-full overflow-hidden ${
                        hasAccent ? "border-l-[6px]" : ""
                      } ${
                        isHighlighted
                          ? "border-primary/60 dark:border-primary/60 bg-primary/10 dark:bg-primary/20"
                          : ""
                      }`}
                      style={
                        hasAccent
                          ? { borderLeftColor: color, borderLeftWidth: 6 }
                          : undefined
                      }
                    >
                      <CardContent className="space-y-4 pt-4">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <div className="relative w-8 h-8 flex-shrink-0">
                              {assetSummary.iconUrl && (
                                <img
                                  src={assetSummary.iconUrl}
                                  alt={assetSummary.displayName}
                                  className="h-full w-full object-contain pointer-events-none select-none"
                                  draggable={false}
                                  style={{ WebkitUserSelect: "none" }}
                                  onError={event => {
                                    event.currentTarget.classList.add("hidden")
                                    const fallback =
                                      event.currentTarget.nextElementSibling
                                    if (fallback instanceof HTMLElement) {
                                      fallback.classList.remove("hidden")
                                    }
                                  }}
                                />
                              )}
                              <div
                                className={`absolute inset-0 flex items-center justify-center rounded-full bg-gray-300 dark:bg-gray-600 ${
                                  assetSummary.iconUrl ? "hidden" : ""
                                }`}
                              >
                                <span className="text-gray-700 dark:text-gray-300 text-sm font-bold">
                                  {assetSummary.symbol
                                    .slice(0, 2)
                                    .toUpperCase()}
                                </span>
                              </div>
                            </div>
                            <div className="min-w-0 flex flex-col gap-1">
                              <div className="flex items-center gap-2 min-w-0">
                                <p
                                  className="font-medium truncate"
                                  title={assetSummary.displayName}
                                >
                                  {assetSummary.displayName}
                                </p>
                                <div className="flex-shrink-0">
                                  <WalletOwnershipBadge
                                    wallets={assetSummary.wallets}
                                    label={t.investments.cryptoView.belongsTo}
                                    countLabel={
                                      assetSummary.wallets.length === 1
                                        ? t.walletManagement.wallet
                                        : t.walletManagement.wallets
                                    }
                                  />
                                </div>
                              </div>
                              {assetSummary.isDefi && assetSummary.protocol && (
                                <p className="text-xs text-muted-foreground truncate">
                                  {assetSummary.protocol}
                                </p>
                              )}
                              <p
                                className="text-sm text-gray-600 dark:text-gray-400 truncate"
                                title={amountText}
                              >
                                <Sensitive>{amountText}</Sensitive>
                              </p>
                              {assetSummary.valueAvailable &&
                                assetSummary.currentPrice > 0 && (
                                  <p className="text-xs text-muted-foreground truncate">
                                    {formatCurrency(
                                      assetSummary.currentPrice,
                                      locale,
                                      settings.general.defaultCurrency,
                                    )}
                                  </p>
                                )}
                              {(assetSummary.isDefi || assetSummary.chain) &&
                                (() => {
                                  const roleLabel =
                                    assetSummary.isDefi &&
                                    assetSummary.positionType
                                      ? (
                                          t.investments.cryptoView.defi
                                            .roles as Record<string, string>
                                        )[assetSummary.positionType] ||
                                        assetSummary.positionType
                                      : null
                                  const chainLabel = assetSummary.chain
                                    ? formatChainName(assetSummary.chain)
                                    : null
                                  const isBorrowed =
                                    assetSummary.positionType ===
                                    CryptoPositionType.BORROWED

                                  if (!roleLabel && !chainLabel) return null

                                  return (
                                    <div className="flex items-center gap-1 flex-wrap pt-1">
                                      {chainLabel && (
                                        <span
                                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-medium bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                          title={`${t.investments.cryptoView.defi.chainLabel}: ${chainLabel}`}
                                        >
                                          <Tag className="h-2.5 w-2.5" />
                                          {chainLabel}
                                        </span>
                                      )}
                                      {roleLabel && (
                                        <span
                                          className={`inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-medium ${
                                            isBorrowed
                                              ? "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
                                              : "bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                                          }`}
                                        >
                                          {roleLabel}
                                        </span>
                                      )}
                                    </div>
                                  )
                                })()}
                            </div>
                          </div>
                          <div className="text-right">
                            <p
                              className={`text-lg font-semibold ${assetSummary.totalValue < 0 ? "text-red-600 dark:text-red-400" : ""}`}
                            >
                              <Sensitive>
                                {assetSummary.valueAvailable ? (
                                  <FormattedMarketValue
                                    value={formatCurrency(
                                      assetSummary.totalValue,
                                      locale,
                                      settings.general.defaultCurrency,
                                    )}
                                    locale={locale}
                                  />
                                ) : (
                                  t.common.notAvailable
                                )}
                              </Sensitive>
                            </p>
                            {assetSummary.roi !== null && (
                              <InvestmentPerformanceIndicator
                                value={assetSummary.roi}
                                locale={locale}
                                className="justify-end"
                              />
                            )}
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  </div>
                )
              })
            )}
          </div>
        </motion.section>
      ))}
    </motion.div>
  )

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-4">
          <Button
            variant="ghost"
            size="sm"
            className="p-1 h-8 w-8"
            onClick={() => navigate(-1)}
          >
            <ArrowLeft size={20} />
          </Button>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold">{t.common.cryptoInvestments}</h1>
            <PinAssetButton
              assetId="crypto"
              className="hidden md:inline-flex"
            />
            {noResults && (
              <CategoryGoalButton
                onlyIfSet
                productType={ProductType.CRYPTO}
                label={t.common.cryptoInvestments}
              />
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:justify-end">
          <ManualPositionsControls className="justify-center sm:justify-end" />
          <Button
            variant="default"
            size="sm"
            className="h-7 px-2 min-[400px]:h-9 min-[400px]:px-3"
            onClick={() => {
              if (isEditMode && hasLocalChanges) {
                setShowConnectConfirm(true)
                return
              }
              if (isEditMode) {
                requestCancel()
              }
              navigate("/entities#crypto-enabled")
            }}
          >
            <Wallet className="h-4 w-4 sm:mr-2" />{" "}
            <span className="hidden sm:inline">{t.entities.connect}</span>
          </Button>
        </div>
      </div>
      {holdings.dialogs}
      <ManualPositionsEditBanner />

      <InvestmentFilters
        filteredEntities={filteredEntities}
        selectedEntities={selectedEntities}
        onEntitiesChange={setSelectedEntities}
        hideLabelOnMobile
        walletOptions={walletFilterOptions}
        selectedWallets={selectedWalletFilters}
        onWalletsChange={setSelectedWalletFilters}
        entityImageOverride={cryptoEntityImageOverride}
        extraFilters={
          cryptoDerivatives.length > 0 ? (
            <Button
              variant={includeDerivatives ? "default" : "outline"}
              size="sm"
              onClick={() => setIncludeDerivatives(prev => !prev)}
              className={cn(
                "h-8 gap-1.5 text-xs",
                !includeDerivatives && "text-muted-foreground",
              )}
            >
              <FlaskConical className="h-3.5 w-3.5" />
              {t.investments.derivatives.title}
            </Button>
          ) : undefined
        }
      />

      {noResults ? (
        <>
          <Card className="hidden md:block overflow-hidden">
            <EmptyState
              iconNode={getIconForAssetType(ProductType.CRYPTO, "h-5 w-5")}
              title={noResultsTitle}
              className="py-16"
            />
          </Card>
          <EmptyState
            iconNode={getIconForAssetType(ProductType.CRYPTO, "h-5 w-5")}
            title={noResultsTitle}
            className="py-16 md:hidden"
          />
        </>
      ) : (
        <div className="space-y-6">
          <Card className="-mx-6 rounded-none border-x-0">
            <CardContent className="pt-6">
              <div
                className={cn(
                  "grid gap-6 lg:items-stretch",
                  gainsQuery && "lg:grid-cols-2",
                )}
              >
                <InvestmentDistributionChart
                  data={chartData}
                  title={t.common.distribution}
                  locale={locale}
                  currency={settings.general.defaultCurrency}
                  hideLegend
                  containerClassName="overflow-visible w-full"
                  variant="bare"
                  orbitBubbles={orbitBubbleData}
                  onSliceClick={slice => {
                    const identifier =
                      (slice as { id?: string }).id ?? slice.name
                    const ref = symbolRefs.current[identifier]
                    if (ref) {
                      ref.scrollIntoView({
                        behavior: "smooth",
                        block: "center",
                      })
                      setHighlightedAsset(identifier)
                      setTimeout(
                        () =>
                          setHighlightedAsset(prev =>
                            prev === identifier ? null : prev,
                          ),
                        1500,
                      )
                    }
                  }}
                  toggleConfig={{
                    activeView: "asset",
                    onViewChange: () => {},
                    options: [{ value: "asset", label: t.investments.byAsset }],
                  }}
                  headerAction={
                    <CategoryGoalButton
                      filtered={
                        selectedEntities.length > 0 ||
                        selectedWalletFilters.length > 0
                      }
                      productType={ProductType.CRYPTO}
                      label={t.common.cryptoInvestments}
                    />
                  }
                  badges={[
                    {
                      icon: <Layers className="h-3 w-3" />,
                      value: `${totalCryptoAssets} ${totalCryptoAssets === 1 ? t.investments.asset : t.investments.assets}`,
                    },
                    {
                      icon: <Wallet className="h-3 w-3" />,
                      value: `${totalFilteredWallets} ${totalFilteredWallets === 1 ? t.walletManagement.wallet : t.walletManagement.wallets}`,
                    },
                    ...(includeDerivatives && cryptoDerivatives.length > 0
                      ? [
                          {
                            icon: <FlaskConical className="h-3 w-3" />,
                            value: `${cryptoDerivatives.length} ${cryptoDerivatives.length === 1 ? t.investments.derivatives.singular : t.investments.derivatives.plural}`,
                          },
                        ]
                      : []),
                  ]}
                  centerContent={{
                    rawValue: totalValue,
                    infoRows: [
                      {
                        label: t.dashboard.totalValue,
                        value: formatCurrency(
                          totalValue,
                          locale,
                          settings.general.defaultCurrency,
                        ),
                      },
                      ...(hasNegativePositions
                        ? [
                            {
                              label: t.investments.actives,
                              value: formatCurrency(
                                activesValue,
                                locale,
                                settings.general.defaultCurrency,
                              ),
                              valueClassName: "text-green-500",
                            },
                            {
                              label: t.investments.passives,
                              value: formatCurrency(
                                passivesValue,
                                locale,
                                settings.general.defaultCurrency,
                              ),
                              valueClassName: "text-red-500",
                            },
                          ]
                        : []),
                      ...(totalGain !== null
                        ? [
                            {
                              label: t.investments.sortAbsoluteGain,
                              value: formatGainLoss(
                                totalGain,
                                locale,
                                settings.general.defaultCurrency,
                              ),
                              valueClassName:
                                totalGain >= 0
                                  ? "text-green-500"
                                  : "text-red-500",
                            },
                          ]
                        : []),
                    ],
                  }}
                />
                {gainsQuery && (
                  <InvestmentEvolutionTimeline
                    supportsGains={false}
                    query={gainsQuery}
                    currency={settings.general.defaultCurrency}
                  />
                )}
              </div>
            </CardContent>
          </Card>

          <Tabs
            value={viewMode}
            onValueChange={value => {
              setViewMode(value as ViewMode)
            }}
            className="space-y-6"
          >
            <div className="flex justify-end">
              <div className="flex items-center gap-3">
                <span className="text-sm font-medium text-gray-600 dark:text-gray-400">
                  {t.investments.cryptoView.viewModeLabel}
                </span>
                <TabsList>
                  <TabsTrigger value="wallets">
                    {t.investments.cryptoView.viewModes.wallets}
                  </TabsTrigger>
                  <TabsTrigger value="network">
                    {t.investments.cryptoView.viewModes.network}
                  </TabsTrigger>
                </TabsList>
              </div>
            </div>

            <TabsContent value="wallets" className="mt-0">
              <AnimatePresence mode="wait">{walletView}</AnimatePresence>
            </TabsContent>
            <TabsContent value="network" className="mt-0">
              <AnimatePresence mode="wait">{networkView}</AnimatePresence>
            </TabsContent>
          </Tabs>
        </div>
      )}

      <ConfirmationDialog
        isOpen={showDeleteConfirm}
        title={t.common.warning}
        message={t.walletManagement.deleteWalletConfirm.replace(
          "{{walletName}}",
          walletToDelete?.name || getPrimaryWalletAddress(walletToDelete) || "",
        )}
        onConfirm={confirmDeleteWallet}
        onCancel={() => {
          setShowDeleteConfirm(false)
          setWalletToDelete(null)
          setDeleteWalletEntityId(null)
        }}
        isLoading={isDeletingWallet}
        confirmText={t.common.delete}
        cancelText={t.common.cancel}
      />

      <ConfirmationDialog
        isOpen={showConnectConfirm}
        title={t.management.manualPositions.shared.discardChangesTitle}
        message={t.management.manualPositions.shared.discardChangesMessage}
        onConfirm={() => {
          setShowConnectConfirm(false)
          requestCancel()
          navigate("/entities#crypto-enabled")
        }}
        onCancel={() => setShowConnectConfirm(false)}
        confirmText={t.common.discard}
        cancelText={t.common.cancel}
      />

      <EditDialog
        isOpen={showEditDialog}
        title={t.walletManagement.editWalletName}
        value={editWalletName}
        onValueChange={setEditWalletName}
        onConfirm={confirmEditWallet}
        onCancel={() => {
          setShowEditDialog(false)
          setWalletToEdit(null)
          setEditWalletName("")
          setEditWalletEntityId(null)
        }}
        isLoading={isUpdatingWallet}
        placeholder={t.walletManagement.walletNamePlaceholder}
        confirmText={t.common.save}
        cancelText={t.common.cancel}
      />

      {selectedDerivative &&
        (() => {
          const d = selectedDerivative
          const dt = t.investments.derivatives.detail
          const rates = (exchangeRates ?? {}) as ExchangeRates
          const targetCurrency = settings.general.defaultCurrency
          const cur = normalizeDerivativeCurrency(d.currency)
          const convertedMv = convertCurrency(
            d.market_value || 0,
            cur,
            targetCurrency,
            rates,
          )
          const convertedPnl =
            d.unrealized_pnl != null
              ? convertCurrency(d.unrealized_pnl, cur, targetCurrency, rates)
              : null
          const isLong = d.direction === PositionDirection.LONG
          const directionLabel = isLong
            ? t.investments.derivatives.direction.LONG
            : t.investments.derivatives.direction.SHORT
          const contractLabel =
            (t.investments.derivatives.contractType as Record<string, string>)[
              d.contract_type
            ] || d.contract_type
          const marginLabel =
            d.margin_type === MarginType.CROSS
              ? "Cross"
              : d.margin_type === MarginType.ISOLATED
                ? "Isolated"
                : null

          const dialogContent = (
            <AnimatePresence>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
                className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-[18000]"
                onClick={e => {
                  if (e.target === e.currentTarget) setSelectedDerivative(null)
                }}
              >
                <motion.div
                  initial={{ opacity: 0, scale: 0.95, y: 10 }}
                  animate={{ opacity: 1, scale: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.95, y: 10 }}
                  transition={{ duration: 0.2, ease: "easeOut" }}
                  className="w-full max-w-md mx-auto"
                >
                  <Card>
                    <CardContent className="pt-5 pb-4 px-5 space-y-5">
                      {/* Header */}
                      <div className="flex items-start justify-between">
                        <div className="space-y-2">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold ${
                                isLong
                                  ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                                  : "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
                              }`}
                            >
                              {directionLabel}
                            </span>
                            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300">
                              {contractLabel}
                            </span>
                            {d.leverage != null && (
                              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400">
                                {d.leverage}x
                              </span>
                            )}
                          </div>
                          <h3 className="text-lg font-semibold">{d.symbol}</h3>
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="p-1 h-7 w-7"
                          onClick={() => setSelectedDerivative(null)}
                        >
                          <X className="h-4 w-4" />
                        </Button>
                      </div>

                      {/* Market Value hero */}
                      <div className="rounded-lg bg-gray-50 dark:bg-gray-900 p-4 text-center">
                        <p className="text-xs text-muted-foreground mb-1">
                          {dt.marketValue}
                        </p>
                        <p
                          className={`text-2xl font-bold ${
                            convertedMv < 0
                              ? "text-red-500"
                              : convertedMv > 0
                                ? "text-green-500"
                                : ""
                          }`}
                        >
                          <Sensitive>
                            {formatCurrency(
                              convertedMv,
                              locale,
                              targetCurrency,
                            )}
                          </Sensitive>
                        </p>
                      </div>

                      {/* Overview section */}
                      <div className="space-y-2">
                        <h4 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                          <Tag className="h-3 w-3" />
                          {dt.overview}
                        </h4>
                        <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                          {d.underlying_symbol && (
                            <>
                              <span className="text-muted-foreground">
                                {dt.underlying}
                              </span>
                              <span className="font-medium text-right">
                                {d.underlying_symbol}
                              </span>
                            </>
                          )}
                          <span className="text-muted-foreground">
                            {t.investments.derivatives.size}
                          </span>
                          <span className="font-medium text-right">
                            <Sensitive>
                              {formatNumber(d.size, locale)}{" "}
                              {d.underlying_symbol || ""}
                            </Sensitive>
                          </span>
                        </div>
                      </div>

                      {/* Pricing section */}
                      <div className="space-y-2">
                        <h4 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                          <DollarSign className="h-3 w-3" />
                          {dt.pricing}
                        </h4>
                        <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                          <span className="text-muted-foreground">
                            {dt.entryPrice}
                          </span>
                          <span className="font-medium text-right">
                            <Sensitive>
                              {formatCurrency(d.entry_price, locale, cur)}
                            </Sensitive>
                          </span>
                          {d.mark_price != null && (
                            <>
                              <span className="text-muted-foreground">
                                {dt.markPrice}
                              </span>
                              <span className="font-medium text-right">
                                <Sensitive>
                                  {formatCurrency(d.mark_price, locale, cur)}
                                </Sensitive>
                              </span>
                            </>
                          )}
                          {convertedPnl != null && (
                            <>
                              <span className="text-muted-foreground">
                                {dt.unrealizedPnl}
                              </span>
                              <span
                                className={`font-medium text-right ${
                                  convertedPnl < 0
                                    ? "text-red-500"
                                    : convertedPnl > 0
                                      ? "text-green-500"
                                      : ""
                                }`}
                              >
                                <Sensitive>
                                  {convertedPnl >= 0 ? "+" : ""}
                                  {formatCurrency(
                                    convertedPnl,
                                    locale,
                                    targetCurrency,
                                  )}
                                </Sensitive>
                              </span>
                            </>
                          )}
                        </div>
                      </div>

                      {/* Risk & Margin section */}
                      {(d.leverage != null ||
                        d.margin != null ||
                        d.liquidation_price != null) && (
                        <div className="space-y-2">
                          <h4 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                            <ShieldAlert className="h-3 w-3" />
                            {dt.risk}
                          </h4>
                          <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                            {d.leverage != null && (
                              <>
                                <span className="text-muted-foreground">
                                  {dt.leverage}
                                </span>
                                <span className="font-medium text-right">
                                  {d.leverage}x
                                </span>
                              </>
                            )}
                            {d.margin != null && (
                              <>
                                <span className="text-muted-foreground">
                                  {dt.margin}
                                </span>
                                <span className="font-medium text-right">
                                  <Sensitive>
                                    {formatCurrency(
                                      convertCurrency(
                                        d.margin,
                                        cur,
                                        targetCurrency,
                                        rates,
                                      ),
                                      locale,
                                      targetCurrency,
                                    )}
                                  </Sensitive>
                                </span>
                              </>
                            )}
                            {marginLabel && (
                              <>
                                <span className="text-muted-foreground">
                                  {dt.marginType}
                                </span>
                                <span className="font-medium text-right">
                                  {marginLabel}
                                </span>
                              </>
                            )}
                            {d.liquidation_price != null && (
                              <>
                                <span className="text-muted-foreground">
                                  {dt.liquidationPrice}
                                </span>
                                <span className="font-medium text-right text-amber-600 dark:text-amber-400">
                                  <Sensitive>
                                    {formatCurrency(
                                      d.liquidation_price,
                                      locale,
                                      cur,
                                    )}
                                  </Sensitive>
                                </span>
                              </>
                            )}
                          </div>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                </motion.div>
              </motion.div>
            </AnimatePresence>
          )

          return typeof document !== "undefined"
            ? createPortal(dialogContent, document.body)
            : dialogContent
        })()}

      <WalletAddressesDialog
        isOpen={showAddressesDialog}
        onClose={() => setShowAddressesDialog(false)}
        walletId={addressesDialogWalletId}
        walletName={addressesDialogWalletName}
      />
    </div>
  )
}
