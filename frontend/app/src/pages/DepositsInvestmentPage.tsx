import React, { useMemo, useState, useRef, useCallback } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { DataSource, EntityOrigin, type ExchangeRates } from "@/types"
import { useI18n, type Locale, type Translations } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useAppContext } from "@/context/AppContext"
import { Card, CardContent } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { cn } from "@/lib/utils"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { InvestmentFilters } from "@/components/InvestmentFilters"
import { InvestmentDistributionChart } from "@/components/InvestmentDistributionChart"
import { InvestmentEvolutionTimeline } from "@/components/InvestmentEvolutionTimeline"
import { formatCurrency, formatDate, lowercaseLabel } from "@/lib/formatters"
import { Sensitive } from "@/components/ui/Sensitive"
import {
  convertCurrency,
  calculateInvestmentDistribution,
} from "@/utils/financialDataUtils"
import { ProductType, type Deposit } from "@/types/position"
import { useEntityImages } from "@/hooks/useEntityImages"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { CategoryGoalButton } from "@/components/goals/CategoryGoalButton"
import {
  ArrowLeft,
  ArrowDownWideNarrow,
  ArrowUpDown,
  ArrowUpNarrowWide,
  Calendar,
  CalendarCheck,
  ChevronDown,
  CircleCheckBig,
  Layers,
  Percent,
  TrendingUp,
} from "lucide-react"
import { getIconForAssetType } from "@/utils/dashboardUtils"
import { useNavigate } from "react-router-dom"
import {
  ManualPositionsManager,
  ManualPositionsControls,
  ManualPositionsEditBanner,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { ManualPositionActions } from "@/components/manual/ManualPositionActions"
import {
  SettleDepositDialog,
  type SettleDepositTarget,
} from "@/components/manual/SettleDepositDialog"
import {
  DeleteDepositDialog,
  type DeleteDepositTarget,
} from "@/components/manual/DeleteDepositDialog"
import { holdPointer, startedOnAction } from "@/components/manual/ManualDialog"
import { useTransactionChangesToast } from "@/components/manual/useTransactionChangesToast"
import {
  isMatured,
  localDay,
  toLocalDay,
} from "@/components/manual/depositDates"
import type { Entity } from "@/types"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import {
  mergeManualDisplayItems,
  type ManualDisplayItem,
} from "@/components/manual/manualDisplayUtils"
import { SourceBadge } from "@/components/ui/SourceBadge"
import { EntityBadge } from "@/components/ui/EntityBadge"

interface DepositPosition {
  id: string
  entryId?: string
  name: string
  entity: string
  entityId?: string | null
  entityOrigin: EntityOrigin | null
  amount: number
  convertedAmount: number
  expectedInterests: number | null
  convertedExpectedAmount: number | null
  formattedAmount: string
  formattedConvertedAmount: string
  formattedExpectedAmount: string | null
  interest_rate: number
  maturity: string
  creation: string
  currency: string
  source?: DataSource | null
}

type DepositDraft = ManualPositionDraft<Deposit>
type DisplayDepositItem = ManualDisplayItem<DepositPosition, DepositDraft>

interface DepositsViewContentProps {
  t: Translations
  locale: Locale
  navigateBack: () => void
  filteredEntities: Entity[]
  selectedEntities: string[]
  setSelectedEntities: React.Dispatch<React.SetStateAction<string[]>>
  positions: DepositPosition[]
  entities: Entity[]
  defaultCurrency: string
  exchangeRates: ExchangeRates | null
}

export default function DepositsInvestmentPage() {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { positionsData, isLoading } = useFinancialData()
  const { settings, exchangeRates, entities } = useAppContext()

  const [selectedEntities, setSelectedEntities] = useState<string[]>([])

  // Get all deposit positions
  const allDepositPositions = useMemo<DepositPosition[]>(() => {
    if (!positionsData?.positions) return []

    const deposits: DepositPosition[] = []

    Object.values(positionsData.positions)
      .flat()
      .forEach(entityPosition => {
        const depositProduct = entityPosition.products[ProductType.DEPOSIT]
        if (
          depositProduct &&
          "entries" in depositProduct &&
          depositProduct.entries.length > 0
        ) {
          const entityName = entityPosition.entity?.name || t.common.unknown
          const entityId = entityPosition.entity?.id || null
          const entityOrigin = entityPosition.entity?.origin ?? null

          depositProduct.entries.forEach((deposit: any, index: number) => {
            const entryId = deposit.id ? String(deposit.id) : undefined
            const amount = Number(deposit.amount ?? 0)
            const expectedInterestsRaw =
              deposit.expected_interests != null
                ? Number(deposit.expected_interests)
                : 0
            const hasExpectedInterests =
              Number.isFinite(expectedInterestsRaw) &&
              expectedInterestsRaw !== 0
            const expectedInterests = hasExpectedInterests
              ? expectedInterestsRaw
              : null
            const convertedAmount = convertCurrency(
              amount,
              deposit.currency,
              settings.general.defaultCurrency,
              exchangeRates,
            )

            const convertedExpectedAmount =
              expectedInterests != null
                ? convertCurrency(
                    expectedInterests,
                    deposit.currency,
                    settings.general.defaultCurrency,
                    exchangeRates,
                  )
                : null

            deposits.push({
              id:
                entryId ??
                `${entityId ?? "entity"}-deposit-${deposit.name ?? index}`,
              entryId,
              name: deposit.name ?? "—",
              entity: entityName,
              entityId,
              entityOrigin,
              amount,
              convertedAmount,
              expectedInterests,
              convertedExpectedAmount,
              formattedAmount: formatCurrency(amount, locale, deposit.currency),
              formattedConvertedAmount: formatCurrency(
                convertedAmount,
                locale,
                settings.general.defaultCurrency,
              ),
              formattedExpectedAmount:
                convertedExpectedAmount != null
                  ? formatCurrency(
                      convertedExpectedAmount,
                      locale,
                      settings.general.defaultCurrency,
                    )
                  : null,
              interest_rate: Number(deposit.interest_rate ?? 0),
              maturity: deposit.maturity || "",
              creation: deposit.creation || "",
              currency: deposit.currency,
              source:
                (deposit.source as DataSource | undefined) ?? DataSource.REAL,
            })
          })
        }
      })

    return deposits
  }, [positionsData, settings.general.defaultCurrency, exchangeRates, locale])

  // Get entity options for the filter - only entities with deposits
  const filteredEntities = useMemo(() => {
    const entitiesWithDeposits = new Set(
      allDepositPositions.map(position => position.entityId).filter(Boolean),
    )
    return entities?.filter(entity => entitiesWithDeposits.has(entity.id)) ?? []
  }, [entities, allDepositPositions])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <ManualPositionsManager asset="deposits">
      <DepositsViewContent
        t={t}
        locale={locale}
        navigateBack={() => navigate(-1)}
        filteredEntities={filteredEntities}
        selectedEntities={selectedEntities}
        setSelectedEntities={setSelectedEntities}
        entities={entities ?? []}
        defaultCurrency={settings.general.defaultCurrency}
        positions={allDepositPositions}
        exchangeRates={exchangeRates}
      />
    </ManualPositionsManager>
  )
}

function DepositsViewContent({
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
}: DepositsViewContentProps) {
  const {
    drafts,
    enterEditMode,
    editByOriginalId,
    editByLocalId,
    deleteByOriginalId,
    deleteByLocalId,
    removeByOriginalId,
    isEntryDeleted,
    isEditMode,
    isQuickMode,
    hasLocalChanges,
    translate: manualTranslate,
    isDraftDirty: manualIsDraftDirty,
  } = useManualPositions()
  const { refreshEntity } = useFinancialData()
  const showTransactionChangesToast = useTransactionChangesToast()

  const depositDrafts = drafts as DepositDraft[]
  const [settleTarget, setSettleTarget] = useState<SettleDepositTarget | null>(
    null,
  )
  const [deleteTarget, setDeleteTarget] = useState<
    (DeleteDepositTarget & { settle: SettleDepositTarget }) | null
  >(null)
  // settling writes the saved position, so pending local edits must go first
  const settleBlocked = isEditMode && !isQuickMode && hasLocalChanges
  const today = localDay()

  const toSettleTarget = useCallback(
    (position: DepositPosition, entryId: string): SettleDepositTarget => ({
      entityId: position.entityId ?? "",
      entryId,
      name: position.name,
      entityName: position.entity,
      amount: position.amount,
      currency: position.currency,
      interestRate: position.interest_rate,
      creation: position.creation,
      maturity: position.maturity,
    }),
    [],
  )

  const itemRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const [sortBy, setSortBy] = useState<"amount" | "start" | "maturity">(
    "amount",
  )
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc")
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>(
    {},
  )
  const gainsQuery = useMemo<GainsTimelineQuery>(
    () => ({
      assets: [{ product_type: ProductType.DEPOSIT }],
      base_currency: defaultCurrency,
      calculation_mode: "HYBRID",
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
    }),
    [defaultCurrency, selectedEntities],
  )

  const pressedOnAction = useRef(false)
  const toggleCardExpanded = useCallback((key: string) => {
    setExpandedCards(prev => ({ ...prev, [key]: !prev[key] }))
  }, [])

  const entityOriginMap = useMemo(() => {
    const map: Record<string, EntityOrigin | null> = {}
    entities.forEach(entity => {
      map[entity.id] = entity.origin ?? null
    })
    return map
  }, [entities])

  const filteredDepositPositions = useMemo(() => {
    if (selectedEntities.length === 0) return positions
    return positions.filter(position => {
      if (!position.entityId) return false
      return selectedEntities.includes(position.entityId)
    })
  }, [positions, selectedEntities])

  const buildPositionFromDraft = useCallback(
    (draft: DepositDraft): DepositPosition => {
      const amount = Number(draft.amount ?? 0)
      const expectedInterestsRaw =
        draft.expected_interests != null ? Number(draft.expected_interests) : 0
      const hasExpectedInterests =
        Number.isFinite(expectedInterestsRaw) && expectedInterestsRaw !== 0
      const expectedInterests = hasExpectedInterests
        ? expectedInterestsRaw
        : null

      const convertedAmount =
        exchangeRates && draft.currency !== defaultCurrency
          ? convertCurrency(
              amount,
              draft.currency,
              defaultCurrency,
              exchangeRates,
            )
          : amount

      const convertedExpectedAmount =
        expectedInterests != null
          ? exchangeRates && draft.currency !== defaultCurrency
            ? convertCurrency(
                expectedInterests,
                draft.currency,
                defaultCurrency,
                exchangeRates,
              )
            : expectedInterests
          : null

      const entryId = String(draft.originalId ?? draft.id ?? draft.localId)

      return {
        id: entryId,
        entryId,
        name: draft.name ?? "—",
        entity: draft.entityName,
        entityId: draft.entityId,
        entityOrigin:
          draft.entityId && entityOriginMap[draft.entityId]
            ? entityOriginMap[draft.entityId]
            : null,
        amount,
        convertedAmount,
        expectedInterests,
        convertedExpectedAmount,
        formattedAmount: formatCurrency(amount, locale, draft.currency),
        formattedConvertedAmount: formatCurrency(
          convertedAmount,
          locale,
          defaultCurrency,
        ),
        formattedExpectedAmount:
          convertedExpectedAmount != null
            ? formatCurrency(convertedExpectedAmount, locale, defaultCurrency)
            : null,
        interest_rate: Number(draft.interest_rate ?? 0),
        maturity: draft.maturity || "",
        creation: draft.creation || "",
        currency: draft.currency,
        source: DataSource.MANUAL,
      }
    },
    [exchangeRates, defaultCurrency, locale],
  )

  const displayItems = useMemo<DisplayDepositItem[]>(
    () =>
      mergeManualDisplayItems({
        positions: filteredDepositPositions,
        manualDrafts: depositDrafts,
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
          if (!needsEntityUpdate) return position
          return {
            ...position,
            entityId: draft.entityId,
            entity: draft.entityName,
            entityOrigin:
              draft.entityId && entityOriginMap[draft.entityId]
                ? entityOriginMap[draft.entityId]
                : position.entityOrigin,
          }
        },
      }),
    [
      filteredDepositPositions,
      depositDrafts,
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
      symbol: position.name,
      currentValue: position.convertedAmount,
    }))
    return calculateInvestmentDistribution(mappedPositions, "symbol")
  }, [displayPositions])

  const entityIconMap = useEntityImages(entities)

  const orbitBubbleData = useMemo(() => {
    const nameToEntityId = new Map<string, string>()
    displayPositions.forEach(p => {
      if (p.entityId && !nameToEntityId.has(p.name)) {
        nameToEntityId.set(p.name, p.entityId)
      }
    })
    return chartData.map(entry => {
      const entityId = nameToEntityId.get(entry.name)
      const iconUrl = entityId ? entityIconMap[entityId] || null : null
      return { ...entry, iconUrl }
    })
  }, [chartData, displayPositions, entityIconMap])

  const totalValue = useMemo(
    () =>
      displayPositions.reduce(
        (sum, position) => sum + (position.convertedAmount || 0),
        0,
      ),
    [displayPositions],
  )

  const weightedAverageInterest = useMemo(() => {
    if (displayPositions.length === 0) return 0
    const totalWeightedInterest = displayPositions.reduce((sum, position) => {
      const weight = position.convertedAmount || 0
      const interest = position.interest_rate || 0
      return sum + weight * interest
    }, 0)
    return totalValue > 0 ? (totalWeightedInterest / totalValue) * 100 : 0
  }, [displayPositions, totalValue])

  const totalExpectedReturn = useMemo(() => {
    return displayPositions.reduce((sum, position) => {
      return sum + (position.convertedExpectedAmount || 0)
    }, 0)
  }, [displayPositions])

  const sortedDisplayItems = useMemo(
    () =>
      [...displayItems].sort((a, b) => {
        let aVal: number | string
        let bVal: number | string
        switch (sortBy) {
          case "start":
            aVal = a.position.creation || ""
            bVal = b.position.creation || ""
            break
          case "maturity":
            aVal = a.position.maturity || ""
            bVal = b.position.maturity || ""
            break
          default:
            aVal = a.position.convertedAmount || 0
            bVal = b.position.convertedAmount || 0
        }
        const cmp = aVal < bVal ? -1 : aVal > bVal ? 1 : 0
        return sortOrder === "desc" ? -cmp : cmp
      }),
    [displayItems, sortBy, sortOrder],
  )

  const emptyPositionsTitle =
    selectedEntities.length > 0
      ? t.investments.noPositionsFound.replace(
          "{type}",
          lowercaseLabel(t.common.deposits, locale),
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
              <h1 className="text-2xl font-bold">{t.common.deposits}</h1>
              <PinAssetButton
                assetId="deposits"
                className="hidden md:inline-flex"
              />
              {sortedDisplayItems.length === 0 && (
                <CategoryGoalButton
                  onlyIfSet
                  productType={ProductType.DEPOSIT}
                  label={t.common.deposits}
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
        />
      </motion.div>

      <motion.div variants={fadeListItem}>
        {sortedDisplayItems.length === 0 ? (
          <>
            <Card className="hidden md:block overflow-hidden">
              <EmptyState
                iconNode={getIconForAssetType(ProductType.DEPOSIT, "h-5 w-5")}
                title={emptyPositionsTitle}
                className="py-16"
              />
            </Card>
            <EmptyState
              iconNode={getIconForAssetType(ProductType.DEPOSIT, "h-5 w-5")}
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
                    orbitBubbles={orbitBubbleData}
                    orbitBubblesCollapsedHidden
                    toggleConfig={{
                      activeView: "asset",
                      onViewChange: () => {},
                      options: [
                        { value: "asset", label: t.investments.byAsset },
                      ],
                    }}
                    headerAction={
                      <CategoryGoalButton
                        filtered={selectedEntities.length > 0}
                        productType={ProductType.DEPOSIT}
                        label={t.common.deposits}
                      />
                    }
                    badges={[
                      {
                        icon: <Layers className="h-3 w-3" />,
                        value: `${sortedDisplayItems.length} ${sortedDisplayItems.length === 1 ? t.investments.asset : t.investments.assets}`,
                      },
                      {
                        icon: <Percent className="h-3 w-3" />,
                        value: `${weightedAverageInterest.toFixed(2)}% ${t.investments.annually}`,
                        sensitive: true,
                      },
                      {
                        icon: <TrendingUp className="h-3 w-3" />,
                        value: formatCurrency(
                          totalExpectedReturn,
                          locale,
                          defaultCurrency,
                        ),
                        sensitive: true,
                      },
                    ]}
                    centerContent={{
                      rawValue: totalValue,
                      gainPercentage:
                        totalValue > 0
                          ? (totalExpectedReturn / totalValue) * 100
                          : undefined,
                      infoRows: [
                        {
                          label: t.dashboard.investedAmount,
                          value: formatCurrency(
                            totalValue,
                            locale,
                            defaultCurrency,
                          ),
                        },
                        ...(totalExpectedReturn > 0
                          ? [
                              {
                                label: t.investments.expectedProfit,
                                value: formatCurrency(
                                  totalExpectedReturn,
                                  locale,
                                  defaultCurrency,
                                ),
                              },
                            ]
                          : []),
                      ],
                    }}
                  />
                  <InvestmentEvolutionTimeline
                    query={gainsQuery}
                    currency={defaultCurrency}
                  />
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
                    { value: "start", label: t.investments.sortStart },
                    { value: "maturity", label: t.investments.sortMaturity },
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
            </div>

            <div className="space-y-4">
              {sortedDisplayItems.map(item => {
                const { position, manualDraft, isManual, isDirty } = item
                if (item.originalId && isEntryDeleted(item.originalId)) {
                  return null
                }

                const identifier = position.name || item.key
                const isExpanded = expandedCards[item.key] ?? false

                const percentageOfDeposits =
                  totalValue > 0
                    ? ((position.convertedAmount || 0) / totalValue) * 100
                    : 0

                const expectedReturnPct =
                  position.expectedInterests != null && position.amount > 0
                    ? (position.expectedInterests / position.amount) * 100
                    : null

                const distributionEntry = chartData.find(
                  entry => entry.name === position.name,
                )
                const borderColor = distributionEntry?.color || "transparent"
                const isHighlighted = highlighted === identifier

                const highlightClass = isDirty
                  ? "ring-2 ring-offset-0 ring-blue-400/60 dark:ring-blue-500/40"
                  : isHighlighted
                    ? "ring-2 ring-offset-0 ring-primary"
                    : ""

                const showActions = isManual
                const settleEntryId =
                  isManual && item.originalId && !isDirty && position.entityId
                    ? item.originalId
                    : null
                const matured =
                  Boolean(settleEntryId) && isMatured(position.maturity)

                return (
                  <Card
                    key={item.key}
                    ref={el => {
                      if (identifier) {
                        itemRefs.current[identifier] = el
                      }
                    }}
                    className={cn(
                      "border-l-4 transition-colors overflow-hidden",
                      highlightClass,
                    )}
                    style={{ borderLeftColor: borderColor }}
                  >
                    <div
                      className="flex items-start justify-between gap-3 p-4 cursor-pointer hover:bg-accent/40 transition-colors"
                      role="button"
                      tabIndex={0}
                      aria-expanded={isExpanded}
                      onPointerDown={e => {
                        pressedOnAction.current = startedOnAction(e)
                      }}
                      onClick={e => {
                        const target = e.target as HTMLElement
                        const fromAction = pressedOnAction.current
                        pressedOnAction.current = false
                        if (fromAction || target.closest("[data-no-expand]"))
                          return
                        if (isExpanded && target.closest("[data-source-badge]"))
                          return
                        toggleCardExpanded(item.key)
                      }}
                      onKeyDown={e => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault()
                          if (
                            isExpanded &&
                            (e.target as HTMLElement).closest(
                              "[data-source-badge]",
                            )
                          )
                            return
                          toggleCardExpanded(item.key)
                        }
                      }}
                    >
                      <div className="flex-1 min-w-0 space-y-1.5">
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="font-semibold text-base sm:text-lg leading-tight">
                            {position.name}
                          </h3>
                          <EntityBadge
                            name={position.entity}
                            origin={position.entityOrigin}
                            className="text-xs"
                            title={position.entity}
                            data-no-expand
                            onClick={() => {
                              const targetId = position.entityId
                                ? position.entityId
                                : (entities.find(
                                    e => e.name === position.entity,
                                  )?.id ?? position.entity)
                              setSelectedEntities(prev =>
                                targetId && prev.includes(targetId)
                                  ? prev
                                  : targetId
                                    ? [...prev, targetId]
                                    : prev,
                              )
                            }}
                          />
                          {position.source &&
                            position.source !== DataSource.REAL && (
                              <SourceBadge
                                source={position.source}
                                title={t.management?.source}
                                className="text-[0.65rem]"
                                onClick={() => enterEditMode()}
                              />
                            )}
                          {isDirty && (
                            <span className="text-[0.65rem] font-semibold text-blue-600 dark:text-blue-400">
                              {manualTranslate("management.unsavedChanges")}
                            </span>
                          )}
                          {matured && (
                            <span
                              className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[0.65rem] font-semibold text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
                              data-testid="deposit-matured-badge"
                            >
                              <CalendarCheck className="h-3 w-3" />
                              {toLocalDay(position.maturity) === today
                                ? t.management.manualPositions.deposits
                                    .maturesToday
                                : t.management.manualPositions.deposits.matured}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground flex-wrap">
                          <Percent
                            size={12}
                            className="text-gray-400 dark:text-gray-500"
                          />
                          <span className="text-green-500 font-medium">
                            <Sensitive>
                              {(position.interest_rate * 100).toFixed(2)}%
                            </Sensitive>
                          </span>
                          <span className="text-gray-400 dark:text-gray-500">
                            ·
                          </span>
                          <Calendar
                            size={12}
                            className="text-gray-400 dark:text-gray-500"
                          />
                          <span>{formatDate(position.maturity, locale)}</span>
                        </div>
                        {matured && settleEntryId && (
                          <div data-no-expand className="pt-1">
                            <Button
                              size="sm"
                              className="h-8 gap-1.5"
                              disabled={settleBlocked}
                              title={
                                settleBlocked
                                  ? t.management.manualPositions.deposits
                                      .settleUnavailable
                                  : undefined
                              }
                              onPointerDown={holdPointer}
                              onClick={() =>
                                setSettleTarget(
                                  toSettleTarget(position, settleEntryId),
                                )
                              }
                              data-testid="deposit-settle-matured"
                            >
                              <CircleCheckBig className="h-3.5 w-3.5" />
                              {t.management.manualPositions.actions.settle}
                            </Button>
                          </div>
                        )}
                      </div>

                      <div className="flex items-start gap-2 flex-shrink-0">
                        <div className="text-right space-y-0.5">
                          <div className="text-base sm:text-lg font-semibold leading-tight">
                            <Sensitive>
                              <FormattedMarketValue
                                value={position.formattedAmount}
                                locale={locale}
                              />
                            </Sensitive>
                          </div>
                          {position.currency !== defaultCurrency && (
                            <div className="text-xs text-muted-foreground">
                              <Sensitive>
                                {position.formattedConvertedAmount}
                              </Sensitive>
                            </div>
                          )}
                          {position.formattedExpectedAmount && (
                            <div className="text-xs font-medium text-green-500 mt-0.5">
                              <Sensitive>
                                {position.formattedExpectedAmount}
                              </Sensitive>
                            </div>
                          )}
                        </div>
                        <ChevronDown
                          className={cn(
                            "h-4 w-4 text-muted-foreground transition-transform duration-200 mt-1",
                            isExpanded && "rotate-180",
                          )}
                        />
                      </div>
                    </div>

                    <AnimatePresence initial={false}>
                      {isExpanded && (
                        <motion.div
                          initial={{ height: 0, opacity: 0 }}
                          animate={{ height: "auto", opacity: 1 }}
                          exit={{ height: 0, opacity: 0 }}
                          transition={{ duration: 0.2, ease: "easeInOut" }}
                          className="overflow-hidden"
                        >
                          <div className="px-4 pb-4 pt-1 space-y-3 border-t border-border">
                            <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-4 text-xs text-gray-500 pt-2">
                              <div className="flex items-center gap-2">
                                <Calendar
                                  size={12}
                                  className="text-gray-400 dark:text-gray-500"
                                />
                                <span className="text-gray-500 dark:text-gray-400">
                                  {t.investments.investment}
                                </span>
                                <span className="text-gray-900 dark:text-gray-100">
                                  {formatDate(position.creation, locale)}
                                </span>
                              </div>

                              <div className="flex items-center gap-2">
                                <Calendar
                                  size={14}
                                  className="text-gray-400 dark:text-gray-500"
                                />
                                <span className="text-gray-500 dark:text-gray-400">
                                  {t.investments.maturity}
                                </span>
                                <span className="text-gray-900 dark:text-gray-100">
                                  {formatDate(position.maturity, locale)}
                                </span>
                              </div>
                            </div>

                            {position.formattedExpectedAmount && (
                              <div className="flex items-center gap-2 text-sm">
                                <span className="text-gray-500 dark:text-gray-400">
                                  {t.investments.expected}
                                </span>
                                <span className="font-medium text-green-500">
                                  <Sensitive>
                                    {position.formattedExpectedAmount}
                                  </Sensitive>
                                  {expectedReturnPct !== null && (
                                    <span className="ml-1 text-xs text-green-500">
                                      <Sensitive>
                                        ({expectedReturnPct.toFixed(2)}%)
                                      </Sensitive>
                                    </span>
                                  )}
                                </span>
                              </div>
                            )}

                            <div className="text-sm text-gray-600 dark:text-gray-400">
                              <span className="font-medium text-blue-600 dark:text-blue-400">
                                <Sensitive>
                                  {percentageOfDeposits.toFixed(1)}%
                                </Sensitive>
                              </span>
                              {" " +
                                t.investments.ofInvestmentType.replace(
                                  "{type}",
                                  lowercaseLabel(t.common.deposits, locale),
                                )}
                            </div>

                            {showActions && (
                              <div className="flex items-center justify-between gap-2 pt-1">
                                <div>
                                  {settleEntryId && !matured && (
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      className="gap-1.5"
                                      disabled={settleBlocked}
                                      title={
                                        settleBlocked
                                          ? t.management.manualPositions
                                              .deposits.settleUnavailable
                                          : undefined
                                      }
                                      onClick={() =>
                                        setSettleTarget(
                                          toSettleTarget(
                                            position,
                                            settleEntryId,
                                          ),
                                        )
                                      }
                                      data-testid="deposit-settle"
                                    >
                                      <CircleCheckBig className="h-3.5 w-3.5" />
                                      {
                                        t.management.manualPositions.actions
                                          .settle
                                      }
                                    </Button>
                                  )}
                                </div>
                                <div className="flex items-center gap-0.5">
                                  <ManualPositionActions
                                    onEdit={() => {
                                      if (manualDraft?.originalId) {
                                        editByOriginalId(manualDraft.originalId)
                                      } else if (manualDraft) {
                                        editByLocalId(manualDraft.localId)
                                      } else if (item.originalId) {
                                        editByOriginalId(item.originalId)
                                      }
                                    }}
                                    onDelete={() => {
                                      const savedId =
                                        manualDraft?.originalId ??
                                        item.originalId
                                      if (savedId && position.entityId) {
                                        setDeleteTarget({
                                          entityId: position.entityId,
                                          entryId: savedId,
                                          name: position.name,
                                          canSettle: !settleBlocked && !isDirty,
                                          settle: toSettleTarget(
                                            position,
                                            savedId,
                                          ),
                                        })
                                      } else if (manualDraft?.originalId) {
                                        deleteByOriginalId(
                                          manualDraft.originalId,
                                        )
                                      } else if (manualDraft) {
                                        deleteByLocalId(manualDraft.localId)
                                      }
                                    }}
                                  />
                                </div>
                              </div>
                            )}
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

      <SettleDepositDialog
        target={settleTarget}
        onClose={() => setSettleTarget(null)}
        onSettled={changes => {
          showTransactionChangesToast(
            t.management.manualPositions.deposits.settle.success,
            changes,
          )
          if (settleTarget?.entityId) refreshEntity(settleTarget.entityId)
        }}
      />
      <DeleteDepositDialog
        target={deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onSettle={() => {
          const target = deleteTarget
          setDeleteTarget(null)
          if (target) setSettleTarget(target.settle)
        }}
        onDelete={discardTransactions => {
          const target = deleteTarget
          setDeleteTarget(null)
          if (target) {
            removeByOriginalId(target.entryId, {
              discardTransactions,
              addedByMistake: true,
            })
          }
        }}
      />
    </motion.div>
  )
}
