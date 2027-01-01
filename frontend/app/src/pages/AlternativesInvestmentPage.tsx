import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useNavigate } from "react-router-dom"
import { motion } from "framer-motion"
import { ArrowLeft, Coins, Filter, Layers, TrendingUp } from "lucide-react"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useEntityImages } from "@/hooks/useEntityImages"
import { useHistoricPagination } from "@/hooks/useHistoricPagination"
import { useCompletedToggle } from "@/hooks/useCompletedToggle"
import { useOngoingAlternatives } from "@/hooks/useOngoingAlternatives"
import { fadeListContainer, fadeListItem } from "@/lib/animations"
import { addToFilter } from "@/lib/addToFilter"
import {
  formatCurrency,
  formatPercentage,
  lowercaseLabel,
} from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { EntitySelector } from "@/components/EntitySelector"
import { InvestmentDistributionChart } from "@/components/InvestmentDistributionChart"
import { InvestmentEvolutionTimeline } from "@/components/InvestmentEvolutionTimeline"
import { AlternativeCard } from "@/components/alternatives/AlternativeCard"
import { AlternativeHistoricSection } from "@/components/alternatives/AlternativeHistoricSection"
import { AlternativeValuationDialog } from "@/components/alternatives/AlternativeValuationDialog"
import { SellStakeDialog } from "@/components/alternatives/SellStakeDialog"
import {
  categoryLabel,
  formatMultiple,
} from "@/components/alternatives/alternativeLabels"
import { CategoryGoalButton } from "@/components/goals/CategoryGoalButton"
import {
  ManualPositionsControls,
  ManualPositionsEditBanner,
  ManualPositionsManager,
  useManualPositions,
} from "@/components/manual/ManualPositionsManager"
import { mergeManualDisplayItems } from "@/components/manual/manualDisplayUtils"
import type { ManualPositionDraft } from "@/components/manual/manualPositionTypes"
import { PartialAmortizeDialog } from "@/components/manual/PartialAmortizeDialog"
import { SettleManualInvestmentDialog } from "@/components/manual/SettleManualInvestmentDialog"
import { Button } from "@/components/ui/Button"
import { Card, CardContent } from "@/components/ui/Card"
import { CompletedToggle } from "@/components/ui/CompletedToggle"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { EmptyState } from "@/components/ui/EmptyState"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { PinAssetButton } from "@/components/ui/PinAssetButton"
import { Sensitive } from "@/components/ui/Sensitive"
import { deleteAlternativeValuation } from "@/services/api"
import { DataSource } from "@/types"
import type { GainsTimelineQuery } from "@/types/gainsTimeline"
import type { AlternativeEntry } from "@/types/historic"
import {
  AlternativeStructure,
  ProductType,
  type AlternativeDetail,
  type AlternativeInvestments,
  type AlternativeValuation,
} from "@/types/position"
import { TxType } from "@/types/transactions"
import {
  categoryColors,
  findOngoingEntry,
  gainOf,
  isStake,
  multipleOf,
  toAlternativeHolding,
  valueByCategory,
  type AlternativeHolding,
} from "@/utils/alternatives"
import { getIconForAssetType } from "@/utils/dashboardUtils"
import {
  calculateInvestmentDistribution,
  convertCurrency,
  getEntitiesWithProductType,
} from "@/utils/financialDataUtils"

type AlternativeDraft = ManualPositionDraft<AlternativeDetail>
type ChartView = "category" | "asset"
type Action = "VALUE" | "SELL" | "LOSE" | "PAYMENT" | "SETTLE"

export default function AlternativesInvestmentPage() {
  const { isLoading } = useFinancialData()

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  return (
    <ManualPositionsManager asset="alternatives">
      <AlternativesContent />
    </ManualPositionsManager>
  )
}

function AlternativesContent() {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const { positionsData, refreshEntity } = useFinancialData()
  const { settings, exchangeRates, entities, showToast } = useAppContext()
  const {
    drafts,
    enterEditMode,
    editByOriginalId,
    editByLocalId,
    deleteByOriginalId,
    deleteByLocalId,
    isEntryDeleted,
    isDraftDirty,
  } = useManualPositions()
  const copy = t.alternatives
  const defaultCurrency = settings.general.defaultCurrency

  const [selectedEntities, setSelectedEntities] = useState<string[]>([])
  const [structure, setStructure] = useState<AlternativeStructure | null>(null)
  const [chartView, setChartView] = useState<ChartView>("category")
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const [action, setAction] = useState<{
    type: Action
    holding: AlternativeHolding
  } | null>(null)
  const [deletingValuation, setDeletingValuation] = useState<{
    valuation: AlternativeValuation
    entityId: string
  } | null>(null)
  const [isDeletingValuation, setIsDeletingValuation] = useState(false)
  const [isHistoricVisible, setIsHistoricVisible] = useState(false)
  const historicRef = useRef<HTMLDivElement | null>(null)
  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({})

  const historic = useHistoricPagination({
    productType: ProductType.ALTERNATIVE,
    selectedEntities,
    isVisible: isHistoricVisible,
  })

  const held = useMemo(
    () =>
      Object.values(positionsData?.positions ?? {})
        .flat()
        .flatMap(position => {
          const product = position.products[ProductType.ALTERNATIVE] as
            AlternativeInvestments | undefined
          const owner = {
            entity: position.entity?.name || t.common.unknown,
            entityId: position.entity?.id ?? null,
            entityAccountId: position.entity_account_id ?? null,
          }
          return (product?.entries ?? []).map(detail => ({ detail, owner }))
        }),
    [positionsData, t],
  )

  const { entries: ongoing, reload: reloadOngoing } = useOngoingAlternatives(
    held.length > 0,
  )

  const holdings = useMemo(
    () =>
      held
        .map(({ detail, owner }) =>
          toAlternativeHolding(
            detail,
            owner,
            findOngoingEntry(ongoing, detail, owner),
          ),
        )
        .filter(
          holding =>
            selectedEntities.length === 0 ||
            (holding.entityId !== null &&
              selectedEntities.includes(holding.entityId)),
        ),
    [held, ongoing, selectedEntities],
  )

  const items = useMemo(
    () =>
      mergeManualDisplayItems<AlternativeHolding, AlternativeDraft>({
        positions: holdings,
        manualDrafts: drafts as AlternativeDraft[],
        getPositionOriginalId: holding => holding.id,
        getDraftOriginalId: draft => draft.originalId,
        getDraftLocalId: draft => draft.localId,
        buildPositionFromDraft: draft => {
          const owner = {
            entity: draft.entityName,
            entityId: draft.entityId,
            entityAccountId: null,
          }
          return toAlternativeHolding(
            {
              ...draft,
              id: draft.originalId ?? draft.id ?? draft.localId,
              source: DataSource.MANUAL,
            },
            owner,
            findOngoingEntry(ongoing, draft, owner),
          )
        },
        isManualPosition: holding => holding.source === DataSource.MANUAL,
        isDraftDirty,
        isEntryDeleted,
        shouldIncludeDraft: draft =>
          selectedEntities.length === 0 ||
          selectedEntities.includes(draft.entityId),
        getPositionKey: holding => holding.key || holding.id,
      }),
    [holdings, drafts, ongoing, isDraftDirty, isEntryDeleted, selectedEntities],
  )
  const showCompletedToggle = useCompletedToggle({
    productType: ProductType.ALTERNATIVE,
    selectedEntities,
    hasActive: items.length > 0,
    isVisible: isHistoricVisible,
  })

  const convert = useCallback(
    (amount: number, currency: string) =>
      currency === defaultCurrency
        ? amount
        : convertCurrency(amount, currency, defaultCurrency, exchangeRates),
    [defaultCurrency, exchangeRates],
  )

  const totalsOf = useCallback(
    (list: AlternativeHolding[]) =>
      list.reduce(
        (sum, holding) => ({
          value: sum.value + convert(holding.value, holding.currency),
          invested: sum.invested + convert(holding.invested, holding.currency),
          collected:
            sum.collected + convert(holding.collected, holding.currency),
        }),
        { value: 0, invested: 0, collected: 0 },
      ),
    [convert],
  )

  const hasBothForms = useMemo(
    () => new Set(items.map(item => item.position.structure)).size > 1,
    [items],
  )
  const activeStructure = hasBothForms ? structure : null
  const shownItems = useMemo(
    () =>
      items.filter(
        item =>
          activeStructure === null ||
          item.position.structure === activeStructure,
      ),
    [items, activeStructure],
  )

  const stakes = useMemo(
    () =>
      shownItems
        .filter(item => isStake(item.position))
        .sort(
          (a, b) =>
            convert(b.position.value, b.position.currency) -
            convert(a.position.value, a.position.currency),
        ),
    [shownItems, convert],
  )
  const loans = useMemo(
    () =>
      shownItems
        .filter(item => !isStake(item.position))
        .sort((a, b) =>
          (a.position.maturity ?? "9999") < (b.position.maturity ?? "9999")
            ? -1
            : 1,
        ),
    [shownItems],
  )

  const totals = useMemo(
    () => totalsOf(shownItems.map(item => item.position)),
    [totalsOf, shownItems],
  )
  const gain = gainOf(totals)
  const multiple = multipleOf(totals.value, totals.collected, totals.invested)

  const assetSlices = useMemo(
    () =>
      calculateInvestmentDistribution(
        shownItems.map(({ position }) => ({
          symbol: position.name,
          currentValue: convert(position.value, position.currency),
        })),
      ),
    [shownItems, convert],
  )
  // from everything held, so no filter changes the color of a category
  const colorOf = useMemo(
    () =>
      categoryColors(
        [
          ...held.map(({ detail }) => detail.category),
          ...(drafts as AlternativeDraft[]).map(draft => draft.category),
        ],
        (historic.entries as AlternativeEntry[]).map(entry => entry.category),
      ),
    [held, drafts, historic.entries],
  )
  const chartData = useMemo(() => {
    if (chartView === "asset") return assetSlices
    return valueByCategory(
      shownItems.map(({ position }) => ({
        category: position.category,
        value: convert(position.value, position.currency),
      })),
    ).map(({ category, value }) => ({
      id: category,
      name: categoryLabel(category, t),
      value,
      color: colorOf(category),
      percentage: (value / totals.value) * 100,
    }))
  }, [chartView, assetSlices, shownItems, convert, colorOf, totals.value, t])

  const entityImages = useEntityImages(entities ?? [])
  const orbitBubbles = useMemo(() => {
    if (chartView !== "asset") return undefined
    const entityOf = new Map(
      shownItems.map(({ position }) => [position.name, position.entityId]),
    )
    return assetSlices.map(slice => {
      const entityId = entityOf.get(slice.name)
      return { ...slice, iconUrl: (entityId && entityImages[entityId]) || null }
    })
  }, [chartView, assetSlices, shownItems, entityImages])

  const gainsQuery = useMemo<GainsTimelineQuery>(
    () => ({
      assets: [{ product_type: ProductType.ALTERNATIVE }],
      base_currency: defaultCurrency,
      calculation_mode: "HYBRID",
      entities: selectedEntities.length > 0 ? selectedEntities : undefined,
    }),
    [defaultCurrency, selectedEntities],
  )
  const chartRevision = useMemo(
    () =>
      holdings
        .map(({ id, value, valuations }) =>
          [id, value, ...valuations.map(v => v.id)].join(":"),
        )
        .join("|"),
    [holdings],
  )

  const filterableEntities = useMemo(() => {
    const ids = getEntitiesWithProductType(
      positionsData,
      ProductType.ALTERNATIVE,
    )
    return entities?.filter(entity => ids.includes(entity.id)) ?? []
  }, [entities, positionsData])

  useEffect(() => {
    if (!isHistoricVisible) return
    requestAnimationFrame(() =>
      historicRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      }),
    )
  }, [isHistoricVisible])

  const handleChanged = useCallback(
    (entityId?: string | null) => {
      if (entityId) refreshEntity(entityId)
      reloadOngoing()
      if (isHistoricVisible) historic.reload()
    },
    [refreshEntity, reloadOngoing, isHistoricVisible, historic],
  )

  const handleDeleteValuation = async () => {
    if (!deletingValuation) return
    setIsDeletingValuation(true)
    try {
      await deleteAlternativeValuation(deletingValuation.valuation.id)
      showToast(copy.deleteValuation.success, "success")
      handleChanged(deletingValuation.entityId)
      setDeletingValuation(null)
    } catch (error) {
      console.error("Delete alternative valuation failed", error)
      showToast(copy.deleteValuation.error, "error")
    } finally {
      setIsDeletingValuation(false)
    }
  }

  const handleSliceClick = (slice: { name: string }) => {
    if (chartView !== "asset") return
    const target = shownItems.find(item => item.position.name === slice.name)
    const card = target && cardRefs.current[target.key]
    if (!card) return
    card.scrollIntoView({ behavior: "smooth", block: "center" })
    setHighlighted(target.key)
    setTimeout(
      () => setHighlighted(prev => (prev === target.key ? null : prev)),
      1500,
    )
  }

  const money = (amount: number) =>
    formatCurrency(amount, locale, defaultCurrency)
  const closeAction = () => setAction(null)

  const renderCard = (item: (typeof items)[number]) => {
    const { position, manualDraft, originalId } = item
    const value = convert(position.value, position.currency)
    const ask = (type: Action) => () => setAction({ type, holding: position })
    return (
      <AlternativeCard
        key={item.key}
        cardRef={element => {
          cardRefs.current[item.key] = element
        }}
        holding={position}
        convertedValue={
          position.currency !== defaultCurrency ? money(value) : null
        }
        share={totals.value > 0 ? (value / totals.value) * 100 : 0}
        color={
          chartView === "category"
            ? colorOf(position.category)
            : (assetSlices.find(slice => slice.name === position.name)?.color ??
              "transparent")
        }
        expanded={expanded[item.key] ?? false}
        highlighted={highlighted === item.key}
        unsaved={item.isDirty}
        manual={item.isManual}
        onToggle={() =>
          setExpanded(prev => ({ ...prev, [item.key]: !prev[item.key] }))
        }
        onEntityClick={() =>
          addToFilter(selectedEntities, setSelectedEntities, position.entityId)
        }
        onSourceClick={() => enterEditMode()}
        onUpdateValue={ask("VALUE")}
        onSell={ask("SELL")}
        onLose={ask("LOSE")}
        onRecordPayment={ask("PAYMENT")}
        onSettle={ask("SETTLE")}
        onDeleteValuation={valuation =>
          position.entityId &&
          setDeletingValuation({ valuation, entityId: position.entityId })
        }
        onEdit={() => {
          const id = manualDraft?.originalId ?? originalId
          if (id) editByOriginalId(id)
          else if (manualDraft) editByLocalId(manualDraft.localId)
        }}
        onDelete={() => {
          const id = manualDraft?.originalId ?? originalId
          if (id) deleteByOriginalId(id)
          else if (manualDraft) deleteByLocalId(manualDraft.localId)
        }}
      />
    )
  }

  const renderGroup = (
    title: string,
    summary: string,
    group: typeof items,
    testId: string,
  ) =>
    group.length > 0 && (
      <section className="space-y-3" data-testid={testId}>
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <h2 className="text-lg font-semibold">{title}</h2>
          <span className="text-sm text-muted-foreground">
            <Sensitive>{summary}</Sensitive>
          </span>
        </div>
        {group.map(renderCard)}
      </section>
    )

  const stakesTotal = totalsOf(stakes.map(item => item.position)).value
  const stakesAtCost = totalsOf(
    stakes.map(item => item.position).filter(holding => !holding.valued),
  ).value
  const loansTotal = totalsOf(loans.map(item => item.position)).value

  const emptyTitle =
    selectedEntities.length > 0
      ? t.investments.noPositionsFound.replace(
          "{type}",
          lowercaseLabel(t.common.alternatives, locale),
        )
      : t.investments.noInvestmentsRegistered

  return (
    <>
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
                aria-label={t.common.back}
                onClick={() => navigate(-1)}
              >
                <ArrowLeft size={20} />
              </Button>
              <div className="flex items-center gap-2">
                <h1 className="text-2xl font-bold">{t.common.alternatives}</h1>
                <PinAssetButton
                  assetId="alternatives"
                  className="hidden md:inline-flex"
                />
                {items.length === 0 && (
                  <CategoryGoalButton
                    onlyIfSet
                    productType={ProductType.ALTERNATIVE}
                    label={t.common.alternatives}
                  />
                )}
              </div>
            </div>
            <ManualPositionsControls className="justify-center sm:justify-end" />
          </div>
          <ManualPositionsEditBanner />
        </motion.div>

        <motion.div variants={fadeListItem}>
          <div className="flex min-w-[200px] items-center gap-2 sm:gap-3">
            <div className="flex shrink-0 items-center gap-2 text-sm font-medium text-gray-700 dark:text-gray-300">
              <Filter size={16} />
              <span className="hidden sm:inline">{t.transactions.filters}</span>
            </div>
            <div className="min-w-0 flex-1 sm:max-w-xs">
              <EntitySelector
                entities={filterableEntities}
                selectedEntityIds={selectedEntities}
                onSelectionChange={setSelectedEntities}
              />
            </div>
          </div>
        </motion.div>

        <motion.div variants={fadeListItem} className="space-y-6">
          {items.length === 0 ? (
            <Card className="max-md:border-0 max-md:bg-transparent max-md:shadow-none overflow-hidden">
              <EmptyState
                iconNode={getIconForAssetType(
                  ProductType.ALTERNATIVE,
                  "h-5 w-5",
                )}
                title={emptyTitle}
                className="py-16"
              />
            </Card>
          ) : (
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
                    orbitBubbles={orbitBubbles}
                    orbitBubblesCollapsedHidden
                    toggleConfig={{
                      activeView: chartView,
                      onViewChange: view => setChartView(view as ChartView),
                      options: [
                        { value: "category", label: copy.byCategory },
                        { value: "asset", label: t.investments.byAsset },
                      ],
                    }}
                    footer={
                      chartView === "category" && (
                        <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1 pt-2 text-xs">
                          {chartData.map(slice => (
                            <li
                              key={slice.name}
                              className="flex items-center gap-1.5"
                            >
                              <span
                                className="h-2.5 w-2.5 rounded-full"
                                style={{ backgroundColor: slice.color }}
                              />
                              {slice.name}
                              <span className="text-muted-foreground">
                                <Sensitive>
                                  {formatPercentage(slice.percentage, locale)}
                                </Sensitive>
                              </span>
                            </li>
                          ))}
                        </ul>
                      )
                    }
                    headerAction={
                      <CategoryGoalButton
                        filtered={
                          selectedEntities.length > 0 ||
                          activeStructure !== null
                        }
                        productType={ProductType.ALTERNATIVE}
                        label={t.common.alternatives}
                      />
                    }
                    badges={[
                      {
                        icon: <Layers className="h-3 w-3" />,
                        value: `${shownItems.length} ${shownItems.length === 1 ? t.investments.asset : t.investments.assets}`,
                      },
                      ...(multiple !== null
                        ? [
                            {
                              icon: <TrendingUp className="h-3 w-3" />,
                              value: formatMultiple(multiple, locale),
                              sensitive: true,
                            },
                          ]
                        : []),
                      ...(totals.collected > 0
                        ? [
                            {
                              icon: <Coins className="h-3 w-3" />,
                              value: copy.collectedAmount.replace(
                                "{amount}",
                                money(totals.collected),
                              ),
                              sensitive: true,
                            },
                          ]
                        : []),
                    ]}
                    centerContent={{
                      rawValue: totals.value,
                      gainPercentage:
                        totals.invested > 0
                          ? (gain / totals.invested) * 100
                          : undefined,
                      infoRows: [
                        {
                          label: t.investments.historicSection.invested,
                          value: money(totals.invested),
                        },
                        {
                          label: copy.collected,
                          value: money(totals.collected),
                        },
                        { label: copy.gain, value: money(gain) },
                      ],
                    }}
                  />
                  <InvestmentEvolutionTimeline
                    query={gainsQuery}
                    currency={defaultCurrency}
                    revision={chartRevision}
                  />
                </div>
              </CardContent>
            </Card>
          )}

          <div className="flex items-center justify-between gap-2 flex-wrap">
            {hasBothForms && (
              <div
                className="flex items-center rounded-lg bg-muted p-1"
                role="group"
                aria-label={copy.form}
              >
                {(
                  [
                    [null, t.common.all],
                    [AlternativeStructure.EQUITY, copy.stakes],
                    [AlternativeStructure.LENDING, copy.loans],
                  ] as [AlternativeStructure | null, string][]
                ).map(([value, label]) => (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={activeStructure === value}
                    onClick={() => setStructure(value)}
                    className={cn(
                      "rounded-md px-2 py-1 text-xs font-medium transition-all sm:px-3 sm:py-1.5 sm:text-sm",
                      activeStructure === value
                        ? "bg-background text-foreground shadow-sm"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
            {showCompletedToggle && (
              <CompletedToggle
                visible={isHistoricVisible}
                onToggle={() => setIsHistoricVisible(visible => !visible)}
              />
            )}
          </div>

          {renderGroup(
            copy.stakes,
            stakesAtCost > 0 && stakesAtCost < stakesTotal
              ? copy.stakesPartlyAtCost
                  .replace("{total}", money(stakesTotal))
                  .replace("{cost}", money(stakesAtCost))
              : money(stakesTotal),
            stakes,
            "alternative-stakes",
          )}
          {renderGroup(
            copy.loans,
            copy.toPayBack.replace("{total}", money(loansTotal)),
            loans,
            "alternative-loans",
          )}
        </motion.div>

        {isHistoricVisible && (
          <AlternativeHistoricSection
            historic={historic}
            structure={activeStructure}
            filteredByEntity={selectedEntities.length > 0}
            colorOf={colorOf}
            sectionRef={historicRef}
            onEntityClick={entityId =>
              addToFilter(selectedEntities, setSelectedEntities, entityId)
            }
            onChanged={handleChanged}
          />
        )}
      </motion.div>

      {action?.type === "VALUE" && (
        <AlternativeValuationDialog
          holding={action.holding}
          onClose={closeAction}
          onSaved={() => handleChanged(action.holding.entityId)}
        />
      )}
      {(action?.type === "SELL" || action?.type === "LOSE") && (
        <SellStakeDialog
          holding={action.holding}
          lost={action.type === "LOSE"}
          onClose={closeAction}
          onSaved={() => handleChanged(action.holding.entityId)}
        />
      )}
      {action?.type === "SETTLE" && (
        <SettleManualInvestmentDialog
          isOpen
          onClose={closeAction}
          entityId={action.holding.entityId ?? ""}
          entryId={action.holding.id}
          productType={ProductType.ALTERNATIVE}
          investedAmount={action.holding.pending}
          currency={action.holding.currency}
          startDate={action.holding.start}
          defaultInterests={action.holding.expectedProfit ?? 0}
          collectedInterests={action.holding.payments
            .filter(payment => payment.type === TxType.INTEREST)
            .reduce((sum, payment) => sum + payment.amount, 0)}
          onSubmitted={() => handleChanged(action.holding.entityId)}
        />
      )}
      {action?.type === "PAYMENT" && (
        <PartialAmortizeDialog
          isOpen
          onClose={closeAction}
          entityId={action.holding.entityId ?? ""}
          entryId={action.holding.id}
          productType={ProductType.ALTERNATIVE}
          currency={action.holding.currency}
          title={copy.actions.recordPayment}
          interestsAlone
          onSubmitted={() => handleChanged(action.holding.entityId)}
        />
      )}
      <ConfirmationDialog
        isOpen={deletingValuation !== null}
        title={copy.deleteValuation.title}
        message={copy.deleteValuation.message}
        confirmText={t.common.delete}
        cancelText={t.common.cancel}
        isLoading={isDeletingValuation}
        onCancel={() => setDeletingValuation(null)}
        onConfirm={handleDeleteValuation}
      />
    </>
  )
}
