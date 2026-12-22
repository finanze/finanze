import { useMemo, useRef, useState, useCallback, useEffect } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { useI18n } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useAppContext } from "@/context/AppContext"
import { Card, CardContent } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { Button } from "@/components/ui/Button"
import { Badge } from "@/components/ui/Badge"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { InvestmentPerformanceIndicator } from "@/components/ui/InvestmentPerformanceIndicator"
import { getColorForName, getCurrencySymbol, cn } from "@/lib/utils"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { InvestmentDistributionChart } from "@/components/InvestmentDistributionChart"
import { InvestmentEvolutionTimeline } from "@/components/InvestmentEvolutionTimeline"
import type { OrbitBubbleItem } from "@/components/DonutOrbitBubbles"
import {
  formatCurrency,
  formatGainLoss,
  lowercaseLabel,
} from "@/lib/formatters"
import { Sensitive } from "@/components/ui/Sensitive"
import {
  getFundAssetKey,
  getStockAndFundPositions,
  getEntitiesWithProductType,
  calculateInvestmentDistribution,
  convertCurrency,
  type StockFundPosition,
} from "@/utils/financialDataUtils"
import {
  ProductType,
  AssetType,
  FundType,
  type FundDetail,
  type FundPortfolio,
  type ManualTransactionChanges,
  type PartialProductPositions,
  type UpdatePositionRequest,
} from "@/types/position"
import { CategoryGoalButton } from "@/components/goals/CategoryGoalButton"
import {
  AssetGoalBar,
  AssetGoalLink,
  AssetGoalSummary,
} from "@/components/goals/AssetGoal"
import {
  ArrowLeft,
  ArrowDownWideNarrow,
  ArrowUpDown,
  ArrowUpNarrowWide,
  Filter,
  FilterX,
  Pencil,
  Check,
  Trash2,
  Plus,
  Save,
  X,
  Lock,
  ExternalLink,
  Layers,
  ChevronDown,
  BarChart3,
  Loader2,
  LineChart,
} from "lucide-react"
import { getIconForAssetType } from "@/utils/dashboardUtils"
import { getIssuerIconPath } from "@/utils/issuerIcons"
import {
  MultiSelect,
  type MultiSelectOption,
} from "@/components/ui/MultiSelect"
import { EntitySelector } from "@/components/EntitySelector"
import { useNavigate } from "react-router-dom"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { CopyableValue } from "@/components/ui/CopyableValue"
import {
  ManualPositionsManager,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { ManualPositionActions } from "@/components/manual/ManualPositionActions"
import { FindAllDividendsButton } from "@/components/manual/holdings/FindAllDividendsButton"
import { HoldingRowActions } from "@/components/manual/holdings/HoldingRowActions"
import { useManualHoldingActions } from "@/components/manual/holdings/useManualHoldingActions"
import { useTransactionChangesToast } from "@/components/manual/useTransactionChangesToast"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import {
  mergeManualDisplayItems,
  type ManualDisplayItem,
} from "@/components/manual/manualDisplayUtils"
import { DataSource } from "@/types"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"
import { SourceBadge } from "@/components/ui/SourceBadge"
import { EntityBadge } from "@/components/ui/EntityBadge"
import { saveManualPositions } from "@/services/api"

type ManualPositionsContextValue = ReturnType<typeof useManualPositions>

// Local color classes for fund asset types (fund.assigns asset_type)
// Pastel background colors matching inner donut palette
const ASSET_CLASS_COLOR_BG: Record<AssetType, string> = {
  [AssetType.EQUITY]:
    "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300",
  [AssetType.FIXED_INCOME]:
    "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300",
  [AssetType.MONEY_MARKET]:
    "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300",
  [AssetType.MIXED]:
    "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300",
  [AssetType.OTHER]:
    "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300",
}

const isAssetType = (value: string): value is AssetType => {
  return (Object.values(AssetType) as string[]).includes(value)
}

const getAssetTypeBadgeClass = (assetType?: AssetType | string | null) => {
  if (!assetType) return undefined
  if (!isAssetType(assetType)) return undefined
  return ASSET_CLASS_COLOR_BG[assetType]
}

type FundPositionWithEntity = StockFundPosition & {
  entityId: string
  entryId?: string
  source?: DataSource | null
}

type FundDraft = ManualPositionDraft<FundDetail>
type DisplayFundItem = ManualDisplayItem<FundPositionWithEntity, FundDraft>

type AggregatedManualSave = {
  products: PartialProductPositions
  isNewEntity: boolean
  newEntityName: string | null
  linkedPortfolioIds: Set<string>
  discardTransactionsOf: string[]
  entriesAddedByMistake: string[]
}

interface ReadOnlyFundPortfolioItem {
  id: string
  name: string | null
  currency: string | null
  entityId: string
  entityName: string
  source: DataSource | null | undefined
}

interface FundsInvestmentPageContentProps {
  fundsContext: ManualPositionsContextValue
  portfolioContext: ManualPositionsContextValue
}

function FundsInvestmentPageContent({
  fundsContext,
  portfolioContext,
}: FundsInvestmentPageContentProps) {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { positionsData, isLoading } = useFinancialData()
  const { settings, exchangeRates, entities } = useAppContext()

  const manual = fundsContext
  const portfolioManual = portfolioContext
  const {
    drafts,
    editByOriginalId,
    editByLocalId,
    deleteByOriginalId,
    deleteByLocalId,
    isEntryDeleted,
    translate: manualTranslate,
    isDraftDirty: manualIsDraftDirty,
  } = manual
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>(
    {},
  )
  // a trade saves the holding under a new id; its open card stays open
  const keepCardExpanded = useCallback((from: string, to: string) => {
    setExpandedCards(prev => (prev[from] ? { ...prev, [to]: true } : prev))
  }, [])
  const holdings = useManualHoldingActions(
    ProductType.FUND,
    manual,
    keepCardExpanded,
  )

  const [selectedEntities, setSelectedEntities] = useState<string[]>([])
  const [selectedPortfolios, setSelectedPortfolios] = useState<string[]>([])
  const [fundsChartView, setFundsChartView] = useState<"asset" | "type">(
    "asset",
  )
  const [selectedFund, setSelectedFund] = useState<{
    key: string
    name: string
  } | null>(null)
  const [isEvolutionExpanded, setIsEvolutionExpanded] = useState(false)
  const evolutionRef = useRef<HTMLDivElement | null>(null)
  const gainsQuery = useMemo<GainsTimelineQuery>(
    () => ({
      assets: [
        {
          product_type: ProductType.FUND,
          asset_keys: selectedFund ? [selectedFund.key] : undefined,
          portfolio_names:
            selectedPortfolios.length > 0 ? selectedPortfolios : undefined,
        },
      ],
      base_currency: settings.general.defaultCurrency,
      calculation_mode: "HYBRID",
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
    }),
    [
      settings.general.defaultCurrency,
      selectedEntities,
      selectedPortfolios,
      selectedFund,
    ],
  )

  const handleViewFundEvolution = useCallback(
    (position: StockFundPosition) => {
      const key = getFundAssetKey(position)
      if (selectedFund?.key === key) {
        setSelectedFund(null)
        return
      }
      setSelectedFund({ key, name: position.name })
      setIsEvolutionExpanded(true)
      evolutionRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      })
    },
    [selectedFund],
  )

  // Get all fund positions
  const allFundPositions = useMemo<FundPositionWithEntity[]>(() => {
    const allPositions = getStockAndFundPositions(
      positionsData,
      locale,
      settings.general.defaultCurrency,
      exchangeRates,
    )

    return allPositions
      .filter(position => position.type === "FUND")
      .map(position => {
        const entityObj = entities?.find(e => e.name === position.entity)
        const entryId = (position as any).entryId ?? position.id
        const source = (position as any).source as DataSource | undefined
        return {
          ...(position as StockFundPosition),
          entityId: entityObj?.id || position.entity,
          entryId,
          source: source ?? DataSource.REAL,
        }
      }) as FundPositionWithEntity[]
  }, [
    positionsData,
    locale,
    settings.general.defaultCurrency,
    exchangeRates,
    entities,
  ])

  // Filter positions based on selected entities
  const filteredFundPositions = useMemo<FundPositionWithEntity[]>(() => {
    let base = allFundPositions
    if (selectedEntities.length > 0) {
      base = base.filter(p => selectedEntities.includes(p.entityId))
    }
    if (selectedPortfolios.length > 0) {
      base = base.filter(
        p => p.portfolioName && selectedPortfolios.includes(p.portfolioName),
      )
    }
    return base
  }, [allFundPositions, selectedEntities, selectedPortfolios])

  // Get entity options for the filter
  const filteredEntities = useMemo(() => {
    const entitiesWithFunds = getEntitiesWithProductType(
      positionsData,
      ProductType.FUND,
    )
    const validIds = new Set(entitiesWithFunds)

    return (
      entities?.filter(entity => {
        if (!entity.id || typeof entity.id !== "string") {
          return false
        }
        if (entity.id.startsWith("new-")) {
          return false
        }
        return validIds.has(entity.id)
      }) || []
    )
  }, [entities, positionsData])

  useEffect(() => {
    if (filteredEntities.length === 0) {
      if (selectedEntities.length > 0) {
        setSelectedEntities([])
      }
      return
    }

    const allowed = new Set(filteredEntities.map(e => e.id))
    setSelectedEntities(prev => {
      const next = prev.filter(id => allowed.has(id))
      return next.length === prev.length ? prev : next
    })
  }, [filteredEntities])

  const portfolioOptions: MultiSelectOption[] = useMemo(() => {
    const names = new Set<string>()
    allFundPositions.forEach(p => {
      if (selectedEntities.length > 0 && !selectedEntities.includes(p.entityId))
        return
      if (p.portfolioName) names.add(p.portfolioName)
    })
    return Array.from(names)
      .sort()
      .map(name => ({ value: name, label: name }))
  }, [allFundPositions, selectedEntities])

  // Remove selected portfolios no longer available after entity filter changes
  useEffect(() => {
    setSelectedPortfolios(prev =>
      prev.filter(p => portfolioOptions.some(o => o.value === p)),
    )
  }, [portfolioOptions])

  useEffect(() => {
    if (fundsContext.isEditMode && !portfolioContext.isEditMode) {
      portfolioContext.enterEditMode()
    }
    if (portfolioContext.isEditMode && !fundsContext.isEditMode) {
      fundsContext.enterEditMode()
    }
  }, [fundsContext.isEditMode, portfolioContext.isEditMode])

  const fundDrafts = drafts as FundDraft[]
  const manualPortfolioDrafts =
    portfolioManual.drafts as ManualPositionDraft<FundPortfolio>[]

  const readOnlyFundPortfolios = useMemo<ReadOnlyFundPortfolioItem[]>(() => {
    if (!positionsData?.positions) {
      return []
    }

    const list: ReadOnlyFundPortfolioItem[] = []

    Object.values(positionsData.positions)
      .flat()
      .forEach(globalPosition => {
        const product = globalPosition.products[ProductType.FUND_PORTFOLIO] as
          { entries?: FundPortfolio[] } | undefined
        const entries = product?.entries ?? []

        entries.forEach(portfolio => {
          const source = portfolio.source ?? DataSource.REAL
          if (source === DataSource.MANUAL) {
            return
          }

          const id =
            portfolio.id ||
            `${globalPosition.entity.id}-readonly-${
              portfolio.name?.trim() || "portfolio"
            }`

          list.push({
            id,
            name: portfolio.name ?? null,
            currency: portfolio.currency ?? null,
            entityId: globalPosition.entity.id,
            entityName: globalPosition.entity.name,
            source,
          })
        })
      })

    return list.sort((a, b) => {
      if (a.entityName !== b.entityName) {
        return a.entityName.localeCompare(b.entityName, locale, {
          sensitivity: "base",
        })
      }
      const nameA = a.name ?? ""
      const nameB = b.name ?? ""
      return nameA.localeCompare(nameB, locale, { sensitivity: "base" })
    })
  }, [positionsData, locale])

  const buildPositionFromDraft = useCallback(
    (draft: FundDraft): FundPositionWithEntity => {
      const shares = Number(draft.shares ?? 0)
      const averageBuy = draft.average_buy_price ?? 0
      const resolvedInitial =
        draft.initial_investment ?? (shares > 0 ? averageBuy * shares : 0)
      const resolvedMarket = draft.market_value ?? resolvedInitial

      const convertedValue =
        exchangeRates && draft.currency !== settings.general.defaultCurrency
          ? convertCurrency(
              resolvedMarket,
              draft.currency,
              settings.general.defaultCurrency,
              exchangeRates,
            )
          : resolvedMarket

      const gainLossAmount = resolvedMarket - resolvedInitial

      const convertedGainLoss =
        exchangeRates && draft.currency !== settings.general.defaultCurrency
          ? convertCurrency(
              gainLossAmount,
              draft.currency,
              settings.general.defaultCurrency,
              exchangeRates,
            )
          : gainLossAmount

      const entryId = draft.originalId ?? (draft.id || draft.localId)

      return {
        symbol: "",
        name: draft.name,
        portfolioName: draft.portfolio?.name ?? null,
        assetType: draft.asset_type ?? null,
        shares,
        price: averageBuy,
        value: convertedValue,
        originalValue: resolvedMarket,
        initialInvestment: resolvedInitial,
        currency: draft.currency,
        formattedValue: formatCurrency(
          convertedValue,
          locale,
          settings.general.defaultCurrency,
        ),
        formattedOriginalValue: formatCurrency(
          resolvedMarket,
          locale,
          draft.currency,
        ),
        formattedInitialInvestment: formatCurrency(
          resolvedInitial,
          locale,
          draft.currency,
        ),
        type: "FUND",
        change:
          resolvedMarket === 0 && resolvedInitial === 0
            ? 0
            : (resolvedMarket / (resolvedInitial || resolvedMarket || 1) - 1) *
              100,
        entity: draft.entityName,
        source: DataSource.MANUAL,
        isin: draft.isin,
        entryId,
        gainLossAmount: convertedGainLoss,
        formattedGainLossAmount:
          resolvedInitial > 0 && gainLossAmount !== 0
            ? formatGainLoss(
                convertedGainLoss,
                locale,
                settings.general.defaultCurrency,
              )
            : undefined,
        percentageOfTotalVariableRent: 0,
        percentageOfTotalPortfolio: 0,
        id: entryId,
        entityId: draft.entityId,
        infoSheetUrl: draft.info_sheet_url ?? null,
        fundType: draft.type || null,
      }
    },
    [exchangeRates, settings.general.defaultCurrency, locale],
  )

  const displayItems = useMemo<DisplayFundItem[]>(
    () =>
      mergeManualDisplayItems({
        positions: filteredFundPositions,
        manualDrafts: fundDrafts,
        getPositionOriginalId: position => position.entryId ?? position.id,
        getDraftOriginalId: draft => draft.originalId,
        getDraftLocalId: draft => draft.localId,
        buildPositionFromDraft,
        isManualPosition: position =>
          (position.source as DataSource | undefined) === DataSource.MANUAL,
        isDraftDirty: manualIsDraftDirty,
        isEntryDeleted,
        shouldIncludeDraft: draft => {
          if (
            selectedEntities.length > 0 &&
            !selectedEntities.includes(draft.entityId)
          ) {
            return false
          }
          if (selectedPortfolios.length > 0) {
            return false
          }
          return true
        },
        getPositionKey: position => position.entryId ?? position.id,
        mergeDraftMetadata: (position, draft) => {
          if (draft.entityId && draft.entityId !== position.entityId) {
            return {
              ...position,
              entityId: draft.entityId,
              entity: draft.entityName,
            }
          }
          return position
        },
      }),
    [
      filteredFundPositions,
      fundDrafts,
      buildPositionFromDraft,
      manualIsDraftDirty,
      isEntryDeleted,
      selectedEntities,
      selectedPortfolios,
    ],
  )

  const displayPositions = useMemo(
    () => displayItems.map(item => item.position),
    [displayItems],
  )

  // Calculate chart data - map StockFundPosition to match chart expectations
  const chartData = useMemo(() => {
    const mappedPositions = displayPositions.map(position => ({
      ...position,
      symbol: position.name,
      currentValue: position.value,
    }))
    return calculateInvestmentDistribution(mappedPositions, "symbol")
  }, [displayPositions])

  const orbitBubbleData = useMemo<OrbitBubbleItem[]>(() => {
    if (fundsChartView !== "asset") return []
    const iconMap = new Map<string, string | null>()
    displayPositions.forEach(p => {
      if (!iconMap.has(p.name)) {
        iconMap.set(p.name, getIssuerIconPath(p.issuer) ?? null)
      }
    })
    return chartData.map(entry => ({
      ...entry,
      iconUrl: iconMap.get(entry.name) ?? null,
    }))
  }, [chartData, displayPositions, fundsChartView])

  // Inner donut (asset class split)
  const { assetTypeInnerData, assetTypeSplitPercentages } = useMemo(() => {
    if (!displayPositions.length) {
      return {
        assetTypeInnerData: [],
        assetTypeSplitPercentages: { equity: 0, fixed: 0 },
      }
    }

    const totals: Record<string, number> = {}
    let gapTotal = 0

    displayPositions.forEach(p => {
      const value = p.value || 0
      if (value <= 0) return
      if (!p.assetType) {
        gapTotal += value
        return
      }
      totals[p.assetType] = (totals[p.assetType] || 0) + value
    })

    const totalValue =
      Object.values(totals).reduce((acc, amount) => acc + amount, 0) + gapTotal

    const colorMap: Partial<Record<AssetType, string>> = {
      [AssetType.EQUITY]: "#ff7b7bff",
      [AssetType.FIXED_INCOME]: "#7db7ffff",
      [AssetType.MONEY_MARKET]: "#fde047ff",
      [AssetType.MIXED]: "#d8b4fcff",
      [AssetType.OTHER]: "#80ffacff",
    }

    const assetTypeLabels = (t.enums?.assetType || {}) as Record<string, string>

    const slices = Object.entries(totals).map(([rawType, value]) => ({
      name: assetTypeLabels[rawType] || rawType,
      value,
      color: colorMap[rawType as AssetType] || "#e5e7eb",
      percentage: totalValue > 0 ? (value / totalValue) * 100 : 0,
      rawType,
    }))

    if (gapTotal > 0) {
      slices.push({
        name: "",
        value: gapTotal,
        color: "transparent",
        percentage: totalValue > 0 ? (gapTotal / totalValue) * 100 : 0,
        rawType: "__GAP__",
        isGap: true,
      } as any)
    }

    const equityValue = totals[AssetType.EQUITY] || 0
    const fixedIncomeValue = totals[AssetType.FIXED_INCOME] || 0
    const moneyMarketValue = totals[AssetType.MONEY_MARKET] || 0
    const fixedAndMoneyMarketValue = fixedIncomeValue + moneyMarketValue
    const splitTotal = equityValue + fixedAndMoneyMarketValue

    const splitPercentages = {
      equity: splitTotal > 0 ? (equityValue / splitTotal) * 100 : 0,
      fixed: splitTotal > 0 ? (fixedAndMoneyMarketValue / splitTotal) * 100 : 0,
    }

    return {
      assetTypeInnerData: slices,
      assetTypeSplitPercentages: splitPercentages,
    }
  }, [displayPositions, t.enums])

  const assetTypeChartData = useMemo(() => {
    return assetTypeInnerData.filter(
      (entry: any) => !entry.isGap && entry.value > 0,
    )
  }, [assetTypeInnerData])

  const totalInitialInvestment = useMemo(() => {
    return displayPositions.reduce((sum, position) => {
      const rawInitialInvestment =
        position.initialInvestment != null
          ? position.initialInvestment
          : (position.shares || 0) * (position.price || 0)

      const converted =
        exchangeRates && position.currency !== settings.general.defaultCurrency
          ? convertCurrency(
              rawInitialInvestment,
              position.currency,
              settings.general.defaultCurrency,
              exchangeRates,
            )
          : rawInitialInvestment

      return sum + converted
    }, 0)
  }, [displayPositions, exchangeRates, settings.general.defaultCurrency])

  const totalValue = useMemo(() => {
    return displayPositions.reduce(
      (sum, position) => sum + (position.value || 0),
      0,
    )
  }, [displayPositions])

  const totalFundValue = useMemo(() => {
    return displayPositions.reduce(
      (sum, position) => sum + (position.value || 0),
      0,
    )
  }, [displayPositions])

  // refs map for scrolling/highlighting
  const itemRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const [sortBy, setSortBy] = useState<
    "amount" | "relativeGain" | "absoluteGain"
  >("amount")
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc")

  const toggleCardExpanded = useCallback((key: string) => {
    setExpandedCards(prev => ({ ...prev, [key]: !prev[key] }))
  }, [])

  const handleSliceClick = useCallback((slice: { name: string }) => {
    const ref = itemRefs.current[slice.name]
    if (ref) {
      ref.scrollIntoView({ behavior: "smooth", block: "center" })
      setHighlighted(slice.name)
      setTimeout(
        () => setHighlighted(prev => (prev === slice.name ? null : prev)),
        1500,
      )
    }
  }, [])

  const sortedDisplayItems = useMemo(
    () =>
      [...displayItems].sort((a, b) => {
        let aVal: number
        let bVal: number
        switch (sortBy) {
          case "relativeGain":
            aVal = a.position.change ?? 0
            bVal = b.position.change ?? 0
            break
          case "absoluteGain":
            aVal = a.position.gainLossAmount ?? 0
            bVal = b.position.gainLossAmount ?? 0
            break
          default:
            aVal = a.position.value || 0
            bVal = b.position.value || 0
        }
        return sortOrder === "desc" ? bVal - aVal : aVal - bVal
      }),
    [displayItems, sortBy, sortOrder],
  )

  const emptyPositionsTitle =
    selectedEntities.length > 0
      ? t.investments.noPositionsFound.replace(
          "{type}",
          lowercaseLabel(t.common.fundsInvestments, locale),
        )
      : t.investments.noInvestmentsRegistered

  const showDraftList = portfolioManual.isEditMode

  const handleAddPortfolioDraft = useCallback(() => {
    portfolioManual.beginCreate()
  }, [portfolioManual])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  const handleClearAllFilters = () => {
    setSelectedEntities([])
    setSelectedPortfolios([])
    setSelectedFund(null)
  }

  return (
    <motion.div
      variants={fadeListContainer}
      initial="hidden"
      animate="show"
      className="space-y-6"
    >
      <motion.div variants={fadeListItem} className="space-y-2">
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
              <h1 className="text-2xl font-bold">
                {t.common.fundsInvestments}
              </h1>
              <PinAssetButton
                assetId="funds"
                className="hidden md:inline-flex"
              />
              {sortedDisplayItems.length === 0 && (
                <CategoryGoalButton
                  onlyIfSet
                  productType={ProductType.FUND}
                  label={t.common.fundsInvestments}
                />
              )}
            </div>
          </div>
          <FundsCombinedControls
            className="flex justify-center sm:flex-row gap-2 sm:items-center sm:justify-end"
            fundsContext={fundsContext}
            portfolioContext={portfolioContext}
          />
        </div>
        <FundsCombinedEditBanner
          fundsContext={fundsContext}
          portfolioContext={portfolioContext}
        />
      </motion.div>

      <motion.div variants={fadeListItem}>
        <div className="flex flex-wrap items-center gap-4">
          <div className="flex min-w-64 flex-1 items-center gap-2">
            <div className="flex shrink-0 items-center gap-2 text-sm font-medium text-gray-700 dark:text-gray-300">
              <Filter size={16} />
              <span className="hidden sm:inline">
                {t.transactions.filters}:
              </span>
            </div>
            <div className="min-w-0 flex-1 sm:max-w-xs">
              <EntitySelector
                entities={filteredEntities}
                selectedEntityIds={selectedEntities}
                onSelectionChange={setSelectedEntities}
              />
            </div>
          </div>
          {portfolioOptions.length > 0 && (
            <div className="min-w-64 flex-1 sm:max-w-xs">
              <MultiSelect
                options={portfolioOptions}
                value={selectedPortfolios}
                onChange={setSelectedPortfolios}
                placeholder={(t.investments as any).portfolio}
              />
            </div>
          )}
          {(selectedEntities.length > 0 || selectedPortfolios.length > 0) && (
            <Button
              variant="outline"
              size="sm"
              onClick={handleClearAllFilters}
              className="flex shrink-0 items-center gap-2"
            >
              <FilterX size={16} />
              {t.transactions.clear}
            </Button>
          )}
        </div>
      </motion.div>

      {showDraftList ? (
        <motion.div variants={fadeListItem} initial="hidden" animate="show">
          <FundPortfolioDraftList
            manualDrafts={manualPortfolioDrafts}
            readOnlyPortfolios={readOnlyFundPortfolios}
            context={portfolioManual}
            isEditMode={portfolioManual.isEditMode}
            onAddPortfolio={handleAddPortfolioDraft}
            canAddPortfolio={portfolioManual.manualEntities.length > 0}
          />
        </motion.div>
      ) : null}

      <motion.div variants={fadeListItem}>
        {sortedDisplayItems.length === 0 ? (
          <>
            <Card className="hidden md:block overflow-hidden">
              <EmptyState
                iconNode={getIconForAssetType(ProductType.FUND, "h-5 w-5")}
                title={emptyPositionsTitle}
                className="py-16"
              />
            </Card>
            <EmptyState
              iconNode={getIconForAssetType(ProductType.FUND, "h-5 w-5")}
              title={emptyPositionsTitle}
              className="py-16 md:hidden"
            />
          </>
        ) : (
          <div className="space-y-6">
            <Card className="-mx-6 rounded-none border-x-0">
              <CardContent className="pt-6">
                <div className="grid gap-6 lg:grid-cols-2 lg:items-stretch">
                  <InvestmentDistributionChart
                    data={
                      fundsChartView === "asset"
                        ? chartData
                        : assetTypeChartData
                    }
                    title={t.common.distribution}
                    locale={locale}
                    currency={settings.general.defaultCurrency}
                    hideLegend
                    containerClassName="overflow-visible w-full"
                    variant="bare"
                    onSliceClick={
                      fundsChartView === "asset" ? handleSliceClick : undefined
                    }
                    toggleConfig={{
                      activeView: fundsChartView,
                      onViewChange: v =>
                        setFundsChartView(v as "asset" | "type"),
                      options: [
                        { value: "asset", label: t.investments.byAsset },
                        { value: "type", label: t.investments.byType },
                      ],
                    }}
                    centerContent={{
                      rawValue: totalValue,
                      gainPercentage:
                        totalInitialInvestment > 0
                          ? ((totalValue - totalInitialInvestment) /
                              totalInitialInvestment) *
                            100
                          : undefined,
                      badgeText:
                        fundsChartView === "type" &&
                        assetTypeSplitPercentages.equity +
                          assetTypeSplitPercentages.fixed >
                          0
                          ? `${Math.round(assetTypeSplitPercentages.equity)} / ${Math.round(assetTypeSplitPercentages.fixed)}`
                          : undefined,
                      infoRows: [
                        {
                          label: t.dashboard.totalValue,
                          value: formatCurrency(
                            totalValue,
                            locale,
                            settings.general.defaultCurrency,
                          ),
                        },
                        ...(totalInitialInvestment > 0
                          ? [
                              {
                                label: t.dashboard.investedAmount,
                                value: formatCurrency(
                                  totalInitialInvestment,
                                  locale,
                                  settings.general.defaultCurrency,
                                ),
                              },
                              {
                                label: t.investments.sortAbsoluteGain,
                                value: `${totalValue - totalInitialInvestment >= 0 ? "+" : ""}${formatCurrency(
                                  totalValue - totalInitialInvestment,
                                  locale,
                                  settings.general.defaultCurrency,
                                )}`,
                                valueClassName:
                                  totalValue - totalInitialInvestment >= 0
                                    ? "text-green-500"
                                    : "text-red-500",
                              },
                            ]
                          : []),
                      ],
                    }}
                    headerAction={
                      <CategoryGoalButton
                        filtered={
                          selectedEntities.length > 0 ||
                          selectedPortfolios.length > 0
                        }
                        productType={ProductType.FUND}
                        label={t.common.fundsInvestments}
                      />
                    }
                    badges={[
                      {
                        icon: <Layers className="h-3 w-3" />,
                        value: `${sortedDisplayItems.length} ${sortedDisplayItems.length === 1 ? t.investments.asset : t.investments.assets}`,
                      },
                    ]}
                    orbitBubbles={orbitBubbleData}
                  />
                  <div ref={evolutionRef} className="min-w-0">
                    <InvestmentEvolutionTimeline
                      query={gainsQuery}
                      currency={settings.general.defaultCurrency}
                      className="h-full"
                      supportsBenchmark
                      expanded={isEvolutionExpanded}
                      onExpandedChange={setIsEvolutionExpanded}
                      titleAddon={
                        selectedFund && (
                          <button
                            type="button"
                            onClick={() => setSelectedFund(null)}
                            aria-label={t.investments.showAllFunds}
                            title={t.investments.showAllFunds}
                            data-testid="selected-fund-chip"
                            className="inline-flex max-w-full lg:max-w-[12rem] items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20"
                          >
                            <span className="truncate">
                              {selectedFund.name}
                            </span>
                            <X className="h-3 w-3 shrink-0" />
                          </button>
                        )
                      }
                    />
                  </div>
                </div>
              </CardContent>
            </Card>

            <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap">
              <span className="text-xs sm:text-sm text-muted-foreground flex items-center gap-1">
                <ArrowUpDown size={14} />
                <span className="hidden min-[400px]:inline">
                  {t.investments.sortBy}
                </span>
              </span>
              <div className="flex items-center bg-muted rounded-lg p-1">
                {(
                  [
                    { value: "amount", label: t.investments.sortAmount },
                    {
                      value: "relativeGain",
                      label: t.investments.sortRelativeGain,
                    },
                    {
                      value: "absoluteGain",
                      label: t.investments.sortAbsoluteGain,
                    },
                  ] as const
                ).map(option => (
                  <button
                    key={option.value}
                    onClick={() => setSortBy(option.value)}
                    className={`px-2 py-1 sm:px-3 sm:py-1.5 text-xs sm:text-sm font-medium rounded-md transition-all ${
                      sortBy === option.value
                        ? "bg-background text-foreground shadow-sm"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
              <button
                onClick={() =>
                  setSortOrder(sortOrder === "asc" ? "desc" : "asc")
                }
                className="p-1 sm:p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-all"
                aria-label={
                  sortOrder === "asc" ? "Sort descending" : "Sort ascending"
                }
              >
                {sortOrder === "asc" ? (
                  <ArrowUpNarrowWide size={16} />
                ) : (
                  <ArrowDownWideNarrow size={16} />
                )}
              </button>
              <FindAllDividendsButton
                drafts={sortedDisplayItems.map(item => item.manualDraft)}
                holdings={holdings}
              />
            </div>

            {/* Positions List */}
            <div className="space-y-4">
              {sortedDisplayItems.map(item => {
                const { position, manualDraft, isManual, isDirty } = item
                const identifier = position.name || position.symbol || item.key

                const percentageOfFunds =
                  totalFundValue > 0
                    ? ((position.value || 0) / totalFundValue) * 100
                    : 0

                const distributionEntry = chartData.find(
                  c => c.name === (position.name || position.symbol),
                )
                const borderColor = distributionEntry?.color || "transparent"
                const isHighlighted = highlighted === identifier

                const highlightClass = isDirty
                  ? "ring-2 ring-offset-0 ring-blue-400/60 dark:ring-blue-500/40"
                  : isHighlighted
                    ? "ring-2 ring-offset-0 ring-primary"
                    : ""

                const showActions = isManual

                const infoSheetUrl = position.infoSheetUrl?.trim()
                const isExpanded = expandedCards[item.key] ?? false
                const isFundSelected =
                  selectedFund?.key === getFundAssetKey(position)

                const rawShares = position.shares
                const numericShares =
                  rawShares !== undefined && rawShares !== null
                    ? Number(rawShares)
                    : null
                const formattedShares =
                  numericShares !== null && !Number.isNaN(numericShares)
                    ? numericShares.toLocaleString(locale)
                    : null
                const sharesLabelSource = t.investments.shares || ""
                const sharesLabel = sharesLabelSource
                  ? sharesLabelSource.toLocaleLowerCase(locale)
                  : ""

                const rawPrice = position.price
                const formattedAvgBuyPrice =
                  rawPrice !== undefined && rawPrice !== null
                    ? formatCurrency(
                        rawPrice,
                        locale,
                        position.currency,
                        undefined,
                        { narrowSymbol: true },
                      )
                    : null

                const marketPricePerShare =
                  numericShares != null &&
                  numericShares > 0 &&
                  position.originalValue
                    ? Math.round(
                        (position.originalValue / numericShares) * 10000,
                      ) / 10000
                    : null
                const formattedMarketPrice =
                  marketPricePerShare != null
                    ? formatCurrency(
                        marketPricePerShare,
                        locale,
                        position.currency,
                        undefined,
                        { narrowSymbol: true },
                      )
                    : null

                const eachLabelSource = t.common.each || ""
                const eachLabel = eachLabelSource
                  ? eachLabelSource.toLocaleLowerCase(locale)
                  : ""

                const issuerIcon = getIssuerIconPath(position.issuer)

                return (
                  <Card
                    key={item.key}
                    ref={el => {
                      if (identifier) {
                        itemRefs.current[identifier] = el
                      }
                    }}
                    className={cn(
                      "relative border-l-4 transition-all overflow-hidden",
                      highlightClass,
                    )}
                    style={{ borderLeftColor: borderColor }}
                  >
                    {!isExpanded && (
                      <AssetGoalBar
                        productType={ProductType.FUND}
                        assetKey={getFundAssetKey(position)}
                        assetName={position.name}
                      />
                    )}
                    <div
                      className="relative flex items-start justify-between gap-3 p-4 cursor-pointer transition-colors hover:bg-accent/40"
                      onClick={e => {
                        const target = e.target as HTMLElement
                        if (target.closest("[data-no-expand]")) return
                        if (isExpanded && target.closest("[data-source-badge]"))
                          return
                        toggleCardExpanded(item.key)
                      }}
                      onKeyDown={e => {
                        if (e.target !== e.currentTarget) return
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault()
                          toggleCardExpanded(item.key)
                        }
                      }}
                      role="button"
                      tabIndex={0}
                      aria-expanded={isExpanded}
                    >
                      {issuerIcon ? (
                        <img
                          src={issuerIcon}
                          alt={position.issuer!}
                          className="hidden sm:block h-9 w-9 rounded-md object-contain shrink-0 self-center"
                        />
                      ) : (
                        <div className="hidden sm:flex h-9 w-9 rounded-md bg-muted items-center justify-center shrink-0 self-center">
                          <BarChart3 className="h-5 w-5 text-muted-foreground" />
                        </div>
                      )}
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <h3 className="flex items-center gap-1.5 text-base sm:text-lg font-semibold leading-tight">
                          {issuerIcon ? (
                            <img
                              src={issuerIcon}
                              alt={position.issuer!}
                              className="sm:hidden h-5 w-5 rounded-sm object-contain shrink-0"
                            />
                          ) : (
                            <BarChart3 className="sm:hidden h-5 w-5 text-muted-foreground shrink-0" />
                          )}
                          <span>{position.name}</span>
                        </h3>
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {position.assetType && (
                            <span
                              className={cn(
                                "text-[0.7rem] inline-flex items-center rounded-full px-2 py-0.5 font-medium",
                                getAssetTypeBadgeClass(position.assetType) ||
                                  "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100",
                              )}
                            >
                              {(t.enums?.assetType as any)?.[
                                position.assetType
                              ] || position.assetType}
                            </span>
                          )}
                          {position.fundType &&
                            position.fundType !== FundType.MUTUAL_FUND && (
                              <span
                                className={cn(
                                  "text-[0.7rem] inline-flex items-center rounded-full px-2 py-0.5 font-medium",
                                  position.fundType === FundType.PRIVATE_EQUITY
                                    ? "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300"
                                    : "bg-indigo-100 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-300",
                                )}
                              >
                                {(t.enums?.fundType as any)?.[
                                  position.fundType
                                ] || position.fundType}
                              </span>
                            )}
                          {position.entity && (
                            <button
                              type="button"
                              data-no-expand
                              onClick={() => {
                                const candidateId =
                                  typeof position.entityId === "string"
                                    ? position.entityId
                                    : ""
                                if (
                                  !candidateId ||
                                  candidateId.startsWith("new-")
                                )
                                  return
                                const isValid = filteredEntities.some(
                                  e => e.id === candidateId,
                                )
                                if (!isValid) return
                                setSelectedEntities(prev =>
                                  prev.includes(candidateId)
                                    ? prev
                                    : [...prev, candidateId],
                                )
                              }}
                              className={cn(
                                "px-2 py-0.5 rounded-full text-xs font-semibold transition-colors hover:opacity-80 focus:outline-none focus:ring-2 focus:ring-offset-0 focus:ring-primary",
                                getColorForName(position.entity),
                              )}
                            >
                              {position.entity}
                            </button>
                          )}
                          {position.portfolioName && (
                            <button
                              type="button"
                              data-no-expand
                              onClick={() => {
                                setSelectedPortfolios(prev =>
                                  prev.includes(position.portfolioName!)
                                    ? prev
                                    : [...prev, position.portfolioName!],
                                )
                              }}
                              className="text-xs inline-flex items-center rounded-full bg-secondary px-2 py-0.5 font-medium transition-colors hover:opacity-80 focus:outline-none focus:ring-2 focus:ring-offset-0 focus:ring-primary"
                            >
                              {position.portfolioName}
                            </button>
                          )}
                          {position.source &&
                            position.source !== DataSource.REAL && (
                              <SourceBadge
                                source={position.source}
                                title={t.management?.source}
                                className="text-[0.65rem]"
                                onClick={() => {
                                  if (!fundsContext.isEditMode)
                                    fundsContext.enterEditMode()
                                  if (!portfolioContext.isEditMode)
                                    portfolioContext.enterEditMode()
                                }}
                              />
                            )}
                          {isDirty && (
                            <span className="text-[0.65rem] font-semibold text-blue-600 dark:text-blue-400">
                              {manualTranslate("management.unsavedChanges")}
                            </span>
                          )}
                        </div>
                        {(formattedShares || formattedMarketPrice) && (
                          <div className="text-xs text-muted-foreground flex items-center gap-1">
                            {formattedShares && (
                              <span className="font-semibold">
                                <Sensitive>{formattedShares}</Sensitive>
                              </span>
                            )}
                            {formattedShares && formattedMarketPrice && (
                              <span className="text-muted-foreground/50">
                                ×
                              </span>
                            )}
                            {formattedMarketPrice && (
                              <span>{formattedMarketPrice}</span>
                            )}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <div className="text-right space-y-0.5">
                          <div className="text-base sm:text-lg font-semibold leading-tight">
                            <Sensitive>
                              <FormattedMarketValue
                                value={
                                  position.formattedOriginalValue ||
                                  position.formattedValue
                                }
                                locale={locale}
                              />
                            </Sensitive>
                          </div>
                          {position.currency !==
                            settings.general.defaultCurrency && (
                            <div className="text-xs text-muted-foreground">
                              <Sensitive>{position.formattedValue}</Sensitive>
                            </div>
                          )}
                          <div className="mt-1">
                            <InvestmentPerformanceIndicator
                              value={position.change}
                              locale={locale}
                              className="justify-end"
                            />
                          </div>
                        </div>
                        <ChevronDown
                          className={cn(
                            "hidden sm:block h-4 w-4 text-muted-foreground transition-transform duration-200",
                            isExpanded && "rotate-180",
                          )}
                        />
                      </div>
                      <ChevronDown
                        className={cn(
                          "sm:hidden absolute bottom-3 right-3 h-4 w-4 text-muted-foreground transition-transform duration-200",
                          isExpanded && "rotate-180",
                        )}
                      />
                    </div>
                    <AnimatePresence initial={false}>
                      {isExpanded && (
                        <motion.div
                          key="expanded"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={{ duration: 0.2, ease: "easeInOut" }}
                          className="overflow-hidden"
                        >
                          <div className="px-4 pb-4">
                            <div className="border-t border-border/50 pt-3 space-y-3">
                              <div className="grid grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-x-4 sm:gap-x-6 gap-y-2.5 text-sm">
                                {(formattedShares || formattedMarketPrice) && (
                                  <div className="col-span-2 sm:col-span-1">
                                    <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                      {t.investments.shares}
                                    </div>
                                    <div className="flex flex-wrap items-center gap-1 text-foreground">
                                      {formattedShares && (
                                        <>
                                          <span>
                                            <Sensitive>
                                              {formattedShares}
                                            </Sensitive>
                                          </span>
                                          {sharesLabel && (
                                            <span className="text-muted-foreground">
                                              {sharesLabel}
                                            </span>
                                          )}
                                        </>
                                      )}
                                      {formattedMarketPrice && (
                                        <span className="inline-flex items-center gap-1 whitespace-nowrap">
                                          {formattedShares && (
                                            <span className="text-muted-foreground">
                                              ×
                                            </span>
                                          )}
                                          <span>{formattedMarketPrice}</span>
                                          {formattedShares && eachLabel && (
                                            <span className="text-muted-foreground">
                                              {eachLabel}
                                            </span>
                                          )}
                                        </span>
                                      )}
                                    </div>
                                    {formattedAvgBuyPrice && (
                                      <div className="text-xs text-muted-foreground mt-0.5">
                                        {t.investments.averageBuyPrice}:{" "}
                                        <span className="text-foreground">
                                          <Sensitive>
                                            {formattedAvgBuyPrice}
                                          </Sensitive>
                                        </span>
                                      </div>
                                    )}
                                  </div>
                                )}
                                {position.isin?.trim() && (
                                  <div>
                                    <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                      {t.investments.isin}
                                    </div>
                                    <CopyableValue
                                      value={position.isin.trim()}
                                    />
                                  </div>
                                )}
                                {position.issuer && (
                                  <div>
                                    <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                      {t.investments.issuer}
                                    </div>
                                    <div className="text-foreground text-sm">
                                      {position.issuer}
                                    </div>
                                  </div>
                                )}
                                {position.formattedGainLossAmount && (
                                  <div>
                                    <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                      {t.investments.sortAbsoluteGain}
                                    </div>
                                    <div
                                      className={cn(
                                        "font-medium",
                                        position.change >= 0
                                          ? "text-green-500"
                                          : "text-red-500",
                                      )}
                                    >
                                      <Sensitive>
                                        {position.formattedGainLossAmount}
                                      </Sensitive>
                                    </div>
                                  </div>
                                )}
                                <div>
                                  <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                    {t.investments.ofInvestmentType.replace(
                                      "{type}",
                                      lowercaseLabel(t.common.funds, locale),
                                    )}
                                  </div>
                                  <div className="font-medium text-blue-600 dark:text-blue-400">
                                    <Sensitive>
                                      {percentageOfFunds.toFixed(1)}%
                                    </Sensitive>
                                  </div>
                                </div>
                              </div>
                              <AssetGoalSummary
                                title={t.goals.goal}
                                className="sm:max-w-sm"
                                productType={ProductType.FUND}
                                assetKey={getFundAssetKey(position)}
                                assetName={position.name}
                              />
                              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                                {infoSheetUrl && (
                                  <a
                                    href={infoSheetUrl}
                                    target="_blank"
                                    rel="noreferrer noopener"
                                    data-no-expand
                                    className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline transition-colors"
                                  >
                                    <ExternalLink className="h-3.5 w-3.5" />
                                    {t.investments.openInfoSheet}
                                  </a>
                                )}
                                <button
                                  type="button"
                                  onClick={() =>
                                    handleViewFundEvolution(position)
                                  }
                                  aria-pressed={isFundSelected}
                                  data-testid="fund-evolution-button"
                                  className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline transition-colors"
                                >
                                  <LineChart className="h-3.5 w-3.5" />
                                  {isFundSelected
                                    ? t.investments.showAllFunds
                                    : t.investments.viewEvolution}
                                </button>
                                <AssetGoalLink
                                  productType={ProductType.FUND}
                                  assetKey={getFundAssetKey(position)}
                                  assetName={position.name}
                                />
                              </div>
                              {showActions && (
                                <div
                                  className="pt-2 border-t border-border/30"
                                  data-no-expand
                                >
                                  {(() => {
                                    // edit and delete share the row of the trade actions
                                    const positionActions = (
                                      <ManualPositionActions
                                        onEdit={() => {
                                          if (manualDraft?.originalId) {
                                            editByOriginalId(
                                              manualDraft.originalId,
                                            )
                                          } else if (manualDraft) {
                                            editByLocalId(manualDraft.localId)
                                          } else if (item.originalId) {
                                            editByOriginalId(item.originalId)
                                          }
                                        }}
                                        onDelete={() => {
                                          if (
                                            manualDraft?.originalId &&
                                            !isDirty &&
                                            holdings.openDelete(manualDraft)
                                          ) {
                                            return
                                          }
                                          if (manualDraft?.originalId) {
                                            deleteByOriginalId(
                                              manualDraft.originalId,
                                            )
                                          } else if (manualDraft) {
                                            deleteByLocalId(manualDraft.localId)
                                          } else if (item.originalId) {
                                            deleteByOriginalId(item.originalId)
                                          }
                                        }}
                                      />
                                    )
                                    return manualDraft?.originalId &&
                                      !isDirty ? (
                                      <HoldingRowActions
                                        transactionIds={holdings.transactionsOf(
                                          manualDraft.originalId,
                                        )}
                                        transactionsLink={holdings.transactionsLinkOf(
                                          manualDraft,
                                        )}
                                        canCompleteHistory={holdings.canCompleteHistoryOf(
                                          manualDraft.originalId,
                                        )}
                                        blocked={holdings.blocked}
                                        onBuy={() =>
                                          holdings.openTrade(manualDraft, "BUY")
                                        }
                                        onSell={() =>
                                          holdings.openTrade(
                                            manualDraft,
                                            "SELL",
                                          )
                                        }
                                        onCompleteHistory={() =>
                                          holdings.openHistory(manualDraft)
                                        }
                                        onFindDividends={() =>
                                          holdings.openDividends([manualDraft])
                                        }
                                        trailing={positionActions}
                                      />
                                    ) : (
                                      <div className="flex justify-end gap-0.5">
                                        {positionActions}
                                      </div>
                                    )
                                  })()}
                                </div>
                              )}
                            </div>
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </Card>
                )
              })}
            </div>
          </div>
        )}
      </motion.div>
      {holdings.dialogs}
    </motion.div>
  )
}

export default function FundsInvestmentPage() {
  return (
    <ManualPositionsManager asset="funds">
      <FundsContextBridge />
    </ManualPositionsManager>
  )
}

function FundsContextBridge() {
  const fundsContext = useManualPositions()
  return (
    <ManualPositionsManager asset="fundPortfolios">
      <PortfolioContextBridge fundsContext={fundsContext} />
    </ManualPositionsManager>
  )
}

function PortfolioContextBridge({
  fundsContext,
}: {
  fundsContext: ManualPositionsContextValue
}) {
  const portfolioContext = useManualPositions()
  return (
    <FundsInvestmentPageContent
      fundsContext={fundsContext}
      portfolioContext={portfolioContext}
    />
  )
}

function useFundsCombinedActions(
  fundsContext: ManualPositionsContextValue,
  portfolioContext: ManualPositionsContextValue,
) {
  const { refreshEntity, refreshData } = useFinancialData()
  const { showToast, fetchEntities } = useAppContext()
  const showTransactionChangesToast = useTransactionChangesToast()
  const combinedIsEditMode =
    fundsContext.isEditMode || portfolioContext.isEditMode
  const combinedIsQuickMode =
    fundsContext.isQuickMode && portfolioContext.isQuickMode
  const combinedHasChanges =
    fundsContext.hasLocalChanges || portfolioContext.hasLocalChanges
  const combinedIsSaving = fundsContext.isSaving || portfolioContext.isSaving

  const handleEnterEdit = useCallback(() => {
    if (!fundsContext.isEditMode) {
      fundsContext.enterEditMode()
    }
    if (!portfolioContext.isEditMode) {
      portfolioContext.enterEditMode()
    }
  }, [fundsContext, portfolioContext])

  const handleAddFundDraft = useCallback(() => {
    fundsContext.beginCreate()
  }, [fundsContext])

  const handleCancel = useCallback(() => {
    if (portfolioContext.isEditMode) {
      portfolioContext.requestCancel()
    }
    if (fundsContext.isEditMode) {
      fundsContext.requestCancel()
    }
  }, [fundsContext, portfolioContext])

  const handleSave = useCallback(async () => {
    if (combinedIsSaving || !combinedHasChanges) {
      return
    }

    const fundPayloads = fundsContext.collectSavePayload()
    const portfolioPayloads = portfolioContext.collectSavePayload()

    const aggregated = new Map<string, AggregatedManualSave>()

    const ensureRecord = (entityId: string): AggregatedManualSave => {
      const existing = aggregated.get(entityId)
      if (existing) {
        return existing
      }
      const created: AggregatedManualSave = {
        products: {} as PartialProductPositions,
        isNewEntity: false,
        newEntityName: null,
        linkedPortfolioIds: new Set<string>(),
        discardTransactionsOf: [],
        entriesAddedByMistake: [],
      }
      aggregated.set(entityId, created)
      return created
    }

    const updateMetadata = (
      record: AggregatedManualSave,
      entityId: string,
      payload: {
        isNewEntity: boolean
        newEntityName?: string | null
        entries: { draft: ManualPositionDraft<any> }[]
      },
    ) => {
      if (
        payload.isNewEntity ||
        payload.entries.some(entry => entry.draft.isNewEntity) ||
        (typeof entityId === "string" && entityId.startsWith("new-"))
      ) {
        record.isNewEntity = true
      }

      if (!record.newEntityName) {
        const candidateName =
          payload.newEntityName?.trim() ||
          payload.entries
            .map(entry =>
              (
                entry.draft.newEntityName ??
                entry.draft.entityName ??
                ""
              ).trim(),
            )
            .find(name => name.length > 0) ||
          null
        if (candidateName) {
          record.newEntityName = candidateName
        }
      }
    }

    fundPayloads.forEach((group, entityId) => {
      const record = ensureRecord(entityId)
      updateMetadata(record, entityId, {
        isNewEntity: group.isNewEntity,
        newEntityName: group.newEntityName,
        entries: group.entries as any,
      })
      record.discardTransactionsOf.push(...(group.discardTransactionsOf ?? []))
      record.entriesAddedByMistake.push(...(group.entriesAddedByMistake ?? []))

      group.entries.forEach(({ draft, payload }) => {
        const draftPortfolioId =
          typeof draft.portfolio?.id === "string"
            ? draft.portfolio.id.trim()
            : ""
        if (draftPortfolioId) {
          record.linkedPortfolioIds.add(draftPortfolioId)
        }
        const payloadPortfolioId =
          typeof payload.portfolio?.id === "string"
            ? payload.portfolio.id.trim()
            : ""
        if (payloadPortfolioId) {
          record.linkedPortfolioIds.add(payloadPortfolioId)
        }
      })

      const entries = group.entries.map(({ payload, draft }) => {
        const entry = { ...payload }
        if (!draft.originalId) {
          const nextId =
            typeof entry.id === "string" && entry.id.trim() !== ""
              ? entry.id.trim()
              : null
          return { ...entry, id: nextId }
        }
        return entry
      })

      ;(record.products as PartialProductPositions)[group.productType] = {
        entries: entries as any,
      } as any
    })

    portfolioPayloads.forEach((group, entityId) => {
      const record = ensureRecord(entityId)
      updateMetadata(record, entityId, {
        isNewEntity: group.isNewEntity,
        newEntityName: group.newEntityName,
        entries: group.entries as any,
      })

      const entries = group.entries.map(({ payload, draft }) => {
        const entry = { ...payload }
        if (!draft.originalId) {
          const resolvedId = typeof entry.id === "string" ? entry.id.trim() : ""
          if (!resolvedId || !record.linkedPortfolioIds.has(resolvedId)) {
            return { ...entry, id: null }
          }
          return { ...entry, id: resolvedId }
        }
        return entry
      })

      ;(record.products as PartialProductPositions)[group.productType] = {
        entries: entries as any,
      } as any
    })

    if (aggregated.size === 0) {
      fundsContext.handleExternalSaveSuccess()
      portfolioContext.handleExternalSaveSuccess()
      return
    }

    fundsContext.setSavingState(true)
    portfolioContext.setSavingState(true)

    try {
      const requestPromises: Promise<ManualTransactionChanges | null>[] = []
      let missingNewEntityName = false
      let createdNewEntity = false

      aggregated.forEach(
        (
          {
            products,
            isNewEntity,
            newEntityName,
            discardTransactionsOf,
            entriesAddedByMistake,
          },
          entityId,
        ) => {
          const treatAsNewEntity =
            isNewEntity ||
            (typeof entityId === "string" && entityId.startsWith("new-"))

          const hasEntries = Object.values(products).some(product => {
            const entries = (product as { entries?: any[] } | undefined)
              ?.entries
            return Array.isArray(entries) && entries.length > 0
          })

          if (treatAsNewEntity && !hasEntries) {
            return
          }

          const requestPayload: UpdatePositionRequest = {
            products,
          }
          if (discardTransactionsOf.length > 0) {
            requestPayload.discard_transactions_of = discardTransactionsOf
          }
          if (entriesAddedByMistake.length > 0) {
            requestPayload.entries_added_by_mistake = entriesAddedByMistake
          }

          if (treatAsNewEntity) {
            const trimmedName = newEntityName?.trim()
            if (!trimmedName) {
              missingNewEntityName = true
              return
            }
            requestPayload.new_entity_name = trimmedName
            createdNewEntity = true
          } else {
            requestPayload.entity_id = entityId
          }

          requestPromises.push(
            saveManualPositions(requestPayload).then(async response => {
              if (requestPayload.entity_id) {
                await refreshEntity(requestPayload.entity_id)
              }
              return response?.transactions ?? null
            }),
          )
        },
      )

      if (missingNewEntityName) {
        showToast(
          fundsContext.translate("management.manualPositions.toasts.saveError"),
          "error",
        )
        return
      }

      if (requestPromises.length === 0) {
        fundsContext.handleExternalSaveSuccess()
        portfolioContext.handleExternalSaveSuccess()
        return
      }

      const responses = await Promise.all(requestPromises)
      const transactionChanges: ManualTransactionChanges = {
        created: [],
        updated: [],
        deleted: [],
      }
      responses.forEach(changes => {
        if (!changes) return
        transactionChanges.created.push(...changes.created)
        transactionChanges.updated.push(...changes.updated)
        transactionChanges.deleted.push(...changes.deleted)
      })

      if (createdNewEntity) {
        await fetchEntities()
        await refreshData()
      }

      fundsContext.handleExternalSaveSuccess()
      portfolioContext.handleExternalSaveSuccess()
      showTransactionChangesToast(
        fundsContext.translate("management.manualPositions.toasts.saveSuccess"),
        transactionChanges,
      )
    } catch (error) {
      console.error("Error saving manual funds and portfolios", error)
      showToast(
        fundsContext.translate("management.manualPositions.toasts.saveError"),
        "error",
      )
    } finally {
      fundsContext.setSavingState(false)
      portfolioContext.setSavingState(false)
    }
  }, [
    combinedHasChanges,
    combinedIsSaving,
    fundsContext,
    portfolioContext,
    refreshEntity,
    fetchEntities,
    refreshData,
    showToast,
    showTransactionChangesToast,
  ])

  return {
    combinedIsEditMode,
    combinedIsQuickMode,
    combinedHasChanges,
    combinedIsSaving,
    handleEnterEdit,
    handleAddFundDraft,
    handleCancel,
    handleSave,
  }
}

function FundsCombinedControls({
  className,
  fundsContext,
  portfolioContext,
}: {
  className?: string
  fundsContext: ManualPositionsContextValue
  portfolioContext: ManualPositionsContextValue
}) {
  const { combinedIsEditMode, handleAddFundDraft, handleEnterEdit } =
    useFundsCombinedActions(fundsContext, portfolioContext)

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      <Button
        variant="default"
        size="sm"
        onClick={handleAddFundDraft}
        className="flex items-center gap-2"
      >
        <Plus className="h-3.5 w-3.5" />
        <span className="hidden sm:inline">{fundsContext.addLabel}</span>
      </Button>
      {!combinedIsEditMode && (
        <Button
          variant="default"
          size="sm"
          onClick={handleEnterEdit}
          className="flex items-center gap-2"
        >
          <Pencil className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{fundsContext.editLabel}</span>
        </Button>
      )}
      {combinedIsEditMode && fundsContext.isQuickMode && (
        <Button
          variant="default"
          size="sm"
          onClick={() => {
            fundsContext.requestCancel()
            portfolioContext.requestCancel()
          }}
          disabled={fundsContext.isSaving || portfolioContext.isSaving}
          className="flex items-center gap-2"
        >
          <Check className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{fundsContext.doneLabel}</span>
        </Button>
      )}
    </div>
  )
}

function FundsCombinedEditBanner({
  fundsContext,
  portfolioContext,
}: {
  fundsContext: ManualPositionsContextValue
  portfolioContext: ManualPositionsContextValue
}) {
  const {
    combinedIsEditMode,
    combinedIsQuickMode,
    combinedHasChanges,
    combinedIsSaving,
    handleCancel,
    handleSave,
  } = useFundsCombinedActions(fundsContext, portfolioContext)

  if (!combinedIsEditMode || combinedIsQuickMode) {
    return null
  }

  return (
    <div className="flex items-center gap-3 rounded-lg border border-blue-400/50 bg-blue-50 px-3 py-2 dark:border-blue-500/40 dark:bg-blue-950/40">
      <div className="flex items-center gap-2 min-w-0">
        <div className="relative flex-shrink-0">
          <Pencil className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
        </div>
        <span className="text-sm font-medium text-blue-700 dark:text-blue-300 truncate">
          {fundsContext.translate("common.editing")}
        </span>
        {!combinedIsQuickMode && combinedHasChanges && (
          <>
            <span className="text-blue-300 dark:text-blue-600">·</span>
            <span className="text-xs text-blue-600/80 dark:text-blue-400/80 truncate hidden sm:inline">
              {fundsContext.translate("management.unsavedChanges")}
            </span>
            <span className="relative flex h-2 w-2 flex-shrink-0 sm:hidden">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-75" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-blue-500" />
            </span>
          </>
        )}
      </div>
      <div className="ml-auto flex items-center gap-1.5 flex-shrink-0">
        {combinedIsQuickMode ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={handleCancel}
            disabled={combinedIsSaving}
            className="h-7 px-2 text-xs bg-white text-foreground hover:bg-gray-100 dark:bg-white/90 dark:text-gray-900 dark:hover:bg-white"
          >
            <Check className="h-3 w-3" />
            <span className="hidden sm:inline ml-1">
              {fundsContext.doneLabel}
            </span>
          </Button>
        ) : (
          <>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleCancel}
              disabled={combinedIsSaving}
              className="h-7 px-2 text-xs bg-white text-foreground hover:bg-gray-100 dark:bg-white/90 dark:text-gray-900 dark:hover:bg-white"
            >
              <X className="h-3 w-3" />
              <span className="hidden sm:inline ml-1">
                {fundsContext.cancelLabel}
              </span>
            </Button>
            <Button
              data-testid="save-positions"
              size="sm"
              onClick={handleSave}
              disabled={combinedIsSaving || !combinedHasChanges}
              className="h-7 px-2.5 text-xs bg-white text-foreground hover:bg-gray-100 dark:bg-white/90 dark:text-gray-900 dark:hover:bg-white disabled:opacity-40"
            >
              {combinedIsSaving ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Save className="h-3 w-3" />
              )}
              <span className="hidden sm:inline ml-1">
                {fundsContext.saveLabel}
              </span>
            </Button>
          </>
        )}
      </div>
    </div>
  )
}

function FundPortfolioDraftList({
  manualDrafts,
  readOnlyPortfolios,
  context,
  isEditMode,
  onAddPortfolio,
  canAddPortfolio,
}: {
  manualDrafts: ManualPositionDraft<FundPortfolio>[]
  readOnlyPortfolios: ReadOnlyFundPortfolioItem[]
  context: ManualPositionsContextValue
  isEditMode: boolean
  onAddPortfolio: () => void
  canAddPortfolio: boolean
}) {
  const translate = context.translate
  const manualEntities = context.manualEntities
  const [isExpanded, setIsExpanded] = useState(false)

  const manualItems = useMemo(
    () =>
      [...manualDrafts].sort((a, b) => {
        if (a.entityName !== b.entityName) {
          return a.entityName.localeCompare(b.entityName, undefined, {
            sensitivity: "base",
          })
        }
        const nameA = a.name?.trim() || ""
        const nameB = b.name?.trim() || ""
        return nameA.localeCompare(nameB, undefined, {
          sensitivity: "base",
        })
      }),
    [manualDrafts],
  )

  const hasManual = manualItems.length > 0
  const hasReadOnly = readOnlyPortfolios.length > 0
  const totalCount = manualItems.length + readOnlyPortfolios.length

  if (!isEditMode) {
    return null
  }

  const renderSourceBadge = (source: DataSource | null | undefined) => {
    if (!source) return null
    if (source !== DataSource.MANUAL && source !== DataSource.SHEETS) {
      return null
    }

    return (
      <SourceBadge source={source} className="shrink-0">
        {translate(`enums.dataSource.${source}`)}
      </SourceBadge>
    )
  }

  return (
    <div className="rounded-md border border-primary/30 bg-primary/5 dark:border-primary/40 dark:bg-primary/10">
      <div className="flex w-full items-center justify-between gap-3 px-4 py-3">
        <div
          role="button"
          tabIndex={0}
          onClick={() => setIsExpanded(prev => !prev)}
          onKeyDown={e => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault()
              setIsExpanded(prev => !prev)
            }
          }}
          className="flex items-center gap-2 min-w-0 cursor-pointer"
        >
          <ChevronDown
            size={16}
            className={cn(
              "shrink-0 text-primary transition-transform duration-200",
              isExpanded && "rotate-180",
            )}
          />
          <span className="text-sm font-semibold text-primary truncate">
            {translate(
              "management.manualPositions.fundPortfolios.quickDrafts.title",
            )}
          </span>
          {totalCount > 0 && (
            <Badge variant="secondary" className="shrink-0 text-xs">
              {totalCount}
            </Badge>
          )}
        </div>
        <Button
          variant="default"
          size="sm"
          onClick={e => {
            e.stopPropagation()
            onAddPortfolio()
            setIsExpanded(true)
          }}
          disabled={!canAddPortfolio}
          className="flex items-center gap-2 shrink-0"
        >
          <Plus className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">{translate("common.add")}</span>
        </Button>
      </div>
      <AnimatePresence initial={false}>
        {isExpanded && (hasManual || hasReadOnly) && (
          <motion.div
            key="portfolio-list"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.2, ease: "easeInOut" }}
            className="overflow-hidden"
          >
            <div className="px-4 pb-4 space-y-2">
              {manualItems.map(draft => {
                const name =
                  draft.name?.trim() || translate("common.notAvailable")
                const currencyCode = draft.currency?.toUpperCase()
                const currencySymbol = currencyCode
                  ? getCurrencySymbol(currencyCode)
                  : null
                const source = draft.source ?? DataSource.MANUAL
                const isNew = !draft.originalId
                const isDirty =
                  draft.originalId != null && context.isDraftDirty(draft)
                const entityInfo = manualEntities.find(
                  item => item.id === draft.entityId,
                )
                const entityName =
                  entityInfo?.name ||
                  draft.entityName?.trim() ||
                  translate("common.notAvailable")

                return (
                  <div
                    key={draft.localId}
                    className="flex items-center justify-between gap-3 rounded-md border border-border/80 bg-background/80 px-3 py-2 text-sm dark:border-border/40 dark:bg-background/40"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-foreground truncate">
                          {name}
                        </span>
                        {isNew && (
                          <Badge variant="secondary" className="shrink-0">
                            {translate(
                              "management.manualPositions.shared.status.new",
                            )}
                          </Badge>
                        )}
                        {currencySymbol && (
                          <Badge variant="outline" className="shrink-0 text-xs">
                            {currencySymbol}
                          </Badge>
                        )}
                        {!isNew && isDirty && (
                          <Badge
                            variant="outline"
                            className="shrink-0 border-blue-300 text-blue-600 dark:border-blue-500/40 dark:text-blue-300"
                          >
                            {translate(
                              "management.manualPositions.shared.status.updated",
                            )}
                          </Badge>
                        )}
                        {renderSourceBadge(source)}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span>
                          {translate(
                            "management.manualPositions.shared.entity",
                          )}
                          :
                        </span>
                        <EntityBadge
                          name={entityName}
                          origin={entityInfo?.origin}
                          className="shrink-0"
                        />
                      </div>
                    </div>
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8"
                        onClick={() => context.editByLocalId(draft.localId)}
                        aria-label={translate(
                          "management.manualPositions.fundPortfolios.quickDrafts.actions.edit",
                        )}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 text-destructive hover:text-destructive"
                        onClick={() => context.deleteByLocalId(draft.localId)}
                        aria-label={translate(
                          "management.manualPositions.fundPortfolios.quickDrafts.actions.delete",
                        )}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                )
              })}
              {hasReadOnly && (
                <div className="space-y-2 border-t border-border/60 pt-3 dark:border-border/30">
                  {readOnlyPortfolios.map(portfolio => {
                    const name =
                      portfolio.name?.trim() || translate("common.notAvailable")
                    const currencyCode = portfolio.currency?.toUpperCase()
                    const currencySymbol = currencyCode
                      ? getCurrencySymbol(currencyCode)
                      : null
                    const source = portfolio.source ?? DataSource.REAL
                    const entityInfo = manualEntities.find(
                      item => item.id === portfolio.entityId,
                    )
                    const entityName =
                      entityInfo?.name ||
                      portfolio.entityName?.trim() ||
                      translate("common.notAvailable")

                    return (
                      <div
                        key={portfolio.id}
                        className="flex items-center justify-between gap-3 rounded-md border border-border/70 bg-muted/40 px-3 py-2 text-sm dark:border-border/30 dark:bg-muted/20"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium text-foreground truncate">
                              {name}
                            </span>
                            {currencySymbol && (
                              <Badge
                                variant="outline"
                                className="shrink-0 text-xs"
                              >
                                {currencySymbol}
                              </Badge>
                            )}
                            {renderSourceBadge(source)}
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                            <span>
                              {translate(
                                "management.manualPositions.shared.entity",
                              )}
                              :
                            </span>
                            <EntityBadge
                              name={entityName}
                              origin={entityInfo?.origin}
                              className="shrink-0"
                            />
                          </div>
                        </div>
                        <div className="flex items-center gap-1 text-muted-foreground">
                          <Lock className="h-4 w-4" aria-hidden="true" />
                          <span className="sr-only">
                            {translate(
                              "management.manualPositions.fundPortfolios.quickDrafts.readOnly",
                            )}
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
