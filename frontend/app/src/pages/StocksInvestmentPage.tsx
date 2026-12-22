import React, { useEffect, useMemo, useState, useRef, useCallback } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { DataSource, type ExchangeRates } from "@/types"
import { useI18n, type Locale, type Translations } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useAppContext } from "@/context/AppContext"
import { Card, CardContent } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Badge } from "@/components/ui/Badge"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { InvestmentPerformanceIndicator } from "@/components/ui/InvestmentPerformanceIndicator"
import { getColorForName, cn } from "@/lib/utils"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { InvestmentFilters } from "@/components/InvestmentFilters"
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
  getStockAndFundPositions,
  getStockAssetKey,
  getEntitiesWithProductType,
  calculateInvestmentDistribution,
  convertCurrency,
  type StockFundPosition,
} from "@/utils/financialDataUtils"
import { ProductType, type StockDetail, EquityType } from "@/types/position"
import {
  ArrowLeft,
  ArrowDownWideNarrow,
  ArrowUpDown,
  ArrowUpNarrowWide,
  Layers,
  ChevronDown,
  ChartCandlestick,
  ExternalLink,
  LineChart,
  X,
} from "lucide-react"
import { getIconForAssetType } from "@/utils/dashboardUtils"
import { getIssuerIconPath } from "@/utils/issuerIcons"
import { isMostlyWhiteLogo, isMostlyBlackLogo } from "@/utils/iconAnalysis"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { CategoryGoalButton } from "@/components/goals/CategoryGoalButton"
import {
  AssetGoalBar,
  AssetGoalLink,
  AssetGoalSummary,
} from "@/components/goals/AssetGoal"
import { CopyableValue } from "@/components/ui/CopyableValue"
import { useNavigate } from "react-router-dom"
import {
  ManualPositionsManager,
  ManualPositionsControls,
  ManualPositionsEditBanner,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { ManualPositionActions } from "@/components/manual/ManualPositionActions"
import { FindAllDividendsButton } from "@/components/manual/holdings/FindAllDividendsButton"
import { HoldingRowActions } from "@/components/manual/holdings/HoldingRowActions"
import { useManualHoldingActions } from "@/components/manual/holdings/useManualHoldingActions"
import type { Entity } from "@/types"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import {
  mergeManualDisplayItems,
  type ManualDisplayItem,
} from "@/components/manual/manualDisplayUtils"
import { SourceBadge } from "@/components/ui/SourceBadge"

type StockPositionWithEntity = StockFundPosition & {
  entityId: string
  entryId?: string
  source?: DataSource | null
}

type StockDraft = ManualPositionDraft<StockDetail>
type DisplayStockItem = ManualDisplayItem<StockPositionWithEntity, StockDraft>

interface StocksViewContentProps {
  t: Translations
  locale: Locale
  navigateBack: () => void
  filteredEntities: Entity[]
  selectedEntities: string[]
  setSelectedEntities: React.Dispatch<React.SetStateAction<string[]>>
  positions: StockPositionWithEntity[]
  entities: Entity[]
  defaultCurrency: string
  exchangeRates: ExchangeRates | null
}

function StockPositionLogo({
  position,
  className: externalClassName,
  size = "md",
}: {
  position: StockPositionWithEntity
  className?: string
  size?: "sm" | "md"
}) {
  const sizeClasses = size === "sm" ? "h-5 w-5" : "h-9 w-9"
  const iconSize = size === "sm" ? "h-3 w-3" : "h-5 w-5"
  const tickerToken = position.symbol?.split(".")[0]?.trim()
  const issuerIcon = getIssuerIconPath(position.issuer)
  const sources =
    position.equityType === EquityType.ETF
      ? issuerIcon
        ? [issuerIcon]
        : []
      : [
          position.isin?.trim()
            ? `https://static.finanze.me/icons/ticker/${encodeURIComponent(position.isin.trim())}.png`
            : null,
          tickerToken
            ? `https://static.finanze.me/icons/ticker/${encodeURIComponent(tickerToken)}.png`
            : null,
        ].filter((value): value is string => Boolean(value))
  const [sourceIndex, setSourceIndex] = useState(0)
  const [shouldInvert, setShouldInvert] = useState(false)
  const [isDarkMode, setIsDarkMode] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const imageRef = useRef<HTMLImageElement | null>(null)

  useEffect(() => {
    const root = document.documentElement
    const updateMode = () => {
      setIsDarkMode(root.classList.contains("dark"))
    }

    updateMode()

    const observer = new MutationObserver(updateMode)
    observer.observe(root, {
      attributes: true,
      attributeFilter: ["class"],
    })

    return () => {
      observer.disconnect()
    }
  }, [])

  useEffect(() => {
    setSourceIndex(0)
    setShouldInvert(false)
    setLoaded(false)
  }, [sources.join("|")])

  const isStock = position.equityType === EquityType.STOCK
  const currentSrc = sources[sourceIndex]
  const fallback = (
    <div
      className={cn(
        sizeClasses,
        "bg-muted flex items-center justify-center shrink-0 self-center",
        "rounded-md",
        externalClassName,
      )}
    >
      <ChartCandlestick className={cn(iconSize, "text-muted-foreground")} />
    </div>
  )

  useEffect(() => {
    if (!isStock) {
      setShouldInvert(false)
      return
    }

    const image = imageRef.current
    if (!image || !image.complete || image.naturalWidth === 0) {
      setShouldInvert(false)
      return
    }

    try {
      setShouldInvert(
        isDarkMode ? isMostlyBlackLogo(image) : isMostlyWhiteLogo(image),
      )
    } catch {
      setShouldInvert(false)
    }
  }, [isDarkMode, isStock, currentSrc])

  if (!currentSrc) {
    return fallback
  }

  if (!loaded) {
    return (
      <>
        {fallback}
        <img
          src={currentSrc}
          alt=""
          crossOrigin={isStock ? "anonymous" : undefined}
          className="absolute h-0 w-0 opacity-0 pointer-events-none"
          onLoad={event => {
            const img = event.currentTarget
            if (img.naturalWidth <= 1 || img.naturalHeight <= 1) {
              setSourceIndex(prev => prev + 1)
              return
            }
            setLoaded(true)
            imageRef.current = img
            if (isStock) {
              try {
                setShouldInvert(
                  isDarkMode ? isMostlyBlackLogo(img) : isMostlyWhiteLogo(img),
                )
              } catch {
                setShouldInvert(false)
              }
            }
          }}
          onError={() => {
            setSourceIndex(prev => prev + 1)
          }}
        />
      </>
    )
  }

  return (
    <img
      ref={imageRef}
      src={currentSrc}
      alt={
        position.equityType === EquityType.ETF
          ? position.issuer || position.name
          : position.isin || tickerToken || position.name
      }
      crossOrigin={isStock ? "anonymous" : undefined}
      className={cn(
        sizeClasses,
        "object-contain shrink-0 self-center",
        isStock ? cn("rounded-sm", shouldInvert && "invert") : "rounded-md",
        externalClassName,
      )}
      onError={() => {
        setShouldInvert(false)
        setLoaded(false)
        setSourceIndex(prev => prev + 1)
      }}
    />
  )
}

export default function StocksInvestmentPage() {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { positionsData, isLoading } = useFinancialData()
  const { settings, exchangeRates, entities } = useAppContext()

  const [selectedEntities, setSelectedEntities] = useState<string[]>([])

  const allStockPositions = useMemo<StockPositionWithEntity[]>(() => {
    const allPositions = getStockAndFundPositions(
      positionsData,
      locale,
      settings.general.defaultCurrency,
      exchangeRates,
    )

    return allPositions
      .filter(position => position.type === "STOCK_ETF")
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
      }) as StockPositionWithEntity[]
  }, [
    positionsData,
    locale,
    settings.general.defaultCurrency,
    exchangeRates,
    entities,
  ])

  const filteredEntities = useMemo(() => {
    const entitiesWithStocks = getEntitiesWithProductType(
      positionsData,
      ProductType.STOCK_ETF,
    )
    return (
      entities?.filter(entity => entitiesWithStocks.includes(entity.id)) ?? []
    )
  }, [entities, positionsData])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <ManualPositionsManager asset="stocks">
      <StocksViewContent
        t={t}
        locale={locale}
        navigateBack={() => navigate(-1)}
        filteredEntities={filteredEntities}
        selectedEntities={selectedEntities}
        setSelectedEntities={setSelectedEntities}
        entities={entities ?? []}
        defaultCurrency={settings.general.defaultCurrency}
        positions={allStockPositions}
        exchangeRates={exchangeRates}
      />
    </ManualPositionsManager>
  )
}

function StocksViewContent({
  t,
  locale,
  navigateBack,
  filteredEntities,
  selectedEntities,
  setSelectedEntities,
  positions,
  entities,
  defaultCurrency,
  exchangeRates,
}: StocksViewContentProps) {
  const {
    drafts,
    editByOriginalId,
    editByLocalId,
    deleteByOriginalId,
    deleteByLocalId,
    isEntryDeleted,
    translate: manualTranslate,
    isDraftDirty: manualIsDraftDirty,
    enterEditMode,
  } = useManualPositions()

  const stockDrafts = drafts as StockDraft[]

  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>(
    {},
  )
  // a trade saves the holding under a new id; its open card stays open
  const keepCardExpanded = useCallback((from: string, to: string) => {
    setExpandedCards(prev => (prev[from] ? { ...prev, [to]: true } : prev))
  }, [])
  const holdings = useManualHoldingActions(
    ProductType.STOCK_ETF,
    undefined,
    keepCardExpanded,
  )
  const itemRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const [sortBy, setSortBy] = useState<
    "amount" | "relativeGain" | "absoluteGain"
  >("amount")
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc")
  const [equityTypeFilter, setEquityTypeFilter] = useState<
    "all" | "STOCK" | "ETF"
  >("all")
  const [selectedStock, setSelectedStock] = useState<{
    key: string
    name: string
  } | null>(null)
  const [isEvolutionExpanded, setIsEvolutionExpanded] = useState(false)
  const evolutionRef = useRef<HTMLDivElement | null>(null)
  const gainsQuery = useMemo<GainsTimelineQuery>(
    () => ({
      assets: [
        {
          product_type: ProductType.STOCK_ETF,
          asset_keys: selectedStock ? [selectedStock.key] : undefined,
          equity_types:
            equityTypeFilter === "all"
              ? undefined
              : [
                  equityTypeFilter === "STOCK"
                    ? EquityType.STOCK
                    : EquityType.ETF,
                ],
        },
      ],
      base_currency: defaultCurrency,
      calculation_mode: "HYBRID",
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
    }),
    [defaultCurrency, equityTypeFilter, selectedEntities, selectedStock],
  )

  const handleViewStockEvolution = useCallback(
    (position: StockFundPosition) => {
      const key = getStockAssetKey(position)
      if (selectedStock?.key === key) {
        setSelectedStock(null)
        return
      }
      setSelectedStock({ key, name: position.name })
      setIsEvolutionExpanded(true)
      evolutionRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      })
    },
    [selectedStock],
  )

  const handleEquityTypeToggle = useCallback((type: "STOCK" | "ETF") => {
    setEquityTypeFilter(prev => (prev === type ? "all" : type))
  }, [])

  const toggleCardExpanded = useCallback((key: string) => {
    setExpandedCards(prev => ({ ...prev, [key]: !prev[key] }))
  }, [])

  const filteredStockPositions = useMemo(() => {
    let filtered = positions
    if (selectedEntities.length > 0) {
      filtered = filtered.filter(position =>
        selectedEntities.includes(position.entityId),
      )
    }
    if (equityTypeFilter !== "all") {
      filtered = filtered.filter(
        position => position.equityType === equityTypeFilter,
      )
    }
    return filtered
  }, [positions, selectedEntities, equityTypeFilter])

  const buildPositionFromDraft = useCallback(
    (draft: StockDraft): StockPositionWithEntity => {
      const shares = Number(draft.shares ?? 0)
      const resolvedAverageBuy =
        draft.average_buy_price != null
          ? draft.average_buy_price
          : shares > 0
            ? (draft.initial_investment ?? 0) / shares
            : 0
      const resolvedInitialInvestment =
        draft.initial_investment != null
          ? draft.initial_investment
          : resolvedAverageBuy * shares
      const resolvedMarketValue =
        draft.market_value != null
          ? draft.market_value
          : resolvedInitialInvestment

      const convertedValue =
        exchangeRates && draft.currency !== defaultCurrency
          ? convertCurrency(
              resolvedMarketValue,
              draft.currency,
              defaultCurrency,
              exchangeRates,
            )
          : resolvedMarketValue

      const gainLossAmount = resolvedMarketValue - resolvedInitialInvestment

      const convertedGainLoss =
        exchangeRates && draft.currency !== defaultCurrency
          ? convertCurrency(
              gainLossAmount,
              draft.currency,
              defaultCurrency,
              exchangeRates,
            )
          : gainLossAmount

      const entryId = draft.originalId ?? (draft.id || draft.localId)

      return {
        symbol: draft.ticker || draft.name,
        name: draft.name,
        portfolioName: null,
        assetType: null,
        shares,
        price: resolvedAverageBuy,
        value: convertedValue,
        originalValue: resolvedMarketValue,
        initialInvestment: resolvedInitialInvestment,
        currency: draft.currency,
        formattedValue: formatCurrency(convertedValue, locale, defaultCurrency),
        formattedOriginalValue: formatCurrency(
          resolvedMarketValue,
          locale,
          draft.currency,
        ),
        formattedInitialInvestment: formatCurrency(
          resolvedInitialInvestment,
          locale,
          draft.currency,
        ),
        type: "STOCK_ETF",
        change:
          resolvedInitialInvestment === 0 && resolvedMarketValue === 0
            ? 0
            : (resolvedMarketValue /
                (resolvedInitialInvestment || resolvedMarketValue || 1) -
                1) *
              100,
        entity: draft.entityName,
        percentageOfTotalVariableRent: 0,
        percentageOfTotalPortfolio: 0,
        id: entryId,
        isin: draft.isin || undefined,
        gainLossAmount: convertedGainLoss,
        formattedGainLossAmount:
          resolvedInitialInvestment > 0 && gainLossAmount !== 0
            ? formatGainLoss(convertedGainLoss, locale, defaultCurrency)
            : undefined,
        source: DataSource.MANUAL,
        entryId,
        entityId: draft.entityId,
        equityType: draft.type || null,
      }
    },
    [exchangeRates, defaultCurrency, locale],
  )

  const displayItems = useMemo<DisplayStockItem[]>(
    () =>
      mergeManualDisplayItems({
        positions: filteredStockPositions,
        manualDrafts: stockDrafts,
        getPositionOriginalId: position => position.entryId ?? position.id,
        getDraftOriginalId: draft => draft.originalId,
        getDraftLocalId: draft => draft.localId,
        buildPositionFromDraft,
        isManualPosition: position =>
          (position.source as DataSource | undefined) === DataSource.MANUAL,
        isDraftDirty: manualIsDraftDirty,
        isEntryDeleted,
        shouldIncludeDraft: draft =>
          selectedEntities.length === 0 ||
          selectedEntities.includes(draft.entityId),
        getPositionKey: position => position.entryId ?? position.id,
        mergeDraftMetadata: (position, draft) => {
          const needsEntityUpdate =
            draft.entityId && draft.entityId !== position.entityId
          const nextName = draft.name || position.name
          const nextSymbol = draft.ticker || draft.name || position.symbol
          if (
            !needsEntityUpdate &&
            nextName === position.name &&
            nextSymbol === position.symbol
          ) {
            return position
          }
          return {
            ...position,
            entityId: needsEntityUpdate ? draft.entityId : position.entityId,
            entity: needsEntityUpdate ? draft.entityName : position.entity,
            name: nextName,
            symbol: nextSymbol,
          }
        },
      }),
    [
      filteredStockPositions,
      stockDrafts,
      buildPositionFromDraft,
      manualIsDraftDirty,
      isEntryDeleted,
      selectedEntities,
    ],
  )

  const displayPositions = useMemo(
    () => displayItems.map(item => item.position),
    [displayItems],
  )

  const chartData = useMemo<
    ReturnType<typeof calculateInvestmentDistribution>
  >(() => {
    const mappedPositions = displayPositions.map(position => ({
      ...position,
      symbol: position.name || position.symbol,
      currentValue: position.value,
    }))
    return calculateInvestmentDistribution(mappedPositions, "symbol")
  }, [displayPositions])

  const orbitBubbleData = useMemo<OrbitBubbleItem[]>(() => {
    const iconMap = new Map<string, string | null>()
    displayPositions.forEach(p => {
      const key = p.name || p.symbol
      if (iconMap.has(key)) return
      const issuerIcon = getIssuerIconPath(p.issuer)
      if (issuerIcon) {
        iconMap.set(key, issuerIcon)
        return
      }
      const tickerToken = p.symbol?.split(".")[0]?.trim()
      const isinTrimmed = p.isin?.trim()
      if (isinTrimmed) {
        iconMap.set(
          key,
          `https://static.finanze.me/icons/ticker/${encodeURIComponent(isinTrimmed)}.png`,
        )
      } else if (tickerToken) {
        iconMap.set(
          key,
          `https://static.finanze.me/icons/ticker/${encodeURIComponent(tickerToken)}.png`,
        )
      } else {
        iconMap.set(key, null)
      }
    })
    return chartData.map(entry => ({
      ...entry,
      iconUrl: iconMap.get(entry.name) ?? null,
    }))
  }, [chartData, displayPositions])

  const totalValue = useMemo(
    () =>
      displayPositions.reduce(
        (sum, position) => sum + (position.value || 0),
        0,
      ),
    [displayPositions],
  )

  const totalInitialInvestment = useMemo(() => {
    return displayPositions.reduce((sum, position) => {
      const initialBase =
        position.initialInvestment ??
        (position.shares || 0) * (position.price || 0)
      const converted =
        exchangeRates && position.currency !== defaultCurrency
          ? convertCurrency(
              initialBase,
              position.currency,
              defaultCurrency,
              exchangeRates,
            )
          : initialBase
      return sum + converted
    }, 0)
  }, [displayPositions, exchangeRates, defaultCurrency])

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
          lowercaseLabel(t.common.stocksEtfs, locale),
        )
      : t.investments.noInvestmentsRegistered

  const handleSliceClick = useCallback((slice: { name: string }) => {
    const ref = itemRefs.current[slice.name]
    if (ref) {
      ref.scrollIntoView({ behavior: "smooth", block: "center" })
      setHighlighted(slice.name)
      setTimeout(() => {
        setHighlighted(prev => (prev === slice.name ? null : prev))
      }, 1500)
    }
  }, [])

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
              onClick={navigateBack}
            >
              <ArrowLeft size={20} />
            </Button>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-bold">{t.common.stocksEtfs}</h1>
              <PinAssetButton
                assetId="stocks-etfs"
                className="hidden md:inline-flex"
              />
              {sortedDisplayItems.length === 0 && (
                <CategoryGoalButton
                  onlyIfSet
                  productType={ProductType.STOCK_ETF}
                  label={t.common.stocksEtfs}
                />
              )}
            </div>
          </div>
          <ManualPositionsControls className="justify-center sm:justify-end" />
        </div>
        <ManualPositionsEditBanner />
      </motion.div>

      <motion.div variants={fadeListItem}>
        <InvestmentFilters
          filteredEntities={filteredEntities}
          selectedEntities={selectedEntities}
          onEntitiesChange={setSelectedEntities}
          showClearFilters={false}
          hideLabelOnMobile
          extraFilters={
            <div
              className="inline-flex items-stretch overflow-hidden rounded-full border border-border"
              role="group"
            >
              {(
                [
                  { value: "STOCK" as const, label: t.enums.equityType.STOCK },
                  { value: "ETF" as const, label: t.enums.equityType.ETF },
                ] as const
              ).map(option => {
                const isActive = equityTypeFilter === option.value
                return (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => handleEquityTypeToggle(option.value)}
                    aria-pressed={isActive}
                    className={cn(
                      "px-2.5 py-1 text-xs font-semibold transition-colors",
                      option.value === "ETF" && "border-l border-border",
                      isActive
                        ? "bg-foreground text-background"
                        : "bg-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                    )}
                  >
                    {option.label}
                  </button>
                )
              })}
            </div>
          }
        />
      </motion.div>

      <motion.div variants={fadeListItem}>
        {sortedDisplayItems.length === 0 ? (
          <>
            <Card className="hidden md:block overflow-hidden">
              <EmptyState
                iconNode={getIconForAssetType(ProductType.STOCK_ETF, "h-5 w-5")}
                title={emptyPositionsTitle}
                className="py-16"
              />
            </Card>
            <EmptyState
              iconNode={getIconForAssetType(ProductType.STOCK_ETF, "h-5 w-5")}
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
                    data={chartData}
                    title={t.common.distribution}
                    locale={locale}
                    currency={defaultCurrency}
                    hideLegend
                    containerClassName="overflow-visible w-full"
                    variant="bare"
                    onSliceClick={handleSliceClick}
                    toggleConfig={{
                      activeView: "asset",
                      onViewChange: () => {},
                      options: [
                        { value: "asset", label: t.investments.byAsset },
                      ],
                    }}
                    headerAction={
                      <CategoryGoalButton
                        filtered={
                          selectedEntities.length > 0 ||
                          equityTypeFilter !== "all"
                        }
                        productType={ProductType.STOCK_ETF}
                        label={t.common.stocksEtfs}
                      />
                    }
                    badges={[
                      {
                        icon: <Layers className="h-3 w-3" />,
                        value: `${sortedDisplayItems.length} ${sortedDisplayItems.length === 1 ? t.investments.asset : t.investments.assets}`,
                      },
                    ]}
                    centerContent={{
                      rawValue: totalValue,
                      gainPercentage:
                        totalInitialInvestment > 0
                          ? ((totalValue - totalInitialInvestment) /
                              totalInitialInvestment) *
                            100
                          : undefined,
                      infoRows: [
                        {
                          label: t.dashboard.totalValue,
                          value: formatCurrency(
                            totalValue,
                            locale,
                            defaultCurrency,
                          ),
                        },
                        ...(totalInitialInvestment > 0
                          ? [
                              {
                                label: t.dashboard.investedAmount,
                                value: formatCurrency(
                                  totalInitialInvestment,
                                  locale,
                                  defaultCurrency,
                                ),
                              },
                              {
                                label: t.investments.sortAbsoluteGain,
                                value: `${totalValue - totalInitialInvestment >= 0 ? "+" : ""}${formatCurrency(
                                  totalValue - totalInitialInvestment,
                                  locale,
                                  defaultCurrency,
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
                    orbitBubbles={orbitBubbleData}
                  />
                  <div ref={evolutionRef} className="min-w-0">
                    <InvestmentEvolutionTimeline
                      query={gainsQuery}
                      currency={defaultCurrency}
                      className="h-full"
                      supportsBenchmark
                      expanded={isEvolutionExpanded}
                      onExpandedChange={setIsEvolutionExpanded}
                      titleAddon={
                        selectedStock && (
                          <button
                            type="button"
                            onClick={() => setSelectedStock(null)}
                            aria-label={t.investments.showAllStocks}
                            title={t.investments.showAllStocks}
                            data-testid="selected-stock-chip"
                            className="inline-flex max-w-full lg:max-w-[12rem] items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20"
                          >
                            <span className="truncate">
                              {selectedStock.name}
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

            <div className="space-y-4">
              {sortedDisplayItems.map(item => {
                const { position, manualDraft, isManual, isDirty } = item
                if (item.originalId && isEntryDeleted(item.originalId)) {
                  return null
                }

                const identifier = position.name || position.symbol || item.key

                const percentageOfStocks =
                  totalValue > 0
                    ? ((position.value || 0) / totalValue) * 100
                    : 0

                const distributionEntry = chartData.find(
                  entry => entry.name === (position.name || position.symbol),
                )
                const borderColor = distributionEntry?.color || "transparent"
                const isCardHighlighted = highlighted === identifier

                const highlightClass = isDirty
                  ? "ring-2 ring-offset-0 ring-blue-400/60 dark:ring-blue-500/40"
                  : isCardHighlighted
                    ? "ring-2 ring-offset-0 ring-primary"
                    : ""

                const showActions = isManual

                const isExpanded = expandedCards[item.key] ?? false
                const isStockSelected =
                  selectedStock?.key === getStockAssetKey(position)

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

                const infoSheetUrl =
                  position.equityType === EquityType.ETF
                    ? position.infoSheetUrl?.trim() || null
                    : null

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
                        productType={ProductType.STOCK_ETF}
                        assetKey={getStockAssetKey(position)}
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
                      <StockPositionLogo
                        position={position}
                        className="hidden sm:flex"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <h3 className="flex items-center gap-1.5 text-base sm:text-lg font-semibold leading-tight">
                          <StockPositionLogo
                            position={position}
                            size="sm"
                            className="sm:hidden"
                          />
                          <span>{position.name}</span>
                        </h3>
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {position.equityType && (
                            <span
                              className={cn(
                                "text-[0.7rem] inline-flex items-center rounded-full px-2 py-0.5 font-medium",
                                position.equityType === EquityType.STOCK
                                  ? "bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300"
                                  : "bg-cyan-100 text-cyan-700 dark:bg-cyan-900/40 dark:text-cyan-300",
                              )}
                            >
                              {
                                t.enums.equityType[
                                  position.equityType as keyof typeof t.enums.equityType
                                ]
                              }
                            </span>
                          )}
                          {position.entity && (
                            <button
                              type="button"
                              data-no-expand
                              onClick={() => {
                                const entityObj = entities.find(
                                  entity => entity.name === position.entity,
                                )
                                const id = entityObj?.id || position.entity
                                if (!id) return
                                setSelectedEntities(prev =>
                                  prev.includes(id) ? prev : [...prev, id],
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
                            <Badge variant="secondary" className="text-xs">
                              {position.portfolioName}
                            </Badge>
                          )}
                          {position.source &&
                            position.source !== DataSource.REAL && (
                              <SourceBadge
                                source={position.source}
                                title={t.management?.source}
                                className="text-[0.65rem]"
                                onClick={
                                  position.source === DataSource.MANUAL
                                    ? () => enterEditMode()
                                    : undefined
                                }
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
                          {position.currency !== defaultCurrency && (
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
                                {position.symbol?.trim() && (
                                  <div>
                                    <div className="text-xs text-muted-foreground font-medium mb-0.5">
                                      {t.investments.ticker}
                                    </div>
                                    <CopyableValue
                                      value={position.symbol.trim()}
                                    />
                                  </div>
                                )}
                                {position.equityType === EquityType.ETF &&
                                  position.issuer && (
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
                                      lowercaseLabel(t.common.stocks, locale),
                                    )}
                                  </div>
                                  <div className="font-medium text-blue-600 dark:text-blue-400">
                                    <Sensitive>
                                      {percentageOfStocks.toFixed(1)}%
                                    </Sensitive>
                                  </div>
                                </div>
                              </div>
                              <AssetGoalSummary
                                title={t.goals.goal}
                                className="sm:max-w-sm"
                                productType={ProductType.STOCK_ETF}
                                assetKey={getStockAssetKey(position)}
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
                                    handleViewStockEvolution(position)
                                  }
                                  aria-pressed={isStockSelected}
                                  data-testid="stock-evolution-button"
                                  className="inline-flex items-center gap-1.5 text-sm text-primary hover:underline transition-colors"
                                >
                                  <LineChart className="h-3.5 w-3.5" />
                                  {isStockSelected
                                    ? t.investments.showAllStocks
                                    : t.investments.viewEvolution}
                                </button>
                                <AssetGoalLink
                                  productType={ProductType.STOCK_ETF}
                                  assetKey={getStockAssetKey(position)}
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
                                        findsSplits={holdings.findsSplits}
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
