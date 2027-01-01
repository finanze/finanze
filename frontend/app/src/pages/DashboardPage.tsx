import { MoneyEventType, type ForecastResult } from "@/types"
import { ProductType } from "@/types/position"
import { getForecast, getMoneyEvents } from "@/services/api"
import { useCallback, useEffect, useRef, useState, useMemo } from "react"
import { useNavigate } from "react-router-dom"
import { AnimatePresence, motion } from "framer-motion"

let hasLoadedTransactionsThisSession = false
import { useI18n } from "@/i18n"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useAppContext } from "@/context/AppContext"
import { TxType } from "@/types/transactions"
import {
  formatCurrency,
  formatPercentage,
  formatDate,
  formatNumber,
} from "@/lib/formatters"
import { useSkipMountAnimation } from "@/lib/animations"
import { isNativeMobile } from "@/lib/platform"
import { AnimatedContainer } from "@/components/ui/AnimatedContainer"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { Sensitive } from "@/components/ui/Sensitive"
import { Button } from "@/components/ui/Button"
import { DatePicker } from "@/components/ui/DatePicker"
import { Switch } from "@/components/ui/Switch"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Badge } from "@/components/ui/Badge"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { getIconForAssetType, getIconForTxType } from "@/utils/dashboardUtils"
import {
  PortfolioDonutChart,
  type DistributionView,
} from "@/components/dashboard/PortfolioDonutChart"
import NetWorthTimelineCard from "@/components/dashboard/NetWorthTimelineCard"
import type { NetworthTimelinePoint } from "@/types/networthTimeline"
import {
  TrendingUp,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  ArrowLeftRight,
  BarChart3,
  ArrowRight,
  CalendarDays,
  CalendarSync,
  CalendarPlus,
  HandCoins,
  PiggyBank,
  TrendingUpDown,
  ListCollapse,
} from "lucide-react"
import {
  getAssetDistribution,
  getEntityDistribution,
  convertCurrency,
  getOngoingProjects,
  getStockAndFundPositions,
  getCryptoPositions,
  getCommodityPositions,
  getRecentTransactions,
  getDaysStatus,
  computeAdjustedKpis,
  computeForecastKpis,
  getAvailableInvestmentTypes,
  filterRealEstateByOptions,
  getTotalCash,
  getTotalCreditCardUsed,
  getTotalCreditDrawn,
  getUnlinkedLoansOutstanding,
  getRealEstateOwnedEquityTotal,
} from "@/utils/financialDataUtils"
import { useTaxCountry } from "@/hooks/useTaxCountry"
import { usualInterestWithholding } from "@/utils/interestWithholding"
import { EntityRefreshDropdown } from "@/components/EntityRefreshDropdown"

export default function DashboardPage() {
  const { t, locale } = useI18n()
  const navigate = useNavigate()
  const {
    positionsData,
    pendingFlows,
    isInitialLoading,
    error: financialDataError,
    refreshData: refreshFinancialData,
    realEstateList,
    cachedLastTransactions,
    fetchCachedTransactions,
    invalidateTransactionsCache,
  } = useFinancialData()
  const { settings, exchangeRates, refreshExchangeRates } = useAppContext()

  const skipAnimations = useSkipMountAnimation(!isInitialLoading)

  const stablecoinSymbols = settings.assets?.crypto?.stablecoins ?? []
  const stablecoinSymbolsSet = useMemo(() => {
    const normalized = stablecoinSymbols
      .map(symbol => symbol.trim().toUpperCase())
      .filter(Boolean)
    return new Set(normalized)
  }, [stablecoinSymbols])

  // Forecast state
  const [forecastOpen, setForecastOpen] = useState(false)
  const [forecastTargetDate, setForecastTargetDate] = useState<string>("")
  const [forecastAnnualIncrease, setForecastAnnualIncrease] =
    useState<string>("") // market percentage as string input
  const [forecastAnnualCryptoIncrease, setForecastAnnualCryptoIncrease] =
    useState<string>("")
  const [forecastAnnualCommodityIncrease, setForecastAnnualCommodityIncrease] =
    useState<string>("")
  const [forecastIncludeRETaxes, setForecastIncludeRETaxes] = useState(true)
  const usualWithholding = usualInterestWithholding(useTaxCountry())
  // null until it is typed, so it follows the country meanwhile
  const [typedWithholding, setTypedWithholding] = useState<string | null>(null)
  const forecastWithholding =
    typedWithholding ?? usualWithholding?.toString() ?? ""
  const [forecastLoading, setForecastLoading] = useState(false)
  const [forecastResult, setForecastResult] = useState<ForecastResult | null>(
    null,
  )
  const forecastMode = !!forecastResult
  const [distributionView, setDistributionView] =
    useState<DistributionView>("by-asset")

  const [transactionsLoading, setTransactionsLoading] = useState(false)
  const [transactionsError, setTransactionsError] = useState<string | null>(
    null,
  )
  const [transactionsRequestInFlight, setTransactionsRequestInFlight] =
    useState(false)
  const [transactionsFetchAttempted, setTransactionsFetchAttempted] = useState(
    () => cachedLastTransactions !== null,
  )
  const [isNarrowViewport, setIsNarrowViewport] = useState(
    () =>
      typeof window !== "undefined" &&
      window.matchMedia("(max-width: 639px)").matches,
  )
  const transactionsFetchInFlightRef = useRef(false)
  const transactionsRequestedForRef = useRef<(() => Promise<void>) | null>(null)
  const recentTransactionsSectionRef = useRef<HTMLDivElement>(null)

  const [upcomingEventsRaw, setUpcomingEventsRaw] = useState<
    Array<{
      kind: "flow" | "contribution" | "maturity"
      id: string
      name: string
      direction: "in" | "out"
      recurring: boolean
      nextDate: Date
      daysUntil: number
      amount: number
      currency: string
      productType?: ProductType
    }>
  >([])
  const [upcomingEventsLoading, setUpcomingEventsLoading] = useState(false)
  const [expandedUpcomingId, setExpandedUpcomingId] = useState<string | null>(
    null,
  )

  const transactions = cachedLastTransactions

  type DashboardOptions = {
    includePending: boolean
    includeLoans: boolean
    includeCardExpenses: boolean
    includeRealEstate: boolean
    includeResidences: boolean
    compactNumbers: boolean
  }
  const [dashboardOptions, setDashboardOptions] = useState<DashboardOptions>(
    () => {
      if (typeof window !== "undefined") {
        try {
          const raw = localStorage.getItem("dashboardOptions")
          if (raw) {
            const parsed = JSON.parse(raw)
            return {
              ...parsed,
              includeLoans: parsed.includeLoans === true,
              compactNumbers: parsed.compactNumbers !== false,
            }
          }
        } catch {
          // ignore
        }
      }
      return {
        includePending: true,
        includeLoans: false,
        includeCardExpenses: false,
        includeRealEstate: true,
        includeResidences: false,
        compactNumbers: true,
      }
    },
  )
  useEffect(() => {
    try {
      localStorage.setItem("dashboardOptions", JSON.stringify(dashboardOptions))
    } catch {
      // ignore
    }
  }, [dashboardOptions])

  const fetchTransactionsData = useCallback(async () => {
    if (cachedLastTransactions || transactionsFetchInFlightRef.current) {
      return
    }

    transactionsFetchInFlightRef.current = true
    setTransactionsFetchAttempted(true)
    setTransactionsRequestInFlight(true)

    // Only show loading spinner on very first load of the session
    // Not on cache invalidation or return visits to dashboard
    const isFirstLoadEver = !hasLoadedTransactionsThisSession
    if (isFirstLoadEver) {
      setTransactionsLoading(true)
    }
    setTransactionsError(null)
    try {
      await fetchCachedTransactions()
      hasLoadedTransactionsThisSession = true
    } catch (err) {
      console.error("Error fetching transactions:", err)
      setTransactionsError(t.common.unexpectedError)
    } finally {
      transactionsFetchInFlightRef.current = false
      setTransactionsRequestInFlight(false)
      if (isFirstLoadEver) {
        setTransactionsLoading(false)
      }
    }
  }, [cachedLastTransactions, fetchCachedTransactions, t])

  const projectsContainerRef = useRef<HTMLDivElement>(null)

  const [showLeftScroll, setShowLeftScroll] = useState(false)
  const [showRightScroll, setShowRightScroll] = useState(true)

  const [hoveredItem, setHoveredItem] = useState<string | null>(null)
  const [clickedItem, setClickedItem] = useState<string | null>(null)
  const isNativeApp = isNativeMobile()

  const isPopoverOpen = (itemId: string) => {
    return hoveredItem === itemId || clickedItem === itemId
  }

  const handlePopoverClick = (itemId: string) => {
    setClickedItem(prev => {
      if (prev === itemId) {
        return null
      }
      return itemId
    })
  }

  const handleMouseEnter = (itemId: string) => {
    if (isNativeApp) return
    setHoveredItem(itemId)
    if (clickedItem && clickedItem !== itemId) {
      setClickedItem(null)
    }
  }

  const handleMouseLeave = () => {
    if (isNativeApp) return
    setHoveredItem(null)
  }

  const hasData = useMemo(
    () =>
      positionsData !== null &&
      positionsData.positions &&
      Object.keys(positionsData.positions).length > 0,
    [positionsData],
  )

  // Build derived forecast positions + adjustments (cash delta & remove change data)
  const forecastAdjustedPositionsData = useMemo(() => {
    if (!forecastResult) return null
    // Deep clone positions (shallow is fine for our use) and zero out change-related fields if any
    const cloned: any = {
      positions: { ...forecastResult.positions.positions },
    }
    // Add synthetic cash delta entity if provided
    if (forecastResult.cash_delta && forecastResult.cash_delta.length > 0) {
      const accountEntries = forecastResult.cash_delta.map(cd => ({
        id: `cash-delta-${cd.currency}`,
        total: cd.amount,
        currency: cd.currency,
        type: "CHECKING",
        name: t.forecast.cashDeltaLabel,
      }))
      cloned.positions["forecast-cash-delta"] = [
        {
          id: "forecast-cash-delta",
          entity: {
            id: "forecast-cash-delta",
            name: t.forecast.cashDeltaEntity,
            is_real: true,
          },
          date: forecastResult.target_date,
          is_real: true,
          products: {
            ACCOUNT: { entries: accountEntries },
          },
        },
      ]
    }
    return cloned
  }, [forecastResult, t.forecast.cashDeltaEntity, t.forecast.cashDeltaLabel])

  // Decide which positions data to use for computations
  const effectivePositionsData = useMemo(
    () =>
      forecastMode
        ? (forecastAdjustedPositionsData as any) || positionsData
        : positionsData,
    [forecastMode, forecastAdjustedPositionsData, positionsData],
  )

  useEffect(() => {
    const mediaQuery = window.matchMedia("(max-width: 639px)")
    let observer: IntersectionObserver | null = null

    const loadOnce = () => {
      if (transactionsRequestedForRef.current === fetchTransactionsData) return
      transactionsRequestedForRef.current = fetchTransactionsData
      void fetchTransactionsData()
    }

    const loadWhenVisible = () => {
      observer?.disconnect()
      setIsNarrowViewport(mediaQuery.matches)

      if (cachedLastTransactions) return
      if (!mediaQuery.matches) {
        loadOnce()
        return
      }
      if (forecastMode || isInitialLoading) return

      const section = recentTransactionsSectionRef.current
      if (!section) return

      observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) {
          observer?.disconnect()
          loadOnce()
        }
      })
      observer.observe(section)
    }

    loadWhenVisible()
    mediaQuery.addEventListener("change", loadWhenVisible)

    return () => {
      observer?.disconnect()
      mediaQuery.removeEventListener("change", loadWhenVisible)
    }
  }, [
    cachedLastTransactions,
    fetchTransactionsData,
    forecastMode,
    isInitialLoading,
    positionsData,
  ])

  const targetCurrency = settings.general.defaultCurrency

  // Independent "today" point for the net worth timeline (backend only returns up to yesterday).
  // Mirrors the timeline convention: assets + real estate equity, minus all debts (card used,
  // credit drawn, unlinked loan principal). Linked mortgages are already netted into RE equity.
  const timelineTodayPoint = useMemo<NetworthTimelinePoint | null>(() => {
    if (!positionsData || !exchangeRates) return null
    const breakdown: Record<string, number> = {}

    const distribution = getAssetDistribution(
      positionsData,
      targetCurrency,
      exchangeRates,
      [],
      [],
    )
    for (const item of distribution) {
      if (item.type === "PENDING_FLOWS") continue
      const key = item.type === "CASH" ? "ACCOUNT" : item.type
      breakdown[key] = (breakdown[key] ?? 0) + item.value
    }

    const investmentRealEstate = (realEstateList || []).filter(
      re => !re.basic_info?.is_residence,
    )
    const residenceRealEstate = (realEstateList || []).filter(
      re => re.basic_info?.is_residence,
    )
    const investmentEquity = getRealEstateOwnedEquityTotal(
      investmentRealEstate,
      targetCurrency,
      exchangeRates,
    )
    const residenceEquity = getRealEstateOwnedEquityTotal(
      residenceRealEstate,
      targetCurrency,
      exchangeRates,
    )
    if (investmentEquity) breakdown["REAL_ESTATE"] = investmentEquity
    if (residenceEquity) breakdown["REAL_ESTATE_RESIDENCE"] = residenceEquity

    const cardUsed = getTotalCreditCardUsed(
      positionsData,
      targetCurrency,
      exchangeRates,
    )
    const creditDrawn = getTotalCreditDrawn(
      positionsData,
      targetCurrency,
      exchangeRates,
    )
    const unlinkedLoans = getUnlinkedLoansOutstanding(
      positionsData,
      realEstateList,
      targetCurrency,
      exchangeRates,
    )
    if (cardUsed) breakdown["CARD"] = -cardUsed
    if (creditDrawn) breakdown["CREDIT"] = -creditDrawn
    if (unlinkedLoans) breakdown["LOAN"] = -unlinkedLoans

    const total = Object.values(breakdown).reduce(
      (sum, value) => sum + value,
      0,
    )
    const date = new Date().toISOString().split("T")[0]
    return { date, total, breakdown }
  }, [positionsData, exchangeRates, realEstateList, targetCurrency])

  // Projected counterpart of `timelineTodayPoint` at the forecast target date.
  // Mirrors the same breakdown convention but on the forecast-adjusted snapshot:
  // crypto/commodity appreciation factors and real estate equity at target.
  const timelineForecastPoint = useMemo<NetworthTimelinePoint | null>(() => {
    if (!forecastMode || !forecastResult || !exchangeRates) return null
    const breakdown: Record<string, number> = {}

    const cryptoFactor = 1 + (forecastResult.crypto_appreciation || 0)
    const commodityFactor = 1 + (forecastResult.commodity_appreciation || 0)
    const distribution = getAssetDistribution(
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
      [],
      [],
    )
    for (const item of distribution) {
      if (item.type === "PENDING_FLOWS") continue
      const key = item.type === "CASH" ? "ACCOUNT" : item.type
      let value = item.value
      if (item.type === "CRYPTO") value *= cryptoFactor
      else if (item.type === "COMMODITY") value *= commodityFactor
      breakdown[key] = (breakdown[key] ?? 0) + value
    }

    const residenceById = new Map<string, boolean>(
      (realEstateList || [])
        .filter(re => re.id)
        .map(re => [re.id as string, !!re.basic_info?.is_residence]),
    )
    let investmentEquity = 0
    let residenceEquity = 0
    for (const re of forecastResult.real_estate || []) {
      const equity = convertCurrency(
        re.equity_at_target || 0,
        re.currency,
        targetCurrency,
        exchangeRates,
      )
      if (residenceById.get(re.id)) residenceEquity += equity
      else investmentEquity += equity
    }
    if (investmentEquity) breakdown["REAL_ESTATE"] = investmentEquity
    if (residenceEquity) breakdown["REAL_ESTATE_RESIDENCE"] = residenceEquity

    const cardUsed = getTotalCreditCardUsed(
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
    )
    const creditDrawn = getTotalCreditDrawn(
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
    )
    const unlinkedLoans = getUnlinkedLoansOutstanding(
      effectivePositionsData,
      realEstateList,
      targetCurrency,
      exchangeRates,
    )
    if (cardUsed) breakdown["CARD"] = -cardUsed
    if (creditDrawn) breakdown["CREDIT"] = -creditDrawn
    if (unlinkedLoans) breakdown["LOAN"] = -unlinkedLoans

    const total = Object.values(breakdown).reduce(
      (sum, value) => sum + value,
      0,
    )
    return { date: forecastResult.target_date, total, breakdown }
  }, [
    forecastMode,
    forecastResult,
    effectivePositionsData,
    exchangeRates,
    realEstateList,
    targetCurrency,
  ])

  const timelineDefaultHidden = useMemo<string[]>(() => {
    const hidden: string[] = []
    if (!dashboardOptions.includeLoans) hidden.push("LOAN", "CREDIT")
    if (!dashboardOptions.includeCardExpenses) hidden.push("CARD")
    if (!dashboardOptions.includeRealEstate) {
      hidden.push("REAL_ESTATE", "REAL_ESTATE_RESIDENCE")
    } else if (!dashboardOptions.includeResidences) {
      hidden.push("REAL_ESTATE_RESIDENCE")
    }
    return hidden
  }, [
    dashboardOptions.includeLoans,
    dashboardOptions.includeCardExpenses,
    dashboardOptions.includeRealEstate,
    dashboardOptions.includeResidences,
  ])

  const upcomingEventsData = useMemo(() => {
    return upcomingEventsRaw.map(event => ({
      ...event,
      convertedAmount: convertCurrency(
        event.amount,
        event.currency,
        targetCurrency,
        exchangeRates,
      ),
    }))
  }, [upcomingEventsRaw, targetCurrency, exchangeRates])

  // In forecast mode we never apply current pending flows separately because they're implicitly reflected in the forecast snapshot by date.
  const appliedPendingFlows = useMemo(
    () =>
      forecastMode ? [] : dashboardOptions.includePending ? pendingFlows : [],
    [forecastMode, dashboardOptions.includePending, pendingFlows],
  )
  const appliedRealEstateList = useMemo(
    () => filterRealEstateByOptions(realEstateList, dashboardOptions),
    [realEstateList, dashboardOptions],
  )
  const assetDistributionBase = useMemo(
    () =>
      getAssetDistribution(
        effectivePositionsData,
        targetCurrency,
        exchangeRates,
        appliedPendingFlows,
        appliedRealEstateList,
      ),
    [
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
      appliedPendingFlows,
      appliedRealEstateList,
    ],
  )
  const assetDistribution = useMemo(() => {
    if (!forecastMode || !forecastResult) {
      // Round percentages to 1 decimal also in non-forecast mode
      return assetDistributionBase.map(i => ({
        ...i,
        percentage:
          i.percentage != null
            ? Math.round((i.percentage + Number.EPSILON) * 10) / 10
            : i.percentage,
      }))
    }
    // Sum real estate equity at target (respect dashboard options)
    const includeRE = dashboardOptions.includeRealEstate
    // If residences excluded, remove their equity from forecast aggregation
    const excludedResidenceIds =
      includeRE && !dashboardOptions.includeResidences
        ? new Set(
            (realEstateList || [])
              .filter(re => re.basic_info?.is_residence)
              .map(re => re.id),
          )
        : null
    const totalEquity = includeRE
      ? (forecastResult.real_estate || []).reduce((acc, re) => {
          if (excludedResidenceIds && excludedResidenceIds.has(re.id))
            return acc
          return (
            acc +
            convertCurrency(
              re.equity_at_target || 0,
              re.currency,
              targetCurrency,
              exchangeRates,
            )
          )
        }, 0)
      : 0
    let items = [...assetDistributionBase]
    // Apply crypto & commodity appreciation percentage on top of base snapshot
    const cryptoFactor = 1 + (forecastResult.crypto_appreciation || 0)
    const commodityFactor = 1 + (forecastResult.commodity_appreciation || 0)
    items = items.map(i => {
      if (i.type === "CRYPTO") {
        return { ...i, value: i.value * cryptoFactor }
      }
      if (i.type === "COMMODITY") {
        return { ...i, value: i.value * commodityFactor }
      }
      return i
    })
    if (totalEquity > 0) {
      // Replace existing REAL_ESTATE if present
      const idx = items.findIndex(i => i.type === "REAL_ESTATE")
      if (idx >= 0) items.splice(idx, 1)
      items.push({
        type: "REAL_ESTATE",
        value: totalEquity,
        percentage: 0, // will recompute below
        change: 0,
      })
    }
    const totalValue = items.reduce((acc, i) => acc + i.value, 0)
    items = items.map(i => ({
      ...i,
      percentage:
        totalValue > 0
          ? Math.round(((i.value / totalValue) * 100 + Number.EPSILON) * 10) /
            10
          : 0,
    }))
    return items.sort((a, b) => b.value - a.value)
  }, [
    assetDistributionBase,
    forecastMode,
    forecastResult,
    dashboardOptions.includeRealEstate,
    dashboardOptions.includeResidences,
    realEstateList,
    targetCurrency,
    exchangeRates,
  ])
  const entityDistributionBase = useMemo(
    () =>
      getEntityDistribution(
        effectivePositionsData,
        targetCurrency,
        exchangeRates,
        appliedPendingFlows,
        appliedRealEstateList,
        { unknownEntity: t.common.unknownEntity },
      ),
    [
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
      appliedPendingFlows,
      appliedRealEstateList,
      t,
    ],
  )
  const entityDistribution = useMemo(() => {
    if (!forecastMode || !forecastResult) return entityDistributionBase
    const cryptoFactor = 1 + (forecastResult.crypto_appreciation || 0)
    const commodityFactor = 1 + (forecastResult.commodity_appreciation || 0)
    if (cryptoFactor === 1 && commodityFactor === 1)
      return entityDistributionBase
    // Build per-entity base crypto & commodity values from raw positions
    const perEntityDeltas: Record<string, number> = {}
    const pos = effectivePositionsData?.positions || {}
    Object.entries(pos).forEach(([entityId, gp]: any) => {
      let cryptoBase = 0
      let commodityBase = 0
      const cryptoProduct = gp.products?.CRYPTO
      if (cryptoProduct?.entries?.length) {
        cryptoProduct.entries.forEach((w: any) => {
          const mv = typeof w.market_value === "number" ? w.market_value : 0
          const cur = w.currency || targetCurrency
          cryptoBase += convertCurrency(mv, cur, targetCurrency, exchangeRates)
        })
      }
      const commodityProduct = gp.products?.COMMODITY
      if (commodityProduct?.entries?.length) {
        commodityProduct.entries.forEach((c: any) => {
          const mv = typeof c.market_value === "number" ? c.market_value : 0
          const cur = c.currency || targetCurrency
          commodityBase += convertCurrency(
            mv,
            cur,
            targetCurrency,
            exchangeRates,
          )
        })
      }
      const delta =
        cryptoBase * (cryptoFactor - 1) + commodityBase * (commodityFactor - 1)
      if (delta !== 0) perEntityDeltas[entityId] = delta
    })
    // Apply deltas to distribution values
    const adjusted = entityDistributionBase.map(item => ({
      ...item,
      value:
        item.id in perEntityDeltas
          ? item.value + perEntityDeltas[item.id]
          : item.value,
    }))
    const total = adjusted.reduce((s, i) => s + i.value, 0)
    return adjusted
      .map(i => ({
        ...i,
        percentage: total > 0 ? (i.value / total) * 100 : 0,
      }))
      .sort((a, b) => b.value - a.value)
  }, [
    entityDistributionBase,
    forecastMode,
    forecastResult,
    effectivePositionsData,
    targetCurrency,
    exchangeRates,
  ])
  const { entities } = useAppContext()
  const adjustedEntityDistribution = useMemo(() => {
    const contextIds = new Set(entities.map(e => e.id))
    return entityDistribution.map(item => {
      if (contextIds.has(item.id)) {
        return item
      } else if (item.id === "pending-flows") {
        // Handle pending flows entity specifically
        return {
          ...item,
          name: (t.enums?.productType as any)?.PENDING_FLOWS,
        }
      } else if (item.id === "real-estate") {
        return {
          ...item,
          name: (t.enums?.productType as any)?.REAL_ESTATE,
        }
      } else if (item.id === "forecast-cash-delta") {
        return {
          ...item,
          name: t.forecast.cashDeltaEntity,
        }
      } else {
        return {
          ...item,
          name: (t.enums?.productType as any)?.COMMODITY,
        }
      }
    })
  }, [entityDistribution, entities, t])
  const { adjustedTotalAssets, adjustedInvestedAmount, gainPercentage } =
    useMemo(() => {
      if (!forecastMode) {
        const currentSnapshot = computeAdjustedKpis(
          positionsData,
          targetCurrency,
          exchangeRates,
          pendingFlows,
          realEstateList,
          dashboardOptions,
        )
        const investmentTotal = currentSnapshot.investmentTotalAssets
        const investmentInvested = currentSnapshot.investmentInvestedAmount
        const gain =
          investmentInvested > 0
            ? ((investmentTotal - investmentInvested) / investmentInvested) *
              100
            : 0
        return {
          adjustedTotalAssets: currentSnapshot.adjustedTotalAssets,
          adjustedInvestedAmount: investmentInvested,
          gainPercentage: gain,
        }
      }
      const forecastKpis = computeForecastKpis(
        positionsData,
        effectivePositionsData as any,
        targetCurrency,
        exchangeRates,
        [],
        realEstateList,
        forecastResult?.real_estate,
        { ...dashboardOptions, includePending: false },
      )
      // Appreciation deltas (crypto & commodities) not embedded in forecast positions snapshot
      let projectedTotalAssets = forecastKpis.projectedTotalAssets
      let projectedInvestmentTotal = forecastKpis.projectedInvestmentTotalAssets
      if (forecastResult) {
        const cryptoFactor = 1 + (forecastResult.crypto_appreciation || 0)
        const commodityFactor = 1 + (forecastResult.commodity_appreciation || 0)
        if (cryptoFactor !== 1) {
          const baseCrypto = getCryptoPositions(
            positionsData,
            locale,
            settings.general.defaultCurrency,
            exchangeRates,
            { unknown: t.common.unknown, unknownToken: t.common.unknownToken },
          ).reduce((s, c) => s + c.value, 0)
          const appreciatedCrypto = baseCrypto * cryptoFactor
          projectedTotalAssets += appreciatedCrypto - baseCrypto
          projectedInvestmentTotal += appreciatedCrypto - baseCrypto
        }
        if (commodityFactor !== 1) {
          const baseCommodity = getCommodityPositions(
            positionsData,
            locale,
            settings.general.defaultCurrency,
            exchangeRates,
            settings,
            { unknown: t.common.unknown },
          ).reduce((s, c) => s + c.value, 0)
          const appreciatedCommodity = baseCommodity * commodityFactor
          projectedTotalAssets += appreciatedCommodity - baseCommodity
          projectedInvestmentTotal += appreciatedCommodity - baseCommodity
        }
      }
      const investmentInvested = forecastKpis.projectedInvestmentInvestedAmount
      const gain =
        investmentInvested > 0
          ? ((projectedInvestmentTotal - investmentInvested) /
              investmentInvested) *
            100
          : 0
      return {
        adjustedTotalAssets: projectedTotalAssets,
        adjustedInvestedAmount: investmentInvested,
        gainPercentage: gain,
      }
    }, [
      forecastMode,
      positionsData,
      effectivePositionsData,
      targetCurrency,
      exchangeRates,
      pendingFlows,
      realEstateList,
      dashboardOptions,
      forecastResult,
      locale,
      settings,
    ])

  // Base ongoing projects (unfiltered)
  const ongoingProjects = useMemo(
    () =>
      getOngoingProjects(
        effectivePositionsData,
        locale,
        settings.general.defaultCurrency,
        { unknown: t.common.unknown },
      ),
    [effectivePositionsData, locale, settings.general.defaultCurrency, t],
  )
  const stockAndFundPositions = useMemo(
    () =>
      getStockAndFundPositions(
        effectivePositionsData,
        locale,
        settings.general.defaultCurrency,
        exchangeRates,
      ),
    [
      effectivePositionsData,
      locale,
      settings.general.defaultCurrency,
      exchangeRates,
    ],
  )
  const cryptoPositions = useMemo(
    () =>
      getCryptoPositions(
        effectivePositionsData,
        locale,
        settings.general.defaultCurrency,
        exchangeRates,
        { unknown: t.common.unknown, unknownToken: t.common.unknownToken },
      ),
    [
      effectivePositionsData,
      locale,
      settings.general.defaultCurrency,
      exchangeRates,
      t,
    ],
  )
  const commodityPositions = useMemo(
    () =>
      getCommodityPositions(
        effectivePositionsData,
        locale,
        settings.general.defaultCurrency,
        exchangeRates,
        settings,
        { unknown: t.common.unknown },
      ),
    [
      effectivePositionsData,
      locale,
      settings.general.defaultCurrency,
      exchangeRates,
      settings,
      t,
    ],
  )
  // Asset presence flags for conditional forecast inputs
  const hasMarketAssets = useMemo(
    () =>
      stockAndFundPositions.some(
        p => p.type === "FUND" || p.type === "STOCK_ETF",
      ),
    [stockAndFundPositions],
  )
  const hasCryptoAssets = cryptoPositions.length > 0
  const hasCommodityAssets = commodityPositions.length > 0
  const hasMaturingAssets = useMemo(
    () =>
      getAvailableInvestmentTypes(positionsData).some(type =>
        [
          ProductType.DEPOSIT,
          ProductType.FACTORING,
          ProductType.REAL_ESTATE_CF,
          ProductType.ALTERNATIVE,
        ].includes(type),
      ),
    [positionsData],
  )
  const recentTransactions = useMemo(
    () =>
      getRecentTransactions(
        transactions,
        locale,
        settings.general.defaultCurrency,
      ),
    [transactions, locale, settings.general.defaultCurrency],
  )

  const fundItems = useMemo(
    () =>
      stockAndFundPositions
        .filter(p => p.type === "FUND")
        .map((p, index) => ({
          ...p,
          id: `fund-${p.name}-${p.entity}-${p.portfolioName || "default"}-${index}`,
        })),
    [stockAndFundPositions],
  )

  const stockItems = useMemo(
    () =>
      stockAndFundPositions
        .filter(p => p.type === "STOCK_ETF")
        .map((p, index) => ({
          ...p,
          id: `${p.symbol}-stock-${index}-${p.entity}`,
        })),
    [stockAndFundPositions],
  )

  // Apply appreciation in forecast mode for crypto & commodities (excluding stablecoins)
  const cryptoItems = useMemo(() => {
    const factor =
      forecastMode && forecastResult
        ? 1 + (forecastResult.crypto_appreciation || 0)
        : 1
    // Base total for later percentage recompute
    const baseOthersTotal = [...fundItems, ...stockItems].reduce(
      (s, i) => s + i.value,
      0,
    )
    const mapped = cryptoPositions.map((p, index) => {
      const baseValue = p.value
      const normalizedSymbol = (p.symbol || "").toUpperCase()
      const shouldApplyAppreciation =
        factor !== 1 && !stablecoinSymbolsSet.has(normalizedSymbol)
      const value = shouldApplyAppreciation ? baseValue * factor : baseValue
      const tokens = p.tokens?.map(tk => {
        const tokenSymbol = (tk.symbol || "").toUpperCase()
        const shouldApplyTokenAppreciation =
          factor !== 1 && !stablecoinSymbolsSet.has(tokenSymbol)
        const tVal = shouldApplyTokenAppreciation ? tk.value * factor : tk.value
        return {
          ...tk,
          value: tVal,
          formattedValue: formatCurrency(
            tVal,
            locale,
            settings.general.defaultCurrency,
          ),
        }
      })
      let change = p.change
      if (shouldApplyAppreciation && p.initialInvestment > 0) {
        change = ((value - p.initialInvestment) / p.initialInvestment) * 100
      }
      return {
        ...p,
        value,
        change,
        formattedValue: formatCurrency(
          value,
          locale,
          settings.general.defaultCurrency,
        ),
        tokens,
        id: `crypto-${p.symbol}-${p.entities.join("-")}-${p.address}-${index}`,
      }
    })
    // Recompute percentageOfTotalPortfolio after scaling
    const total =
      baseOthersTotal +
      mapped.reduce((s, i) => s + i.value, 0) +
      commodityPositions.reduce((s, i) => s + i.value, 0)
    return mapped.map(m => ({
      ...m,
      percentageOfTotalPortfolio: total > 0 ? (m.value / total) * 100 : 0,
    }))
  }, [
    cryptoPositions,
    forecastMode,
    forecastResult,
    locale,
    settings.general.defaultCurrency,
    fundItems,
    stockItems,
    commodityPositions,
    stablecoinSymbolsSet,
  ])

  const commodityItems = useMemo(() => {
    const factor =
      forecastMode && forecastResult
        ? 1 + (forecastResult.commodity_appreciation || 0)
        : 1
    const baseOthersTotal = [...fundItems, ...stockItems].reduce(
      (s, i) => s + i.value,
      0,
    )
    const baseCryptoTotal = cryptoItems.reduce((s, i) => s + i.value, 0)
    const mapped = commodityPositions.map((p, index) => {
      const baseValue = p.value
      const value = factor !== 1 ? baseValue * factor : baseValue
      let change = p.change
      if (factor !== 1 && p.initialInvestment > 0) {
        change = ((value - p.initialInvestment) / p.initialInvestment) * 100
      }
      return {
        ...p,
        value,
        change,
        formattedValue: formatCurrency(
          value,
          locale,
          settings.general.defaultCurrency,
        ),
        id: `commodity-${p.symbol}-${p.entities.join("-")}-${index}`,
      }
    })
    const total =
      baseOthersTotal +
      baseCryptoTotal +
      mapped.reduce((s, i) => s + i.value, 0)
    return mapped.map(m => ({
      ...m,
      percentageOfTotalPortfolio: total > 0 ? (m.value / total) * 100 : 0,
    }))
  }, [
    commodityPositions,
    forecastMode,
    forecastResult,
    locale,
    settings.general.defaultCurrency,
    fundItems,
    stockItems,
    cryptoItems,
  ])

  // Check if there are any detailed assets to display
  const hasDetailedAssets = [
    fundItems,
    stockItems,
    cryptoItems,
    commodityItems,
  ].some(items => items.length > 0)

  const fundPortfolioColorMap = useMemo(() => {
    const uniqueNames = Array.from(
      new Set(
        fundItems
          .filter(item => item.portfolioName)
          .map(item => item.portfolioName as string),
      ),
    )
    const colors = [
      "bg-emerald-500",
      "bg-blue-500",
      "bg-amber-500",
      "bg-purple-500",
      "bg-cyan-500",
      "bg-orange-500",
      "bg-teal-500",
      "bg-pink-500",
      "bg-lime-500",
      "bg-violet-500",
      "bg-yellow-500",
      "bg-indigo-500",
      "bg-rose-500",
      "bg-sky-500",
      "bg-fuchsia-500",
      "bg-green-500",
    ]
    const mapping = new Map<string, string>()
    uniqueNames.forEach((name, i) => {
      mapping.set(name, colors[i % colors.length])
    })
    return mapping
  }, [fundItems])

  // Projected / current cash for warning (separate from fundPortfolioColorMap memo)
  const projectedCash = useMemo(() => {
    if (forecastMode) {
      return getTotalCash(effectivePositionsData, targetCurrency, exchangeRates)
    }
    return getTotalCash(positionsData, targetCurrency, exchangeRates)
  }, [
    forecastMode,
    effectivePositionsData,
    positionsData,
    targetCurrency,
    exchangeRates,
  ])

  const ITEM_FUND_COLORS = [
    "bg-blue-500",
    "bg-cyan-500",
    "bg-teal-500",
    "bg-emerald-500",
    "bg-green-500",
    "bg-lime-500",
    "bg-blue-600",
    "bg-cyan-600",
    "bg-teal-600",
    "bg-emerald-600",
    "bg-green-600",
    "bg-lime-600",
    "bg-sky-500",
    "bg-sky-600",
    "bg-indigo-500",
    "bg-indigo-600",
    "bg-slate-500",
  ]
  const ITEM_STOCK_COLORS = [
    "bg-violet-500",
    "bg-purple-500",
    "bg-fuchsia-500",
    "bg-pink-500",
    "bg-rose-500",
    "bg-red-500",
    "bg-violet-600",
    "bg-purple-600",
    "bg-fuchsia-600",
    "bg-pink-600",
    "bg-rose-600",
    "bg-red-600",
    "bg-indigo-700",
    "bg-purple-700",
    "bg-fuchsia-700",
    "bg-pink-700",
    "bg-rose-700",
  ]

  const ITEM_CRYPTO_COLORS = [
    "bg-orange-500",
    "bg-amber-500",
    "bg-yellow-500",
    "bg-orange-600",
    "bg-amber-600",
    "bg-yellow-600",
    "bg-red-400",
    "bg-pink-400",
    "bg-purple-400",
    "bg-orange-400",
    "bg-amber-400",
    "bg-yellow-400",
    "bg-stone-500",
    "bg-neutral-500",
    "bg-gray-500",
    "bg-zinc-500",
    "bg-slate-600",
  ]

  const ITEM_COMMODITY_COLORS = [
    "bg-yellow-500",
    "bg-amber-500",
    "bg-orange-500",
    "bg-yellow-600",
    "bg-amber-600",
    "bg-orange-600",
    "bg-lime-500",
    "bg-green-500",
    "bg-emerald-500",
    "bg-teal-500",
    "bg-cyan-500",
    "bg-blue-500",
    "bg-indigo-500",
    "bg-purple-500",
    "bg-pink-500",
    "bg-rose-500",
    "bg-red-500",
  ]

  const ENTITY_COLORS = [
    "#8b5cf6",
    "#06b6d4",
    "#10b981",
    "#f59e0b",
    "#ef4444",
    "#3b82f6",
    "#84cc16",
    "#f97316",
    "#ec4899",
    "#8b5cf6",
    "#14b8a6",
    "#a855f7",
  ]

  const entityColorMap = useMemo(() => {
    const mapping = new Map<string, string>()
    entityDistribution.forEach((entity, index) => {
      mapping.set(entity.id, ENTITY_COLORS[index % ENTITY_COLORS.length])
    })
    return mapping
  }, [entityDistribution])

  const shuffle = <T,>(arr: T[]): T[] =>
    arr
      .map(value => ({ value, sort: Math.random() }))
      .sort((a, b) => a.sort - b.sort)
      .map(({ value }) => value)

  const shuffledFundItemColors = useMemo(() => shuffle(ITEM_FUND_COLORS), [])
  const shuffledStockItemColors = useMemo(() => shuffle(ITEM_STOCK_COLORS), [])
  const shuffledCryptoItemColors = useMemo(
    () => shuffle(ITEM_CRYPTO_COLORS),
    [],
  )
  const shuffledCommodityItemColors = useMemo(
    () => shuffle(ITEM_COMMODITY_COLORS),
    [],
  )

  const getItemColorByIndex = (
    index: number,
    type: "FUND" | "STOCK_ETF" | "CRYPTO" | "CRYPTO_TOKEN" | "COMMODITY",
  ) => {
    const colors =
      type === "FUND"
        ? shuffledFundItemColors
        : type === "STOCK_ETF"
          ? shuffledStockItemColors
          : type === "CRYPTO" || type === "CRYPTO_TOKEN"
            ? shuffledCryptoItemColors
            : shuffledCommodityItemColors
    return colors[index % colors.length]
  }

  const handleScroll = () => {
    if (projectsContainerRef.current) {
      const { scrollLeft, scrollWidth, clientWidth } =
        projectsContainerRef.current
      setShowLeftScroll(scrollLeft > 0)
      setShowRightScroll(scrollLeft < scrollWidth - clientWidth - 10)
    }
  }

  const scrollProjects = (direction: "left" | "right") => {
    if (projectsContainerRef.current) {
      const scrollAmount = 300
      const newScrollLeft =
        direction === "left"
          ? projectsContainerRef.current.scrollLeft - scrollAmount
          : projectsContainerRef.current.scrollLeft + scrollAmount

      projectsContainerRef.current.scrollTo({
        left: newScrollLeft,
        behavior: "smooth",
      })
    }
  }

  // Fetch upcoming events from API
  useEffect(() => {
    if (forecastMode) {
      setUpcomingEventsRaw([])
      return
    }

    const fetchUpcomingEvents = async () => {
      setUpcomingEventsLoading(true)
      try {
        const tomorrow = new Date()
        tomorrow.setDate(tomorrow.getDate() + 1)
        const nextMonth = new Date()
        nextMonth.setMonth(nextMonth.getMonth() + 1)

        const fromDate = tomorrow.toISOString().split("T")[0]
        const toDate = nextMonth.toISOString().split("T")[0]

        const response = await getMoneyEvents({
          from_date: fromDate,
          to_date: toDate,
        })

        const mappedEvents = response.events
          .map(event => {
            const nextDate = new Date(event.date)
            const today = new Date()
            today.setHours(0, 0, 0, 0)
            const daysUntil = Math.ceil(
              (nextDate.getTime() - today.getTime()) / (1000 * 60 * 60 * 24),
            )

            let kind: "flow" | "contribution" | "maturity"
            let recurring: boolean

            if (event.type === MoneyEventType.CONTRIBUTION) {
              kind = "contribution"
              recurring = true
            } else if (event.type === MoneyEventType.PERIODIC_FLOW) {
              kind = "flow"
              recurring = true
            } else if (event.type === MoneyEventType.MATURITY) {
              kind = "maturity"
              recurring = false
            } else {
              kind = "flow"
              recurring = false
            }

            const isEarning = event.amount > 0

            return {
              kind,
              id: event.id || `event-${event.name}-${event.date}`,
              name: event.name,
              direction: isEarning ? ("in" as const) : ("out" as const),
              recurring,
              nextDate,
              daysUntil,
              amount: Math.abs(event.amount),
              currency: event.currency,
              productType: event.product_type ?? undefined,
            }
          })
          .filter(e => e.daysUntil >= 0)
          .sort((a, b) => a.nextDate.getTime() - b.nextDate.getTime())
          .slice(0, 5)

        setUpcomingEventsRaw(mappedEvents)
      } catch (error) {
        console.error("Failed to fetch upcoming events:", error)
        setUpcomingEventsRaw([])
      } finally {
        setUpcomingEventsLoading(false)
      }
    }

    fetchUpcomingEvents()
  }, [forecastMode])

  const isLoading =
    isInitialLoading || (transactionsLoading && !isNarrowViewport)
  if (isLoading) {
    return (
      <div className="flex justify-center items-center h-[70vh]">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  const error =
    financialDataError || (!isNarrowViewport ? transactionsError : null)
  if (error) {
    return (
      <div className="flex flex-col items-center justify-center h-[70vh] text-center">
        <AlertCircle className="h-12 w-12 text-red-500 mb-4" />
        <h2 className="text-2xl font-bold mb-4">{t.common.error}</h2>
        <p className="text-gray-500 dark:text-gray-400 mb-8 max-w-md">
          {error}
        </p>
        <Button
          onClick={() => {
            invalidateTransactionsCache()
            refreshFinancialData()
            fetchTransactionsData()
            refreshExchangeRates()
          }}
        >
          {t.common.retry}
        </Button>
      </div>
    )
  }

  if (!exchangeRates) {
    return (
      <div className="flex justify-center items-center h-[70vh]">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  const renderUpcomingCard = () => (
    <Card className="-mx-6 md:mx-0 rounded-none md:rounded-lg border-x-0 md:border-x">
      <CardHeader className="flex flex-row items-center justify-between pb-3 gap-2">
        <CardTitle className="text-lg font-bold flex items-center">
          <CalendarDays className="h-5 w-5 mr-2 text-primary" />
          {t.dashboard.upcomingFlows}
        </CardTitle>
        {!forecastMode && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => navigate("/management/recurring")}
            className="text-xs px-2 py-1 h-auto min-h-0"
          >
            <ArrowRight className="h-3 w-3 mr-1" />
            {t.dashboard.manageFlows}
          </Button>
        )}
      </CardHeader>
      <CardContent className="pt-0">
        {forecastMode && (
          <div className="flex flex-col items-center justify-center py-6 text-center text-sm text-muted-foreground">
            <TrendingUpDown className="h-8 w-8 mb-2 opacity-60" />
            <p>{t.forecast.notShowing}</p>
          </div>
        )}
        {!forecastMode && upcomingEventsLoading && (
          <div className="flex justify-center items-center py-6">
            <LoadingSpinner size="sm" />
          </div>
        )}
        {!forecastMode &&
          !upcomingEventsLoading &&
          upcomingEventsData.length === 0 && (
            <div className="flex flex-col items-center justify-center py-6 text-center text-sm text-muted-foreground">
              <CalendarDays className="h-8 w-8 mb-2 opacity-60" />
              <p>{t.dashboard.noUpcomingFlows}</p>
            </div>
          )}
        {!forecastMode &&
          !upcomingEventsLoading &&
          upcomingEventsData.length > 0 && (
            <div className="space-y-0 -mx-6">
              {upcomingEventsData.map((item, index) => {
                const isEarning = item.direction === "in"
                const urgencyInfo = getDateUrgencyInfo(
                  item.nextDate.toISOString().split("T")[0],
                )
                const fullName = item.name || ""
                const displayName = fullName
                const amountColorClass =
                  item.kind === "contribution"
                    ? "text-foreground"
                    : item.kind === "maturity" || isEarning
                      ? "text-green-600"
                      : "text-red-600"
                const amountPrefix =
                  item.kind === "contribution"
                    ? ""
                    : item.kind === "maturity" || isEarning
                      ? "+"
                      : "-"
                const itemKey = `${item.kind}-${item.id}-${index}`
                const isExpanded = expandedUpcomingId === itemKey
                const icon =
                  item.kind === "contribution" ? (
                    <PiggyBank className="h-4 w-4 text-blue-500" />
                  ) : item.kind === "maturity" && item.productType ? (
                    <span>
                      {getIconForAssetType(item.productType, "h-4 w-4", null)}
                    </span>
                  ) : item.recurring ? (
                    <CalendarSync
                      className={`h-4 w-4 ${isEarning ? "text-green-500" : "text-red-500"}`}
                    />
                  ) : (
                    <HandCoins
                      className={`h-4 w-4 ${isEarning ? "text-green-500" : "text-red-500"}`}
                    />
                  )
                const badge = urgencyInfo?.show && (
                  <Badge
                    variant={
                      urgencyInfo.urgencyLevel === "urgent"
                        ? "destructive"
                        : urgencyInfo.urgencyLevel === "soon"
                          ? "default"
                          : "outline"
                    }
                    className="text-[10px] leading-tight px-1.5 py-0 h-4 flex-shrink-0 whitespace-nowrap inline-flex items-center justify-center"
                  >
                    {urgencyInfo.timeText}
                  </Badge>
                )
                const amountEl = (
                  <p
                    className={`text-sm font-semibold flex-shrink-0 text-right ${amountColorClass}`}
                  >
                    <Sensitive>
                      {amountPrefix}
                      <FormattedMarketValue
                        value={formatCurrency(
                          Math.abs(item.convertedAmount),
                          locale,
                          settings.general.defaultCurrency,
                        )}
                        locale={locale}
                      />
                    </Sensitive>
                  </p>
                )
                return (
                  <div
                    key={itemKey}
                    className="px-6 py-3 border-b last:border-b-0 cursor-pointer select-none"
                    onClick={() =>
                      setExpandedUpcomingId(isExpanded ? null : itemKey)
                    }
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="flex-shrink-0">{icon}</div>
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        <p className="font-medium text-sm truncate">
                          {displayName}
                        </p>
                        {badge}
                      </div>
                      {amountEl}
                    </div>
                    <AnimatePresence initial={false}>
                      {isExpanded && (
                        <motion.div
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={{ duration: 0.2, ease: "easeInOut" }}
                          className="overflow-hidden"
                        >
                          <p className="font-medium text-sm mt-2 pl-7 break-words text-muted-foreground">
                            {fullName}
                          </p>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                )
              })}
            </div>
          )}
      </CardContent>
    </Card>
  )

  // Utility function for date urgency (copied from PendingMoneyPage)
  const getDateUrgencyInfo = (dateString: string | undefined) => {
    if (!dateString) return null
    const targetDate = new Date(dateString)
    const today = new Date()
    today.setHours(0, 0, 0, 0)
    targetDate.setHours(0, 0, 0, 0)
    const diffTime = targetDate.getTime() - today.getTime()
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24))
    if (diffDays === 0) {
      return {
        show: true,
        urgencyLevel: "urgent" as const,
        timeText: t.management.today,
      }
    }
    if (diffDays === 1) {
      return {
        show: true,
        urgencyLevel: "urgent" as const,
        timeText: t.management.tomorrow,
      }
    }
    if (diffDays <= 7) {
      return {
        show: true,
        urgencyLevel: "soon" as const,
        timeText: `${diffDays}d`,
      }
    }
    if (diffDays <= 30) {
      return {
        show: true,
        urgencyLevel: "normal" as const,
        timeText: `${diffDays}d`,
      }
    }
    return {
      show: true,
      urgencyLevel: "normal" as const,
      timeText: formatDate(dateString, locale),
    }
  }

  const getInvestmentRouteForProject = (assetType: string) => {
    const routeMap: Record<string, string> = {
      FACTORING: "/investments/factoring",
      DEPOSIT: "/investments/deposits",
      REAL_ESTATE_CF: "/investments/real-estate-cf",
      ALTERNATIVE: "/investments/alternatives",
      CROWDLENDING: "/investments/crowdlending",
    }
    return routeMap[assetType] || null
  }

  return (
    <div className="space-y-6">
      {forecastLoading ? (
        <div className="flex justify-center items-center h-[70vh]">
          <LoadingSpinner size="lg" />
        </div>
      ) : (
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          className="space-y-6"
        >
          <div className="flex flex-row items-center justify-between gap-3">
            <h1 className="text-3xl font-bold flex-shrink-0 whitespace-nowrap">
              {t.common.dashboard}
            </h1>
            <div className="flex items-center gap-2 justify-end flex-nowrap">
              {/* Forecast active indicator / trigger */}
              <Popover open={forecastOpen} onOpenChange={setForecastOpen}>
                <PopoverTrigger asChild>
                  <Button
                    variant={forecastMode ? "default" : "outline"}
                    className={`flex items-center h-9 px-3 text-sm ${__CONNECTIONS__ ? "[@media(max-width:450px)]:w-9 [@media(max-width:450px)]:px-0 [@media(max-width:450px)]:justify-center" : ""}`}
                  >
                    <TrendingUpDown
                      className={`h-4 w-4 flex-shrink-0 ${__CONNECTIONS__ ? "mr-0 [@media(min-width:450px)]:mr-1" : "mr-1"}`}
                    />
                    <span
                      className={
                        __CONNECTIONS__
                          ? "hidden [@media(min-width:450px)]:inline whitespace-nowrap"
                          : "whitespace-nowrap"
                      }
                    >
                      {forecastMode && forecastResult
                        ? formatDate(forecastResult.target_date, locale)
                        : t.forecast.title}
                    </span>
                    {forecastMode && (
                      <span
                        onClick={e => {
                          e.stopPropagation()
                          setForecastResult(null)
                          setForecastTargetDate("")
                          setForecastAnnualIncrease("")
                          setForecastAnnualCryptoIncrease("")
                          setForecastAnnualCommodityIncrease("")
                          setForecastIncludeRETaxes(true)
                          setTypedWithholding(null)
                        }}
                        className="ml-2 text-xs font-semibold opacity-80 hover:opacity-100 cursor-pointer"
                        aria-label={t.forecast.close}
                      >
                        ×
                      </span>
                    )}
                  </Button>
                </PopoverTrigger>
                <PopoverContent className="w-80 z-[50]" align="end">
                  <div className="space-y-3">
                    <h4 className="text-lg font-semibold">
                      {t.forecast.title}
                    </h4>
                    <div className="space-y-1">
                      <label className="text-xs font-medium">
                        {t.forecast.targetDate}
                      </label>
                      <DatePicker
                        value={forecastTargetDate}
                        onChange={setForecastTargetDate}
                        placeholder={t.forecast.targetDate}
                      />
                    </div>
                    {hasMarketAssets && (
                      <div className="space-y-1">
                        <label className="text-xs font-medium flex items-center justify-between">
                          <span>{t.forecast.avgAnnualIncrease}</span>
                          <span className="text-[10px] text-muted-foreground">
                            %
                          </span>
                        </label>
                        <DecimalInput
                          allowNegative
                          value={forecastAnnualIncrease}
                          onStringChange={setForecastAnnualIncrease}
                          className="w-full h-9 px-2 text-sm"
                          placeholder="0.0"
                        />
                      </div>
                    )}
                    {hasCryptoAssets && (
                      <div className="space-y-1">
                        <label className="text-xs font-medium flex items-center justify-between">
                          <span>{t.forecast.avgAnnualCryptoIncrease}</span>
                          <span className="text-[10px] text-muted-foreground">
                            %
                          </span>
                        </label>
                        <DecimalInput
                          allowNegative
                          value={forecastAnnualCryptoIncrease}
                          onStringChange={setForecastAnnualCryptoIncrease}
                          className="w-full h-9 px-2 text-sm"
                          placeholder="0.0"
                        />
                      </div>
                    )}
                    {hasCommodityAssets && (
                      <div className="space-y-1">
                        <label className="text-xs font-medium flex items-center justify-between">
                          <span>{t.forecast.avgAnnualCommodityIncrease}</span>
                          <span className="text-[10px] text-muted-foreground">
                            %
                          </span>
                        </label>
                        <DecimalInput
                          allowNegative
                          value={forecastAnnualCommodityIncrease}
                          onStringChange={setForecastAnnualCommodityIncrease}
                          className="w-full h-9 px-2 text-sm"
                          placeholder="0.0"
                        />
                      </div>
                    )}
                    {hasMaturingAssets && (
                      <div className="space-y-1">
                        <label className="text-xs font-medium flex items-center justify-between">
                          <span>{t.forecast.interestWithholding}</span>
                          <span className="text-[10px] text-muted-foreground">
                            %
                          </span>
                        </label>
                        <DecimalInput
                          value={forecastWithholding}
                          onStringChange={setTypedWithholding}
                          className="w-full h-9 px-2 text-sm"
                          placeholder="0.0"
                        />
                        <p className="text-[10px] text-muted-foreground">
                          {t.forecast.interestWithholdingHint}
                        </p>
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-2">
                      {(realEstateList?.length ?? 0) > 0 && (
                        <div className="flex items-center gap-1.5 min-w-0 flex-1">
                          <label className="text-xs text-muted-foreground truncate cursor-pointer">
                            {t.forecast.includeRealEstateTaxes}
                          </label>
                          <Switch
                            checked={forecastIncludeRETaxes}
                            onCheckedChange={val =>
                              setForecastIncludeRETaxes(Boolean(val))
                            }
                            className="scale-75 origin-left flex-shrink-0"
                          />
                        </div>
                      )}
                      <div className="flex gap-2 flex-shrink-0 ml-auto">
                        {forecastMode && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setForecastResult(null)
                              setForecastTargetDate("")
                              setForecastAnnualIncrease("")
                              setForecastAnnualCryptoIncrease("")
                              setForecastAnnualCommodityIncrease("")
                              setForecastIncludeRETaxes(true)
                              setTypedWithholding(null)
                            }}
                            className="text-xs"
                          >
                            {t.forecast.reset}
                          </Button>
                        )}
                        <Button
                          size="sm"
                          disabled={
                            !forecastTargetDate ||
                            forecastLoading ||
                            (!!forecastTargetDate &&
                              new Date(forecastTargetDate) <= new Date())
                          }
                          onClick={async () => {
                            try {
                              setForecastLoading(true)
                              const result = await getForecast({
                                target_date: forecastTargetDate,
                                avg_annual_market_increase:
                                  forecastAnnualIncrease
                                    ? parseFloat(
                                        forecastAnnualIncrease.replace(
                                          ",",
                                          ".",
                                        ),
                                      ) / 100
                                    : null,
                                avg_annual_crypto_increase:
                                  forecastAnnualCryptoIncrease
                                    ? parseFloat(
                                        forecastAnnualCryptoIncrease.replace(
                                          ",",
                                          ".",
                                        ),
                                      ) / 100
                                    : null,
                                avg_annual_commodity_increase:
                                  forecastAnnualCommodityIncrease
                                    ? parseFloat(
                                        forecastAnnualCommodityIncrease.replace(
                                          ",",
                                          ".",
                                        ),
                                      ) / 100
                                    : null,
                                include_real_estate_taxes:
                                  forecastIncludeRETaxes,
                                interest_withholding_rate:
                                  (parseFloat(forecastWithholding) || 0) / 100,
                              })
                              setForecastResult(result)
                              setForecastOpen(false)
                            } catch (err) {
                              console.error("Forecast error", err)
                            } finally {
                              setForecastLoading(false)
                            }
                          }}
                          className="h-7 w-7 p-0"
                        >
                          {forecastLoading ? (
                            t.common.loading
                          ) : (
                            <ArrowRight className="h-4 w-4" />
                          )}
                        </Button>
                      </div>
                    </div>
                    <p className="text-[10px] text-muted-foreground">
                      {t.forecast.disclaimer}
                    </p>
                  </div>
                </PopoverContent>
              </Popover>
              {__CONNECTIONS__ && <EntityRefreshDropdown />}
            </div>
          </div>

          {!hasData ? (
            <AnimatedContainer
              skipAnimation={skipAnimations}
              delay={0.2}
              className="flex flex-col items-center justify-center h-[70vh] text-center"
            >
              <BarChart3 className="h-16 w-16 text-gray-400 mb-6" />
              <h2 className="text-2xl font-bold mb-3">
                {t.dashboard.noDataTitle}
              </h2>
              <p className="text-gray-500 dark:text-gray-400 mb-6 max-w-md">
                {__CONNECTIONS__
                  ? t.dashboard.noDataSubtitle
                  : t.dashboard.noDataSubtitleStore}
              </p>
              {__CONNECTIONS__ ? (
                <Button onClick={() => navigate("/entities")}>
                  {t.dashboard.connectEntitiesButton}
                </Button>
              ) : (
                <Button onClick={() => navigate("/investments")}>
                  {t.dashboard.goToAssetsButton}
                </Button>
              )}
            </AnimatedContainer>
          ) : (
            <div className="space-y-6">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <AnimatedContainer
                  skipAnimation={skipAnimations}
                  delay={0.1}
                  className="lg:col-span-7"
                >
                  <Card className="-mx-6 md:mx-0 rounded-none md:rounded-lg border-x-0 md:border-x">
                    <CardContent className="pt-6">
                      <PortfolioDonutChart
                        totalValue={adjustedTotalAssets}
                        investedAmount={adjustedInvestedAmount}
                        gainPercentage={gainPercentage}
                        currency={settings.general.defaultCurrency}
                        assetDistribution={assetDistribution}
                        entityDistribution={adjustedEntityDistribution}
                        entityColorMap={entityColorMap}
                        entities={entities}
                        exposurePositions={stockAndFundPositions}
                        distributionView={distributionView}
                        setDistributionView={setDistributionView}
                        forecastMode={forecastMode}
                        dashboardOptions={dashboardOptions}
                        setDashboardOptions={setDashboardOptions}
                      />
                      {forecastMode && projectedCash < 0 && (
                        <div className="mt-4 flex items-start gap-3 rounded-md border border-amber-400/60 bg-amber-100/70 dark:bg-amber-900/40 px-3 py-2.5 text-sm">
                          <div className="shrink-0 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-300 p-1.5 ring-1 ring-amber-500/30">
                            <AlertCircle className="h-5 w-5" />
                          </div>
                          <div className="space-y-0.5">
                            <p className="font-semibold text-amber-800 dark:text-amber-200 tracking-tight">
                              {t.forecast.negativeCashWarningTitle}
                            </p>
                            <p className="text-amber-800/90 dark:text-amber-100/80 leading-snug">
                              <Sensitive>
                                {t.forecast.negativeCashWarning.replace(
                                  "{amount}",
                                  formatCurrency(
                                    projectedCash,
                                    locale,
                                    settings.general.defaultCurrency,
                                  ),
                                )}
                              </Sensitive>
                            </p>
                          </div>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                </AnimatedContainer>

                <AnimatedContainer
                  skipAnimation={skipAnimations}
                  delay={0.2}
                  className="lg:col-span-5"
                >
                  {renderUpcomingCard()}
                </AnimatedContainer>
              </div>

              <AnimatedContainer skipAnimation={skipAnimations} delay={0.25}>
                <NetWorthTimelineCard
                  todayPoint={timelineTodayPoint}
                  forecastPoint={timelineForecastPoint}
                  defaultHiddenTypes={timelineDefaultHidden}
                />
              </AnimatedContainer>

              {ongoingProjects.length > 0 ? (
                <AnimatedContainer skipAnimation={skipAnimations} delay={0.3}>
                  {/* Ongoing investments (full-width, no card background) */}
                  <div className="relative w-full">
                    <div className="flex flex-row items-center justify-between pb-3">
                      <div>
                        <h2 className="text-lg font-bold flex items-center">
                          <TrendingUp className="h-5 w-5 mr-2 text-primary" />
                          {t.dashboard.ongoingProjects}
                        </h2>
                      </div>
                      {ongoingProjects.length > 3 && (
                        <div className="flex space-x-1">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => scrollProjects("left")}
                            disabled={!showLeftScroll}
                            className={`h-7 w-7 p-0 ${
                              !showLeftScroll
                                ? "opacity-50 cursor-not-allowed"
                                : ""
                            }`}
                          >
                            <ChevronLeft className="h-3 w-3" />
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => scrollProjects("right")}
                            disabled={!showRightScroll}
                            className={`h-7 w-7 p-0 ${
                              !showRightScroll
                                ? "opacity-50 cursor-not-allowed"
                                : ""
                            }`}
                          >
                            <ChevronRight className="h-3 w-3" />
                          </Button>
                        </div>
                      )}
                    </div>
                    {/* Full-bleed horizontal scroller */}
                    <div className="-mx-4 sm:-mx-6">
                      <div
                        ref={projectsContainerRef}
                        className="flex overflow-x-auto overflow-y-visible space-x-3 scrollbar-none px-4 sm:px-6 pb-4"
                        onScroll={handleScroll}
                        style={{
                          scrollbarWidth: "none",
                          msOverflowStyle: "none",
                        }}
                      >
                        {ongoingProjects.map((project, index) => {
                          const status = getDaysStatus(
                            project.maturity,
                            t,
                            project.extendedMaturity,
                            forecastMode && forecastResult
                              ? new Date(forecastResult.target_date)
                              : null,
                          )
                          const route = getInvestmentRouteForProject(
                            project.type,
                          )
                          return (
                            <Card
                              key={index}
                              className={`flex-shrink-0 w-[280px] ${route ? "cursor-pointer hover:border-primary/40 transition-colors" : ""}`}
                              onClick={() => route && navigate(route)}
                              role={route ? "button" : undefined}
                              tabIndex={route ? 0 : -1}
                              onKeyDown={e => {
                                if (
                                  route &&
                                  (e.key === "Enter" || e.key === " ")
                                ) {
                                  e.preventDefault()
                                  navigate(route)
                                }
                              }}
                            >
                              <CardContent className="p-3 flex flex-col justify-between h-full">
                                <div>
                                  <div className="flex justify-between items-start mb-2">
                                    <div className="flex-grow mr-2 min-w-0">
                                      <h3
                                        className="font-medium text-sm truncate"
                                        title={project.name}
                                      >
                                        {project.name}
                                      </h3>
                                      <div className="flex items-center text-xs text-muted-foreground mt-0.5">
                                        <Badge
                                          variant="outline"
                                          className="mr-1.5 text-[10px] py-0 px-1"
                                        >
                                          {project.entity}
                                        </Badge>
                                        <div className="flex items-center">
                                          {getIconForAssetType(project.type)}
                                          <span className="ml-1 capitalize text-[10px]">
                                            {t.enums &&
                                            t.enums.productType &&
                                            (t.enums.productType as any)[
                                              project.type
                                            ]
                                              ? (t.enums.productType as any)[
                                                  project.type
                                                ]
                                              : project.type
                                                  .toLowerCase()
                                                  .replace(/_/g, " ")}
                                          </span>
                                        </div>
                                      </div>
                                    </div>
                                    <Badge
                                      variant="outline"
                                      className={`flex-shrink-0 h-auto px-1.5 py-0.5 text-center text-[10px] whitespace-nowrap ${
                                        status.isDelayed
                                          ? "bg-red-100 text-red-800 dark:bg-red-900/20 dark:text-red-300"
                                          : status.days < 30
                                            ? "bg-amber-100 text-amber-800 dark:bg-amber-900/20 dark:text-amber-300"
                                            : "bg-gray-100 text-gray-800 dark:bg-gray-700 dark:text-gray-300"
                                      }`}
                                    >
                                      <span className="font-semibold inline-flex items-center gap-1">
                                        {status.usedExtendedMaturity && (
                                          <CalendarPlus className="h-3 w-3" />
                                        )}
                                        {status.statusText}
                                      </span>
                                    </Badge>
                                  </div>
                                </div>
                                <div className="space-y-1 mt-auto">
                                  <div className="flex justify-between text-[10px] text-muted-foreground">
                                    <span>{t.dashboard.maturity}</span>
                                    <span>
                                      {formatDate(
                                        status.usedExtendedMaturity &&
                                          project.extendedMaturity
                                          ? project.extendedMaturity
                                          : project.maturity,
                                        locale,
                                      )}
                                    </span>
                                  </div>
                                  <div className="flex justify-between items-start mb-2">
                                    <p className="text-base font-semibold">
                                      <Sensitive>
                                        <FormattedMarketValue
                                          value={project.formattedValue}
                                          locale={locale}
                                        />
                                      </Sensitive>
                                    </p>
                                    {(() => {
                                      const isLate =
                                        status.isDelayed &&
                                        project.type === "FACTORING" &&
                                        project.lateInterestRate != null &&
                                        project.lateInterestRate > 0
                                      if (isLate) {
                                        return (
                                          <div className="flex items-center gap-1">
                                            <p className="text-[9px] text-muted-foreground">
                                              <Sensitive>
                                                {formatPercentage(
                                                  project.roi,
                                                  locale,
                                                )}
                                              </Sensitive>
                                            </p>
                                            <p className="text-base font-semibold text-green-600">
                                              <Sensitive>
                                                {formatPercentage(
                                                  project.lateInterestRate!,
                                                  locale,
                                                )}
                                              </Sensitive>
                                            </p>
                                          </div>
                                        )
                                      }
                                      return (
                                        <p className="text-base font-semibold text-green-600">
                                          <Sensitive>
                                            {formatPercentage(
                                              project.roi,
                                              locale,
                                            )}
                                          </Sensitive>
                                        </p>
                                      )
                                    })()}
                                  </div>
                                </div>
                              </CardContent>
                            </Card>
                          )
                        })}
                      </div>
                    </div>
                  </div>
                </AnimatedContainer>
              ) : null}

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <AnimatedContainer
                  skipAnimation={skipAnimations}
                  delay={0.4}
                  className="lg:col-span-7"
                >
                  <div className="flex flex-col lg:rounded-lg lg:border lg:bg-card lg:text-card-foreground lg:shadow-sm">
                    <div className="flex flex-col space-y-1.5 py-4 lg:p-6">
                      <h3 className="text-lg font-bold flex items-center leading-none tracking-tight">
                        <ListCollapse className="h-5 w-5 mr-2 text-primary" />
                        {t.dashboard.stocksAndFunds.title}
                      </h3>
                    </div>
                    <div className="flex-grow flex flex-col space-y-3 lg:p-4 lg:pt-0 overflow-hidden min-h-[350px] max-h-[650px]">
                      {fundItems.length > 0 ||
                      stockItems.length > 0 ||
                      cryptoItems.length > 0 ||
                      commodityItems.length > 0 ? (
                        <div className="flex flex-grow space-x-3 overflow-hidden">
                          <div className="flex-grow space-y-2 overflow-y-auto scrollbar-thin pr-2">
                            {fundItems.length > 0 ? (
                              <div className="pb-2">
                                <h3 className="text-sm font-semibold mb-1.5 text-muted-foreground sticky top-0 bg-gray-50 lg:bg-card dark:bg-black lg:dark:bg-card z-10 py-1 flex items-center gap-2">
                                  {getIconForAssetType(
                                    "FUND",
                                    "h-4 w-4 text-foreground",
                                  )}
                                  {t.dashboard.stocksAndFunds.funds}
                                </h3>
                                {fundItems.map((item, index) => (
                                  <div
                                    key={item.id}
                                    className="flex items-stretch space-x-2 py-3 border-b border-border last:border-b-0"
                                  >
                                    <div
                                      className={`flex-shrink-0 w-1 rounded-sm ${getItemColorByIndex(index, "FUND")}`}
                                    ></div>
                                    <div className="flex-grow min-w-0">
                                      <div className="flex justify-between items-center">
                                        <div className="flex items-center flex-1 min-w-0 mr-2">
                                          <span
                                            className="font-medium truncate text-base"
                                            title={item.name}
                                          >
                                            {item.name}
                                          </span>
                                          {item.portfolioName && (
                                            <Badge
                                              className={`ml-2 py-0.5 px-1.5 text-[10px] leading-tight rounded-md ${fundPortfolioColorMap.get(item.portfolioName as string) || "bg-gray-400"} ${(fundPortfolioColorMap.get(item.portfolioName as string) || "bg-gray-400").replace("bg-", "hover:bg-")} text-white`}
                                              title={item.portfolioName}
                                            >
                                              <span className="truncate max-w-[120px]">
                                                {item.portfolioName}
                                              </span>
                                            </Badge>
                                          )}
                                        </div>
                                        <span className="font-semibold whitespace-nowrap text-sm">
                                          <Sensitive>
                                            {item.formattedValue}
                                          </Sensitive>
                                        </span>
                                      </div>

                                      <div className="flex justify-between items-center text-muted-foreground text-xs mt-0.5">
                                        <Badge
                                          variant="outline"
                                          className="py-0.5 px-1.5 text-[10px] leading-tight"
                                        >
                                          {item.entity}
                                        </Badge>
                                        {item.change !== 0 && (
                                          <span
                                            className={`whitespace-nowrap ${item.change >= 0 ? "text-green-500" : "text-red-500"}`}
                                          >
                                            <Sensitive>
                                              {formatPercentage(
                                                item.change,
                                                locale,
                                              )}
                                            </Sensitive>
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            ) : null}

                            {stockItems.length > 0 ? (
                              <div className="pb-2">
                                <h3 className="text-sm font-semibold mb-1.5 text-muted-foreground sticky top-0 bg-gray-50 lg:bg-card dark:bg-black lg:dark:bg-card z-10 py-1 flex items-center gap-2">
                                  {getIconForAssetType(
                                    "STOCK_ETF",
                                    "h-4 w-4 text-foreground",
                                  )}
                                  {t.dashboard.stocksAndFunds.stocksEtfs}
                                </h3>
                                {stockItems.map((item, index) => (
                                  <div
                                    key={item.id}
                                    className="flex items-stretch space-x-2 py-3 border-b border-border last:border-b-0"
                                  >
                                    <div
                                      className={`flex-shrink-0 w-1 rounded-sm ${getItemColorByIndex(index, "STOCK_ETF")}`}
                                    ></div>
                                    <div className="flex-grow min-w-0">
                                      <div className="flex justify-between items-center">
                                        <span
                                          className="font-medium truncate flex-1 mr-2 text-base"
                                          title={item.name}
                                        >
                                          {item.name}
                                        </span>
                                        <span className="font-semibold whitespace-nowrap text-sm">
                                          <Sensitive>
                                            {item.formattedValue}
                                          </Sensitive>
                                        </span>
                                      </div>
                                      <div className="flex justify-between items-center text-muted-foreground text-xs mt-0.5">
                                        <Badge
                                          variant="outline"
                                          className="py-0.5 px-1.5 text-[10px] leading-tight"
                                        >
                                          {item.entity}
                                        </Badge>
                                        {item.change !== 0 && (
                                          <span
                                            className={`whitespace-nowrap ${item.change >= 0 ? "text-green-500" : "text-red-500"}`}
                                          >
                                            <Sensitive>
                                              {formatPercentage(
                                                item.change,
                                                locale,
                                              )}
                                            </Sensitive>
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            ) : null}

                            {cryptoItems.length > 0 ? (
                              <div className="pb-2">
                                <h3 className="text-sm font-semibold mb-1.5 text-muted-foreground sticky top-0 bg-gray-50 lg:bg-card dark:bg-black lg:dark:bg-card z-10 py-1 flex items-center gap-2">
                                  {getIconForAssetType(
                                    "CRYPTO",
                                    "h-4 w-4 !text-foreground",
                                  )}
                                  {t.common.crypto}
                                </h3>
                                {cryptoItems.map((item, index) => (
                                  <div
                                    key={item.id}
                                    className="flex items-stretch space-x-2 py-3 border-b border-border last:border-b-0"
                                  >
                                    <div
                                      className={`flex-shrink-0 w-1 rounded-sm ${getItemColorByIndex(index, item.type as "CRYPTO" | "CRYPTO_TOKEN")}`}
                                    ></div>
                                    <div className="flex-grow min-w-0">
                                      <div className="flex justify-between items-center">
                                        <span
                                          className="font-medium truncate flex-1 mr-2 text-base"
                                          title={item.name}
                                        >
                                          {item.name}
                                        </span>
                                        <div className="flex items-center gap-2">
                                          <span className="text-xs text-muted-foreground whitespace-nowrap">
                                            <Sensitive>
                                              {item.amount != null &&
                                                formatNumber(
                                                  item.amount,
                                                  locale,
                                                  {
                                                    minimumFractionDigits:
                                                      item.amount < 1 ? 6 : 2,
                                                    maximumFractionDigits:
                                                      item.amount < 1 ? 6 : 2,
                                                  },
                                                )}
                                            </Sensitive>{" "}
                                            {item.symbol}
                                          </span>
                                          <span className="font-semibold whitespace-nowrap text-sm">
                                            <Sensitive>
                                              {item.formattedValue}
                                            </Sensitive>
                                          </span>
                                        </div>
                                      </div>
                                      <div className="flex justify-between items-center text-muted-foreground text-xs mt-0.5">
                                        {item.showEntityBadge &&
                                        item.entities &&
                                        item.entities.length > 0 ? (
                                          <div className="flex gap-1 flex-wrap">
                                            {item.entities.map(
                                              (entity, entityIndex) => (
                                                <Badge
                                                  key={entityIndex}
                                                  variant="outline"
                                                  className="py-0.5 px-1.5 text-[10px] leading-tight"
                                                >
                                                  {entity}
                                                </Badge>
                                              ),
                                            )}
                                          </div>
                                        ) : (
                                          <span>&nbsp;</span>
                                        )}
                                        {item.change !== 0 && (
                                          <span
                                            className={`whitespace-nowrap ${item.change >= 0 ? "text-green-500" : "text-red-500"}`}
                                          >
                                            <Sensitive>
                                              {formatPercentage(
                                                item.change,
                                                locale,
                                              )}
                                            </Sensitive>
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            ) : null}

                            {commodityItems.length > 0 ? (
                              <div className="pb-2">
                                <h3 className="text-sm font-semibold mb-1.5 text-muted-foreground sticky top-0 bg-gray-50 lg:bg-card dark:bg-black lg:dark:bg-card z-10 py-1 flex items-center gap-2">
                                  {getIconForAssetType(
                                    "COMMODITY",
                                    "h-4 w-4 !text-foreground",
                                  )}
                                  {t.common.commodities}
                                </h3>
                                {commodityItems.map((item, index) => (
                                  <div
                                    key={item.id}
                                    className="flex items-stretch space-x-2 py-3 border-b border-border last:border-b-0"
                                  >
                                    <div
                                      className={`flex-shrink-0 w-1 rounded-sm ${getItemColorByIndex(index, "COMMODITY")}`}
                                    ></div>
                                    <div className="flex-grow min-w-0">
                                      <div className="flex justify-between items-center">
                                        <span
                                          className="font-medium truncate flex-1 mr-2 text-base"
                                          title={
                                            t.enums.commodityType[
                                              item.type as keyof typeof t.enums.commodityType
                                            ]
                                          }
                                        >
                                          {
                                            t.enums.commodityType[
                                              item.type as keyof typeof t.enums.commodityType
                                            ]
                                          }
                                        </span>
                                        <div className="flex items-center gap-2">
                                          <span className="text-xs text-muted-foreground whitespace-nowrap">
                                            {item.amount != null &&
                                              formatNumber(
                                                item.amount,
                                                locale,
                                                {
                                                  minimumFractionDigits: 0,
                                                  maximumFractionDigits: 1,
                                                },
                                              )}{" "}
                                            {
                                              t.enums.weightUnit[
                                                item.unit as keyof typeof t.enums.weightUnit
                                              ]
                                            }
                                          </span>
                                          <span className="font-semibold whitespace-nowrap text-sm">
                                            <Sensitive>
                                              {item.formattedValue}
                                            </Sensitive>
                                          </span>
                                        </div>
                                      </div>
                                      <div className="flex justify-between items-center text-muted-foreground text-xs mt-0.5">
                                        {item.showEntityBadge &&
                                        item.entities &&
                                        item.entities.length > 0 ? (
                                          <div className="flex gap-1 flex-wrap">
                                            {item.entities.map(
                                              (
                                                entity: string,
                                                entityIndex: number,
                                              ) => (
                                                <Badge
                                                  key={entityIndex}
                                                  variant="outline"
                                                  className="py-0.5 px-1.5 text-[10px] leading-tight"
                                                >
                                                  {entity}
                                                </Badge>
                                              ),
                                            )}
                                          </div>
                                        ) : (
                                          <span>&nbsp;</span>
                                        )}
                                        {item.change !== 0 && (
                                          <span
                                            className={`whitespace-nowrap ${item.change >= 0 ? "text-green-500" : "text-red-500"}`}
                                          >
                                            <Sensitive>
                                              {formatPercentage(
                                                item.change,
                                                locale,
                                              )}
                                            </Sensitive>
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            ) : null}
                          </div>

                          <div className="flex-shrink-0 w-6 relative">
                            {hasDetailedAssets && (
                              <div className="h-full w-full flex flex-col rounded-sm overflow-hidden">
                                {fundItems.map(
                                  (item, index) =>
                                    item.percentageOfTotalPortfolio > 0 && (
                                      <Popover
                                        key={`bar-fund-${item.id}`}
                                        open={isPopoverOpen(`fund-${item.id}`)}
                                        onOpenChange={open => {
                                          if (!open) {
                                            setHoveredItem(null)
                                            setClickedItem(null)
                                          }
                                        }}
                                      >
                                        <PopoverTrigger asChild>
                                          <div
                                            className={`w-full ${getItemColorByIndex(index, "FUND")} cursor-pointer hover:opacity-80 transition-opacity`}
                                            style={{
                                              height: `${item.percentageOfTotalPortfolio}%`,
                                            }}
                                            onMouseEnter={() =>
                                              handleMouseEnter(
                                                `fund-${item.id}`,
                                              )
                                            }
                                            onMouseLeave={handleMouseLeave}
                                            onClick={() =>
                                              handlePopoverClick(
                                                `fund-${item.id}`,
                                              )
                                            }
                                          ></div>
                                        </PopoverTrigger>
                                        <PopoverContent
                                          className="w-80"
                                          side="left"
                                          onMouseEnter={() =>
                                            handleMouseEnter(`fund-${item.id}`)
                                          }
                                          onMouseLeave={handleMouseLeave}
                                        >
                                          <div className="space-y-2">
                                            <div className="flex items-center space-x-2">
                                              <div
                                                className={`w-4 h-4 rounded ${getItemColorByIndex(index, "FUND")}`}
                                              ></div>
                                              <h4 className="font-medium text-sm">
                                                {item.name}
                                              </h4>
                                            </div>
                                            <div className="grid grid-cols-2 gap-2 text-xs">
                                              <div>
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.value}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                              {item.percentageOfTotalVariableRent <
                                                100 && (
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.stakeInFunds}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    <Sensitive>
                                                      {formatPercentage(
                                                        item.percentageOfTotalVariableRent,
                                                        locale,
                                                      )}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                              )}
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.entity}:
                                                </span>
                                                <div className="flex flex-wrap gap-1 mt-1">
                                                  <Badge
                                                    variant="outline"
                                                    className="text-xs"
                                                  >
                                                    {item.entity}
                                                  </Badge>
                                                </div>
                                              </div>
                                              {item.portfolioName && (
                                                <div className="col-span-2">
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.portfolio}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    {item.portfolioName}
                                                  </div>
                                                </div>
                                              )}
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.change}:
                                                </span>
                                                <div
                                                  className={`font-semibold ${
                                                    item.change > 0
                                                      ? "text-green-500"
                                                      : item.change < 0
                                                        ? "text-red-500"
                                                        : "text-white"
                                                  }`}
                                                >
                                                  <Sensitive>
                                                    {item.change === 0
                                                      ? "-"
                                                      : (item.change > 0
                                                          ? "+"
                                                          : "") +
                                                        formatPercentage(
                                                          item.change,
                                                          locale,
                                                        )}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.investedAmount}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {(item as any)
                                                      .formattedInitialInvestment ||
                                                      (item as any)
                                                        .formattedOriginalValue ||
                                                      item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                            </div>
                                          </div>
                                        </PopoverContent>
                                      </Popover>
                                    ),
                                )}
                                {fundItems.length > 0 &&
                                  stockItems.length > 0 &&
                                  stockItems.some(
                                    si => si.percentageOfTotalVariableRent > 0,
                                  ) &&
                                  fundItems.some(
                                    fi => fi.percentageOfTotalVariableRent > 0,
                                  ) && (
                                    <div className="h-1 w-full my-0.5"></div>
                                  )}
                                {stockItems.map(
                                  (item, index) =>
                                    item.percentageOfTotalPortfolio > 0 && (
                                      <Popover
                                        key={`bar-stock-${item.id}`}
                                        open={isPopoverOpen(`stock-${item.id}`)}
                                        onOpenChange={open => {
                                          if (!open) {
                                            setHoveredItem(null)
                                            setClickedItem(null)
                                          }
                                        }}
                                      >
                                        <PopoverTrigger asChild>
                                          <div
                                            className={`w-full ${getItemColorByIndex(index, "STOCK_ETF")} cursor-pointer hover:opacity-80 transition-opacity`}
                                            style={{
                                              height: `${item.percentageOfTotalPortfolio}%`,
                                            }}
                                            onMouseEnter={() =>
                                              handleMouseEnter(
                                                `stock-${item.id}`,
                                              )
                                            }
                                            onMouseLeave={handleMouseLeave}
                                            onClick={() =>
                                              handlePopoverClick(
                                                `stock-${item.id}`,
                                              )
                                            }
                                          ></div>
                                        </PopoverTrigger>
                                        <PopoverContent
                                          className="w-80"
                                          side="left"
                                          onMouseEnter={() =>
                                            handleMouseEnter(`stock-${item.id}`)
                                          }
                                          onMouseLeave={handleMouseLeave}
                                        >
                                          <div className="space-y-2">
                                            <div className="flex items-center space-x-2">
                                              <div
                                                className={`w-4 h-4 rounded ${getItemColorByIndex(index, "STOCK_ETF")}`}
                                              ></div>
                                              <h4 className="font-medium text-sm">
                                                {item.name}
                                              </h4>
                                            </div>
                                            <div className="grid grid-cols-2 gap-2 text-xs">
                                              <div>
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.value}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                              {item.percentageOfTotalVariableRent <
                                                100 && (
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.stakeInStocks}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    <Sensitive>
                                                      {formatPercentage(
                                                        item.percentageOfTotalVariableRent,
                                                        locale,
                                                      )}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                              )}
                                              {item.symbol && (
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.symbol}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    {item.symbol}
                                                  </div>
                                                </div>
                                              )}
                                              <div
                                                className={
                                                  item.symbol
                                                    ? ""
                                                    : "col-span-2"
                                                }
                                              >
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.entity}:
                                                </span>
                                                <div className="flex flex-wrap gap-1 mt-1">
                                                  <Badge
                                                    variant="outline"
                                                    className="text-xs"
                                                  >
                                                    {item.entity}
                                                  </Badge>
                                                </div>
                                              </div>
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.change}:
                                                </span>
                                                <div
                                                  className={`font-semibold ${
                                                    item.change > 0
                                                      ? "text-green-500"
                                                      : item.change < 0
                                                        ? "text-red-500"
                                                        : "text-white"
                                                  }`}
                                                >
                                                  <Sensitive>
                                                    {item.change === 0
                                                      ? "-"
                                                      : (item.change > 0
                                                          ? "+"
                                                          : "") +
                                                        formatPercentage(
                                                          item.change,
                                                          locale,
                                                        )}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.investedAmount}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {(item as any)
                                                      .formattedInitialInvestment ||
                                                      (item as any)
                                                        .formattedOriginalValue ||
                                                      item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                            </div>
                                          </div>
                                        </PopoverContent>
                                      </Popover>
                                    ),
                                )}
                                {(fundItems.length > 0 ||
                                  stockItems.length > 0) &&
                                  cryptoItems.length > 0 &&
                                  cryptoItems.some(
                                    ci => ci.percentageOfTotalVariableRent > 0,
                                  ) && (
                                    <div className="h-1 w-full my-0.5"></div>
                                  )}
                                {cryptoItems.map(
                                  (item, index) =>
                                    item.percentageOfTotalPortfolio > 0 && (
                                      <Popover
                                        key={`bar-crypto-${item.id}`}
                                        open={isPopoverOpen(
                                          `crypto-${item.id}`,
                                        )}
                                        onOpenChange={open => {
                                          if (!open) {
                                            setHoveredItem(null)
                                            setClickedItem(null)
                                          }
                                        }}
                                      >
                                        <PopoverTrigger asChild>
                                          <div
                                            className={`w-full ${getItemColorByIndex(index, item.type as "CRYPTO" | "CRYPTO_TOKEN")} cursor-pointer hover:opacity-80 transition-opacity`}
                                            style={{
                                              height: `${item.percentageOfTotalPortfolio}%`,
                                            }}
                                            onMouseEnter={() =>
                                              handleMouseEnter(
                                                `crypto-${item.id}`,
                                              )
                                            }
                                            onMouseLeave={handleMouseLeave}
                                            onClick={() =>
                                              handlePopoverClick(
                                                `crypto-${item.id}`,
                                              )
                                            }
                                          ></div>
                                        </PopoverTrigger>
                                        <PopoverContent
                                          className="w-80"
                                          side="left"
                                          onMouseEnter={() =>
                                            handleMouseEnter(
                                              `crypto-${item.id}`,
                                            )
                                          }
                                          onMouseLeave={handleMouseLeave}
                                        >
                                          <div className="space-y-2">
                                            <div className="flex items-center space-x-2">
                                              <div
                                                className={`w-4 h-4 rounded ${getItemColorByIndex(index, item.type as "CRYPTO" | "CRYPTO_TOKEN")}`}
                                              ></div>
                                              <h4 className="font-medium text-sm">
                                                {item.name}
                                              </h4>
                                            </div>
                                            <div className="grid grid-cols-2 gap-2 text-xs">
                                              <div>
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.value}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {(item as any)
                                                      .formattedInitialInvestment ||
                                                      item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                              {item.percentageOfTotalVariableRent <
                                                100 && (
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.stakeInCryptos}
                                                    :
                                                  </span>
                                                  <div className="font-semibold">
                                                    <Sensitive>
                                                      {formatPercentage(
                                                        item.percentageOfTotalVariableRent,
                                                        locale,
                                                      )}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                              )}
                                              <div>
                                                <span className="text-muted-foreground">
                                                  Amount:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {item.amount != null &&
                                                      formatNumber(
                                                        item.amount,
                                                        locale,
                                                        {
                                                          minimumFractionDigits:
                                                            item.amount < 1
                                                              ? 6
                                                              : 2,
                                                          maximumFractionDigits:
                                                            item.amount < 1
                                                              ? 6
                                                              : 2,
                                                        },
                                                      )}
                                                  </Sensitive>{" "}
                                                  {item.symbol}
                                                </div>
                                              </div>
                                              {item.symbol && (
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.symbol}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    {item.symbol}
                                                  </div>
                                                </div>
                                              )}
                                              <div>
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.type}:
                                                </span>
                                                <div className="font-semibold capitalize">
                                                  {item.type === "CRYPTO"
                                                    ? t.dashboard.mainCrypto
                                                    : t.dashboard.token}
                                                </div>
                                              </div>
                                              {item.showEntityBadge &&
                                                item.entities &&
                                                item.entities.length > 0 && (
                                                  <div className="col-span-2">
                                                    <span className="text-muted-foreground">
                                                      {t.dashboard.entities}:
                                                    </span>
                                                    <div className="flex flex-wrap gap-1 mt-1">
                                                      {item.entities.map(
                                                        (
                                                          entity,
                                                          entityIndex,
                                                        ) => (
                                                          <Badge
                                                            key={entityIndex}
                                                            variant="outline"
                                                            className="text-xs"
                                                          >
                                                            {entity}
                                                          </Badge>
                                                        ),
                                                      )}
                                                    </div>
                                                  </div>
                                                )}
                                              {item.change !== 0 && (
                                                <div className="col-span-2">
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.change}:
                                                  </span>
                                                  <div
                                                    className={`font-semibold ${
                                                      item.change > 0
                                                        ? "text-green-500"
                                                        : "text-red-500"
                                                    }`}
                                                  >
                                                    <Sensitive>
                                                      {item.change >= 0
                                                        ? "+"
                                                        : ""}
                                                      {formatPercentage(
                                                        item.change,
                                                        locale,
                                                      )}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                              )}
                                              <div className="col-span-2">
                                                <span className="text-muted-foreground">
                                                  {t.dashboard.investedAmount}:
                                                </span>
                                                <div className="font-semibold">
                                                  <Sensitive>
                                                    {item.formattedValue}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                            </div>
                                          </div>
                                        </PopoverContent>
                                      </Popover>
                                    ),
                                )}
                                {(fundItems.length > 0 ||
                                  stockItems.length > 0 ||
                                  cryptoItems.length > 0) &&
                                  commodityItems.length > 0 &&
                                  commodityItems.some(
                                    ci => ci.percentageOfTotalVariableRent > 0,
                                  ) && (
                                    <div className="h-1 w-full my-0.5"></div>
                                  )}
                                {commodityItems.map(
                                  (item, index) =>
                                    item.percentageOfTotalPortfolio > 0 && (
                                      <Popover
                                        key={`bar-commodity-${item.id}`}
                                        open={isPopoverOpen(
                                          `commodity-${item.id}`,
                                        )}
                                        onOpenChange={open => {
                                          if (!open) {
                                            setHoveredItem(null)
                                            setClickedItem(null)
                                          }
                                        }}
                                      >
                                        <PopoverTrigger asChild>
                                          <div
                                            className={`w-full ${getItemColorByIndex(index, "COMMODITY")} cursor-pointer hover:opacity-80 transition-opacity`}
                                            style={{
                                              height: `${item.percentageOfTotalPortfolio}%`,
                                            }}
                                            onClick={() =>
                                              handlePopoverClick(
                                                `commodity-${item.id}`,
                                              )
                                            }
                                            onMouseEnter={() =>
                                              handleMouseEnter(
                                                `commodity-${item.id}`,
                                              )
                                            }
                                            onMouseLeave={handleMouseLeave}
                                          ></div>
                                        </PopoverTrigger>
                                        <PopoverContent className="w-80">
                                          <div
                                            onMouseEnter={() =>
                                              handleMouseEnter(
                                                `commodity-${item.id}`,
                                              )
                                            }
                                            onMouseLeave={handleMouseLeave}
                                          >
                                            <div className="space-y-2">
                                              <div className="flex items-center space-x-2">
                                                <div
                                                  className={`w-4 h-4 rounded ${getItemColorByIndex(index, "COMMODITY")}`}
                                                ></div>
                                                <h4 className="font-medium text-sm">
                                                  {
                                                    t.enums.commodityType[
                                                      item.type as keyof typeof t.enums.commodityType
                                                    ]
                                                  }
                                                </h4>
                                              </div>
                                              <div className="grid grid-cols-2 gap-2 text-xs">
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.value}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    <Sensitive>
                                                      {(item as any)
                                                        .formattedInitialInvestment ||
                                                        item.formattedValue}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                                {item.percentageOfTotalVariableRent <
                                                  100 && (
                                                  <div>
                                                    <span className="text-muted-foreground">
                                                      {
                                                        t.dashboard
                                                          .stakeInCommodities
                                                      }
                                                      :
                                                    </span>
                                                    <div className="font-semibold">
                                                      <Sensitive>
                                                        {formatPercentage(
                                                          item.percentageOfTotalVariableRent,
                                                          locale,
                                                        )}
                                                      </Sensitive>
                                                    </div>
                                                  </div>
                                                )}
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.amount}:
                                                  </span>
                                                  <div className="font-semibold">
                                                    {item.amount != null &&
                                                      formatNumber(
                                                        item.amount,
                                                        locale,
                                                        {
                                                          minimumFractionDigits: 0,
                                                          maximumFractionDigits: 1,
                                                        },
                                                      )}{" "}
                                                    {
                                                      t.enums.weightUnit[
                                                        item.unit as keyof typeof t.enums.weightUnit
                                                      ]
                                                    }
                                                  </div>
                                                </div>
                                                <div>
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.change}:
                                                  </span>
                                                  <div
                                                    className={`font-semibold ${
                                                      item.change > 0
                                                        ? "text-green-500"
                                                        : item.change < 0
                                                          ? "text-red-500"
                                                          : "text-white"
                                                    }`}
                                                  >
                                                    <Sensitive>
                                                      {item.change === 0
                                                        ? "-"
                                                        : (item.change > 0
                                                            ? "+"
                                                            : "") +
                                                          formatPercentage(
                                                            item.change,
                                                            locale,
                                                          )}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                                <div className="col-span-2">
                                                  <span className="text-muted-foreground">
                                                    {t.dashboard.investedAmount}
                                                    :
                                                  </span>
                                                  <div className="font-semibold">
                                                    <Sensitive>
                                                      {item.formattedValue}
                                                    </Sensitive>
                                                  </div>
                                                </div>
                                                {item.showEntityBadge &&
                                                  item.entities &&
                                                  item.entities.length > 0 && (
                                                    <div className="col-span-2">
                                                      <span className="text-muted-foreground">
                                                        {t.dashboard.entities}:
                                                      </span>
                                                      <div className="flex flex-wrap gap-1 mt-1">
                                                        {item.entities.map(
                                                          (
                                                            entity,
                                                            entityIndex,
                                                          ) => (
                                                            <Badge
                                                              key={entityIndex}
                                                              variant="outline"
                                                              className="text-xs"
                                                            >
                                                              {entity}
                                                            </Badge>
                                                          ),
                                                        )}
                                                      </div>
                                                    </div>
                                                  )}
                                              </div>
                                            </div>
                                          </div>
                                        </PopoverContent>
                                      </Popover>
                                    ),
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                      ) : (
                        <div className="flex-grow flex flex-col items-center justify-center text-center">
                          <BarChart3 className="h-12 w-12 text-gray-400 dark:text-gray-500 mb-4" />
                          <p className="text-sm text-muted-foreground">
                            {t.dashboard.noInvestments}
                          </p>
                        </div>
                      )}
                    </div>
                  </div>
                </AnimatedContainer>

                <AnimatedContainer
                  skipAnimation={skipAnimations}
                  delay={0.5}
                  className="lg:col-span-5"
                >
                  <div
                    ref={recentTransactionsSectionRef}
                    className="flex flex-col lg:rounded-lg lg:border lg:bg-card lg:text-card-foreground lg:shadow-sm"
                  >
                    <div className="flex flex-col space-y-1.5 py-4 lg:p-6">
                      <div className="flex justify-between items-center">
                        <h3 className="text-lg font-bold flex items-center leading-none tracking-tight">
                          <ArrowLeftRight className="h-5 w-5 mr-2 text-primary" />
                          {t.dashboard.recentTransactions}
                        </h3>
                        {!forecastMode && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => navigate("/transactions")}
                            className="flex items-center gap-1"
                          >
                            {t.dashboard.viewAll}
                            <ArrowRight className="h-4 w-4" />
                          </Button>
                        )}
                      </div>
                    </div>
                    <div className="flex-grow lg:px-6 lg:pb-6">
                      {forecastMode ? (
                        <div className="flex-grow flex flex-col items-center justify-center h-full text-center">
                          <TrendingUpDown className="h-12 w-12 text-gray-400 dark:text-gray-500 mb-4" />
                          <p className="text-sm text-muted-foreground mb-1">
                            {t.forecast.notShowing}
                          </p>
                        </div>
                      ) : isNarrowViewport && transactionsError ? (
                        <div className="flex flex-col items-center gap-3 py-6 text-center">
                          <p className="text-sm text-muted-foreground">
                            {transactionsError}
                          </p>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => void fetchTransactionsData()}
                          >
                            {t.common.retry}
                          </Button>
                        </div>
                      ) : transactionsRequestInFlight ||
                        !transactionsFetchAttempted ? (
                        <div className="flex justify-center py-6">
                          <LoadingSpinner size="sm" />
                        </div>
                      ) : Object.keys(recentTransactions).length > 0 ? (
                        <ul className="space-y-0">
                          {Object.entries(recentTransactions).map(
                            ([date, txsOnDate]) => (
                              <li key={date} className="py-2">
                                <h4 className="text-sm font-semibold text-muted-foreground mb-2 sticky top-0 bg-card z-5 py-1 px-4 -mx-4 border-b border-t">
                                  {date}
                                </h4>
                                <ul className="space-y-0 pr-4">
                                  {(txsOnDate as any[]).map(
                                    (tx: any, index: number) => (
                                      <li
                                        key={`${tx.date}-${tx.description}-${index}`}
                                        className="flex items-center justify-between py-3 border-b border-border last:border-b-0"
                                      >
                                        <div className="flex items-center flex-grow min-w-0">
                                          <div className="flex-shrink-0 w-4 h-4 flex items-center justify-center mr-4 text-muted-foreground">
                                            {getIconForTxType(
                                              tx.type as TxType,
                                              "h-full w-full",
                                            )}
                                          </div>
                                          <div className="flex-grow min-w-0">
                                            <p
                                              className="text-sm font-medium truncate"
                                              title={tx.description}
                                            >
                                              {tx.description}
                                            </p>
                                            <div className="flex items-center space-x-1.5 text-xs text-muted-foreground mt-0.5">
                                              <Badge
                                                variant="outline"
                                                className="py-0.5 px-1.5 text-[10px] leading-tight"
                                              >
                                                {tx.entity}
                                              </Badge>
                                              {tx.product_type && (
                                                <Badge
                                                  variant="secondary"
                                                  className="py-0.5 px-1.5 text-[10px] leading-tight"
                                                >
                                                  {t.enums &&
                                                  t.enums.productType &&
                                                  (t.enums.productType as any)[
                                                    tx.product_type
                                                  ]
                                                    ? (
                                                        t.enums
                                                          .productType as any
                                                      )[tx.product_type]
                                                    : tx.product_type
                                                        .toLowerCase()
                                                        .replace(/_/g, " ")}
                                                </Badge>
                                              )}
                                            </div>
                                          </div>
                                        </div>
                                        <div className="text-right flex-shrink-0 pl-2">
                                          <p
                                            className={`text-sm font-semibold ${
                                              tx.displayType === "in"
                                                ? "text-green-600 dark:text-green-400"
                                                : tx.type === TxType.FEE
                                                  ? "text-red-600 dark:text-red-400"
                                                  : undefined
                                            }`}
                                          >
                                            <Sensitive>
                                              {tx.receivedUnits ?? (
                                                <>
                                                  {tx.displaySign}
                                                  <FormattedMarketValue
                                                    value={tx.formattedAmount}
                                                    locale={locale}
                                                  />
                                                </>
                                              )}
                                            </Sensitive>
                                          </p>
                                        </div>
                                      </li>
                                    ),
                                  )}
                                </ul>
                              </li>
                            ),
                          )}
                        </ul>
                      ) : (
                        <div className="flex-grow flex flex-col items-center justify-center h-full text-center">
                          <ArrowLeftRight className="h-12 w-12 text-gray-400 dark:text-gray-500 mb-4" />
                          <p className="text-sm text-muted-foreground">
                            {t.dashboard.noTransactions}
                          </p>
                        </div>
                      )}
                    </div>
                  </div>
                </AnimatedContainer>
              </div>
            </div>
          )}
        </motion.div>
      )}
    </div>
  )
}
