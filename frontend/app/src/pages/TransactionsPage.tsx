import React, { useState, useEffect, useMemo, useCallback, useRef } from "react"
import { motion, AnimatePresence } from "framer-motion"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useRefreshGoalContributions } from "@/context/GoalsContext"
import {
  getTransactions,
  createManualTransaction,
  updateManualTransaction,
  deleteManualTransaction,
} from "@/services/api"
import {
  TransactionsResult,
  TransactionQueryRequest,
  TxType,
  ACCOUNT_MOVEMENT_TX_TYPES,
  LABELABLE_TX_TYPES,
  type AccountTx,
  type StockTx,
  type CryptoCurrencyTx,
  type MarketForecastTx,
  type FundTx,
  type FundPortfolioTx,
  type FactoringTx,
  type RealEstateCFTx,
  type AlternativeTx,
  type DepositTx,
} from "@/types/transactions"
import { ProductType } from "@/types/position"
import { Card } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import { Button } from "@/components/ui/Button"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import {
  MultiSelect,
  type MultiSelectOption,
} from "@/components/ui/MultiSelect"
import { EntitySelector } from "@/components/EntitySelector"
import { Badge } from "@/components/ui/Badge"
import { DatePicker } from "@/components/ui/DatePicker"
import { formatCurrency, formatNumber, formatIban } from "@/lib/formatters"
import { FormattedMarketValue } from "@/components/ui/FormattedMarketValue"
import { cn } from "@/lib/utils"
import { triggerHaptic } from "@/lib/capacitor/haptics"
import { readReturnTo } from "@/lib/returnTo"
import { Sensitive } from "@/components/ui/Sensitive"
import {
  getTransactionDisplayAmount,
  getTransactionDisplaySign,
  getTransactionDisplayType,
  getReceivedUnits,
  shouldDisplayTransactionAmount,
} from "@/utils/financialDataUtils"
import { getSourceIcon } from "@/components/ui/SourceBadge"
import { EntityBadge } from "@/components/ui/EntityBadge"
import {
  Search,
  Eraser,
  Calendar,
  ChevronDown,
  ChevronUp,
  Pencil,
  Plus,
  Trash2,
  List,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Layers,
  ArrowLeftRight,
  ArrowLeft,
  ArrowUp,
  Landmark,
  ListFilter,
  SlidersHorizontal,
  Tag,
  Wand2,
} from "lucide-react"
import {
  getIconForTxType,
  getIconForProductType,
  getProductTypeColor,
} from "@/utils/dashboardUtils"
import { DataSource, EntityOrigin, EntityType } from "@/types"
import {
  ManualTransactionDialog,
  type ManualTransactionSubmitResult,
} from "@/components/transactions/ManualTransactionDialog"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import {
  findManualHolding,
  formatQuantity,
  invalidTradeMessage,
  invalidTradeOf,
  unitWords,
  withUnits,
} from "@/components/manual/holdings/holdingUtils"
import { EstimatedRetentionsNote } from "@/components/transactions/EstimatedRetentionsNote"
import { TransactionsCalendarView } from "@/components/transactions/TransactionsCalendarView"
import { useLocation, useNavigate } from "react-router-dom"
import { Input } from "@/components/ui/Input"
import {
  TransactionLabels,
  isLabelableTx,
} from "@/components/labels/TransactionLabels"
import {
  LabelFilterSelect,
  type LabelFilterValue,
} from "@/components/labels/LabelFilterSelect"
import {
  TransactionLabelsDialog,
  type LabelableTx,
} from "@/components/labels/TransactionLabelsDialog"
import { LabelingRuleDialog } from "@/components/labels/LabelingRuleDialog"
import { useLabels } from "@/context/LabelsContext"

type ViewMode = "list" | "calendar"

type TxScope = "all" | "account" | "investment"

const TX_SCOPES: TxScope[] = ["all", "account", "investment"]

const INVESTMENT_PRODUCT_TYPES: ProductType[] = [
  ProductType.STOCK_ETF,
  ProductType.FUND,
  ProductType.FUND_PORTFOLIO,
  ProductType.DEPOSIT,
  ProductType.FACTORING,
  ProductType.REAL_ESTATE_CF,
  ProductType.ALTERNATIVE,
  ProductType.CRYPTO,
  ProductType.MARKET_FORECAST,
]

const scopeTxTypes = (scope: TxScope): TxType[] => {
  if (scope === "account") return LABELABLE_TX_TYPES
  const all = Object.values(TxType)
  if (scope === "investment") {
    return all.filter(type => !ACCOUNT_MOVEMENT_TX_TYPES.includes(type))
  }
  return all
}

const parseScope = (value: string | null): TxScope =>
  TX_SCOPES.includes(value as TxScope) ? (value as TxScope) : "all"

interface TransactionFilters {
  scope: TxScope
  entities: string[]
  product_types: ProductType[]
  types: TxType[]
  from_date: string
  to_date: string
  historic_entry_id: string
  labels: string[]
  excluded_labels: string[]
  unlabeled: boolean
  search: string
  ids: string[]
  holding: string
  holding_name: string
}

type TransactionItem = TransactionsResult["transactions"][number]

const toQueryFilters = ({ scope, ...filters }: TransactionFilters) => {
  // the holding's name only labels the filter
  const query: Partial<TransactionFilters> = { ...filters }
  delete query.holding_name
  return {
    ...query,
    holding: filters.holding || undefined,
    product_types:
      scope === "account"
        ? [ProductType.ACCOUNT]
        : scope === "investment" && filters.product_types.length === 0
          ? INVESTMENT_PRODUCT_TYPES
          : filters.product_types,
  }
}

const TX_ACTION_CLASS =
  "inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"

const TX_ICON_ACTION_CLASS =
  "inline-flex h-7 w-7 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"

const ITEMS_PER_PAGE = 20

interface TransactionPaginationProps {
  currentPage: number
  canGoPrevious: boolean
  canGoNext: boolean
  loading: boolean
  onPageChange: (page: number) => void
  showScrollToTop?: boolean
  onScrollToTop?: () => void
  className?: string
}

function TransactionPagination({
  currentPage,
  canGoPrevious,
  canGoNext,
  loading,
  onPageChange,
  showScrollToTop,
  onScrollToTop,
  className,
}: TransactionPaginationProps) {
  const { t } = useI18n()
  const hasScrollToTop = Boolean(showScrollToTop && onScrollToTop)

  return (
    <nav
      aria-label={`${t.transactions.page} ${currentPage}`}
      className={cn(
        "grid items-center",
        hasScrollToTop ? "grid-cols-[1fr_auto_1fr]" : "grid-cols-1",
        className,
      )}
    >
      <div
        className={cn(
          "flex items-center justify-center gap-0.5",
          hasScrollToTop && "col-start-2",
        )}
      >
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onPageChange(currentPage - 1)}
          disabled={!canGoPrevious || loading}
          aria-label={t.transactions.previous}
          title={t.transactions.previous}
          className="h-7 w-7 text-gray-400 hover:text-gray-900 dark:text-gray-500 dark:hover:text-gray-100"
        >
          <ChevronLeft className="h-4 w-4" />
        </Button>

        <span
          aria-live="polite"
          aria-label={`${t.transactions.page} ${currentPage}`}
          className="min-w-[1.5rem] select-none px-1 text-center text-sm font-bold text-gray-600 dark:text-gray-300"
        >
          {currentPage}
        </span>

        <Button
          variant="ghost"
          size="icon"
          onClick={() => onPageChange(currentPage + 1)}
          disabled={!canGoNext || loading}
          aria-label={t.transactions.next}
          title={t.transactions.next}
          className="h-7 w-7 text-gray-400 hover:text-gray-900 dark:text-gray-500 dark:hover:text-gray-100"
        >
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>

      {showScrollToTop && onScrollToTop && (
        <Button
          variant="ghost"
          size="icon"
          onClick={onScrollToTop}
          aria-label={t.common.backToTop}
          title={t.common.backToTop}
          className="col-start-3 h-7 w-7 justify-self-end text-gray-400 hover:text-gray-900 dark:text-gray-500 dark:hover:text-gray-100"
        >
          <ArrowUp className="h-4 w-4" />
        </Button>
      )}
    </nav>
  )
}

export default function TransactionsPage() {
  const { t, locale } = useI18n()
  const {
    entities,
    settings,
    showToast,
    exchangeRates,
    updateEntityVirtualFeatures,
  } = useAppContext()
  const { refreshData, refreshEntity, positionsData } = useFinancialData()
  const refreshGoalContributions = useRefreshGoalContributions()
  const location = useLocation()
  const navigateRouter = useNavigate()
  const returnTo = readReturnTo(location.state)

  const handleReturn = () => {
    if (!returnTo) return
    const historyIndex = (window.history.state as { idx?: number } | null)?.idx
    if (historyIndex && historyIndex > 0) navigateRouter(-1)
    else navigateRouter(returnTo.path, { replace: true })
  }

  const initialHistoricEntryIdRef = useRef(
    new URLSearchParams(location.search).get("historic_entry_id") ?? "",
  )
  const initialHistoricEntryNameRef = useRef<string | null>(
    new URLSearchParams(location.search).get("historic_entry_name"),
  )
  const skipInitialFetchRef = useRef(Boolean(initialHistoricEntryIdRef.current))
  const latestFetchIdRef = useRef(0)
  const historicFilterWatchStartedRef = useRef(false)
  const previousHistoricIdRef = useRef<string>(
    initialHistoricEntryIdRef.current,
  )
  const initialFetchTriggeredRef = useRef(false)

  const [transactions, setTransactions] = useState<TransactionsResult | null>(
    null,
  )
  const [loadingTxs, setLoadingTxs] = useState(false)
  const [currentPage, setCurrentPage] = useState(1)
  const [expandedCards, setExpandedCards] = useState<Set<string>>(new Set())
  const [viewMode, setViewMode] = useState<ViewMode>("list")
  const [showMobileFilters, setShowMobileFilters] = useState(false)
  const pageRootRef = useRef<HTMLDivElement>(null)
  const [showScrollToTop, setShowScrollToTop] = useState(false)

  useEffect(() => {
    const scrollContainer = pageRootRef.current?.closest<HTMLElement>("main")
    if (!scrollContainer) return

    const handleScroll = () => {
      setShowScrollToTop(scrollContainer.scrollTop > 240)
    }

    handleScroll()
    scrollContainer.addEventListener("scroll", handleScroll, { passive: true })
    return () => scrollContainer.removeEventListener("scroll", handleScroll)
  }, [])

  const handleScrollToTop = () => {
    pageRootRef.current
      ?.closest<HTMLElement>("main")
      ?.scrollTo({ top: 0, behavior: "smooth" })
  }

  const today = new Date()
  const [calendarMonth, setCalendarMonth] = useState(today.getMonth())
  const [calendarYear, setCalendarYear] = useState(today.getFullYear())
  const [calendarTransactions, setCalendarTransactions] = useState<
    TransactionsResult["transactions"]
  >([])

  const [filters, setFilters] = useState<TransactionFilters>(() => {
    const params = new URLSearchParams(location.search)
    return {
      scope: parseScope(params.get("scope")),
      entities: params.getAll("entity"),
      product_types: [],
      types: params.getAll("type") as TxType[],
      from_date: params.get("from_date") ?? "",
      to_date: params.get("to_date") ?? "",
      historic_entry_id: initialHistoricEntryIdRef.current,
      labels: params.getAll("label"),
      excluded_labels: params.getAll("exclude_label"),
      unlabeled: params.get("unlabeled") === "true",
      search: params.get("search") ?? "",
      ids: params.getAll("id"),
      holding: params.get("holding") ?? "",
      holding_name: params.get("holding_name") ?? "",
    }
  })
  const idsSignature = `${filters.ids.join(",")}|${filters.holding}`
  const previousIdsSignatureRef = useRef(idsSignature)

  const { refreshLabels } = useLabels()
  const [labelsTx, setLabelsTx] = useState<LabelableTx | null>(null)
  const [ruleFromTx, setRuleFromTx] = useState<LabelableTx | null>(null)

  const [isDialogOpen, setIsDialogOpen] = useState(false)
  const [dialogMode, setDialogMode] = useState<"create" | "edit">("create")
  const [selectedTransaction, setSelectedTransaction] =
    useState<TransactionItem | null>(null)
  const [isSubmittingTransaction, setIsSubmittingTransaction] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<TransactionItem | null>(null)
  const [adjustDeletedHolding, setAdjustDeletedHolding] = useState(true)
  // the hand-kept stock, fund or coin a manual trade being deleted belongs to
  const deleteHolding = useMemo(
    () =>
      deleteTarget &&
      deleteTarget.source === DataSource.MANUAL &&
      (deleteTarget.type === TxType.BUY ||
        deleteTarget.type === TxType.SELL ||
        deleteTarget.type === TxType.REWARD)
        ? findManualHolding(
            positionsData,
            deleteTarget.entity.id,
            deleteTarget.product_type,
            {
              name: deleteTarget.name,
              isin: deleteTarget.isin,
              ticker: deleteTarget.ticker,
              symbol: deleteTarget.symbol,
              contractAddress: deleteTarget.contract_address,
            },
          )
        : null,
    [deleteTarget, positionsData],
  )
  const [isDeleteDialogOpen, setIsDeleteDialogOpen] = useState(false)
  const [isDeletingTransaction, setIsDeletingTransaction] = useState(false)

  const [historicEntryName, setHistoricEntryName] = useState<string | null>(
    initialHistoricEntryNameRef.current,
  )
  const filteredEntities = useMemo(() => {
    return (
      entities?.filter(
        entity =>
          "TRANSACTIONS" in entity.last_fetch ||
          "TRANSACTIONS" in entity.virtual_features,
      ) || []
    )
  }, [entities])

  const activeFilterCount =
    (filters.scope !== "all" ? 1 : 0) +
    filters.entities.length +
    filters.product_types.length +
    filters.types.length +
    filters.labels.length +
    filters.excluded_labels.length +
    (filters.unlabeled ? 1 : 0) +
    (filters.search.trim() ? 1 : 0) +
    (filters.from_date ? 1 : 0) +
    (filters.to_date ? 1 : 0)

  const labelFilterValue: LabelFilterValue = useMemo(
    () => ({
      included: filters.labels,
      excluded: filters.excluded_labels,
      unlabeled: filters.unlabeled,
    }),
    [filters.labels, filters.excluded_labels, filters.unlabeled],
  )

  const handleLabelFilterChange = (value: LabelFilterValue) => {
    setFilters(prev => ({
      ...prev,
      labels: value.included,
      excluded_labels: value.excluded,
      unlabeled: value.unlabeled,
    }))
  }

  const productTypeOptions: MultiSelectOption[] = useMemo(
    () =>
      INVESTMENT_PRODUCT_TYPES.map(type => ({
        value: type,
        label: t.enums?.productType?.[type] || type,
        icon: getIconForProductType(type, "h-4 w-4"),
      })),
    [t],
  )

  const transactionTypeOptions: MultiSelectOption[] = useMemo(
    () =>
      scopeTxTypes(filters.scope).map(type => ({
        value: type,
        label: (t.enums as any)?.transactionType?.[type] || type,
        icon: getIconForTxType(type, "h-4 w-4"),
      })),
    [t, filters.scope],
  )

  const defaultCurrency = settings.general.defaultCurrency

  const supportedCurrencySet = useMemo<Set<string> | null>(() => {
    if (typeof Intl.supportedValuesOf !== "function") {
      return null
    }
    try {
      return new Set(Intl.supportedValuesOf("currency"))
    } catch (error) {
      console.warn("Failed to read supported currencies", error)
      return null
    }
  }, [])

  const currencyOptions = useMemo(() => {
    const set = new Set<string>()
    set.add(defaultCurrency.toUpperCase())

    Object.entries(exchangeRates || {}).forEach(([base, targets]) => {
      set.add(base.toUpperCase())
      Object.keys(targets).forEach(code => set.add(code.toUpperCase()))
    })

    let options = Array.from(set)
    if (supportedCurrencySet) {
      options = options.filter(code => supportedCurrencySet.has(code))
    }

    return options.sort((a, b) => a.localeCompare(b))
  }, [exchangeRates, defaultCurrency, supportedCurrencySet])

  const manualEntityOptions = useMemo(() => {
    if (!entities) return []
    return entities
      .filter(
        entity =>
          entity.type === EntityType.FINANCIAL_INSTITUTION ||
          entity.type === EntityType.CRYPTO_EXCHANGE ||
          // a wallet whose coins are kept by hand, not read from its addresses
          (entity.type === EntityType.CRYPTO_WALLET &&
            (entity.origin === EntityOrigin.MANUAL ||
              entity.id === selectedTransaction?.entity.id ||
              positionsData?.positions?.[entity.id]?.some(
                position => position.source === DataSource.MANUAL,
              ))),
      )
      .sort((a, b) =>
        a.name.localeCompare(b.name, locale, { sensitivity: "base" }),
      )
  }, [entities, locale, positionsData, selectedTransaction?.entity.id])

  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const entryIdParam = params.get("historic_entry_id") ?? ""
    const entryNameParam = params.get("historic_entry_name")

    setHistoricEntryName(entryNameParam ? entryNameParam : null)

    setFilters(prev => {
      if (prev.historic_entry_id === entryIdParam) {
        return prev
      }
      return {
        ...prev,
        historic_entry_id: entryIdParam,
      }
    })
  }, [location.search])

  const fetchTransactions = async (
    page: number = 1,
    resetPage: boolean = false,
  ) => {
    const fetchId = ++latestFetchIdRef.current
    setLoadingTxs(true)
    // Clear previous error toast implicitly by showing a new one only on failure

    try {
      const queryParams: TransactionQueryRequest = {
        page: resetPage ? 1 : page,
        limit: ITEMS_PER_PAGE,
        ...toQueryFilters(filters),
      }

      // Remove empty arrays and strings
      Object.keys(queryParams).forEach(key => {
        const value = queryParams[key as keyof TransactionQueryRequest]
        if (Array.isArray(value) && value.length === 0) {
          delete queryParams[key as keyof TransactionQueryRequest]
        } else if (typeof value === "string" && value === "") {
          delete queryParams[key as keyof TransactionQueryRequest]
        }
      })

      const result = await getTransactions(queryParams)
      if (latestFetchIdRef.current === fetchId) {
        setTransactions(result)

        if (resetPage) {
          setCurrentPage(1)
        }
      }

      return result
    } catch (err) {
      console.error("Error fetching transactions:", err)
      if (latestFetchIdRef.current === fetchId) {
        showToast(t.common.unexpectedError, "error")
      }
      return undefined
    } finally {
      if (latestFetchIdRef.current === fetchId) {
        setLoadingTxs(false)
      }
    }
  }

  useEffect(() => {
    if (initialFetchTriggeredRef.current) {
      return
    }

    initialFetchTriggeredRef.current = true

    if (skipInitialFetchRef.current) {
      skipInitialFetchRef.current = false
      return
    }

    fetchTransactions(1, true)
  }, [])

  useEffect(() => {
    if (!historicFilterWatchStartedRef.current) {
      historicFilterWatchStartedRef.current = true
      previousHistoricIdRef.current = filters.historic_entry_id

      if (filters.historic_entry_id) {
        fetchTransactions(1, true)
      }
      return
    }

    if (previousHistoricIdRef.current !== filters.historic_entry_id) {
      previousHistoricIdRef.current = filters.historic_entry_id
      fetchTransactions(1, true)
    }
  }, [filters.historic_entry_id])

  useEffect(() => {
    if (previousIdsSignatureRef.current === idsSignature) return
    previousIdsSignatureRef.current = idsSignature
    fetchTransactions(1, true)
  }, [idsSignature])

  const clearIdFilter = useCallback(() => {
    const params = new URLSearchParams(location.search)
    // the holding link also picked its entity; showing all drops both
    const fromHolding = params.has("holding")
    setFilters(prev =>
      prev.ids.length === 0 && !prev.holding
        ? prev
        : {
            ...prev,
            ids: [],
            holding: "",
            holding_name: "",
            entities: fromHolding ? [] : prev.entities,
          },
    )
    params.delete("id")
    params.delete("holding")
    params.delete("holding_name")
    if (fromHolding) params.delete("entity")
    const searchString = params.toString()
    navigateRouter(
      {
        pathname: location.pathname,
        search: searchString ? `?${searchString}` : "",
      },
      { replace: true, state: location.state },
    )
  }, [location.pathname, location.search, location.state, navigateRouter])

  const handleFilterChange = (key: keyof TransactionFilters, value: any) => {
    setFilters(prev => ({
      ...prev,
      [key]: value,
    }))
  }

  const handleScopeChange = (scope: TxScope) => {
    const allowed = new Set(scopeTxTypes(scope))
    setFilters(prev => ({
      ...prev,
      scope,
      product_types: scope === "account" ? [] : prev.product_types,
      types: prev.types.filter(type => allowed.has(type)),
      labels: scope === "investment" ? [] : prev.labels,
      excluded_labels: scope === "investment" ? [] : prev.excluded_labels,
      unlabeled: scope === "investment" ? false : prev.unlabeled,
    }))
  }

  const clearHistoricFilter = useCallback(() => {
    setFilters(prev => {
      if (!prev.historic_entry_id) {
        return prev
      }

      return {
        ...prev,
        historic_entry_id: "",
      }
    })

    setHistoricEntryName(null)

    const params = new URLSearchParams(location.search)
    params.delete("historic_entry_id")
    params.delete("historic_entry_name")

    const searchString = params.toString()

    navigateRouter(
      {
        pathname: location.pathname,
        search: searchString ? `?${searchString}` : "",
      },
      { replace: true, state: location.state },
    )
  }, [location.pathname, location.search, location.state, navigateRouter])

  const handleApplyFilters = () => {
    if (viewMode === "calendar") {
      fetchCalendarTransactions(calendarMonth, calendarYear)
    } else {
      fetchTransactions(1, true)
    }
  }

  const scopeRef = useRef(filters.scope)
  useEffect(() => {
    if (scopeRef.current === filters.scope) return
    scopeRef.current = filters.scope
    handleApplyFilters()
  }, [filters.scope])

  const handleClearFilters = () => {
    clearHistoricFilter()
    clearIdFilter()
    setFilters({
      scope: "all",
      entities: [],
      product_types: [],
      types: [],
      from_date: "",
      to_date: "",
      historic_entry_id: "",
      labels: [],
      excluded_labels: [],
      unlabeled: false,
      search: "",
      ids: [],
      holding: "",
      holding_name: "",
    })
    if (viewMode === "calendar") {
      fetchCalendarTransactions(calendarMonth, calendarYear, true)
    } else {
      fetchTransactions(1, true)
    }
  }

  const fetchCalendarTransactions = async (
    month: number,
    year: number,
    clearFilters?: boolean,
  ) => {
    const fetchId = ++latestFetchIdRef.current
    setLoadingTxs(true)

    try {
      // Calculate the actual visible date range in the calendar grid
      // The grid always shows 6 weeks (42 days) starting from Monday
      const firstDayOfMonth = new Date(year, month, 1)
      let startDay = firstDayOfMonth.getDay()
      startDay = startDay === 0 ? 6 : startDay - 1 // Adjust for Monday start

      // First visible day (may be in previous month)
      const firstVisibleDay = new Date(year, month, 1 - startDay)
      // Last visible day (42 days total in the grid)
      const lastVisibleDay = new Date(firstVisibleDay)
      lastVisibleDay.setDate(firstVisibleDay.getDate() + 41)

      // Format dates as YYYY-MM-DD without timezone conversion
      const formatDateStr = (d: Date) => {
        const yyyy = d.getFullYear()
        const mm = String(d.getMonth() + 1).padStart(2, "0")
        const dd = String(d.getDate()).padStart(2, "0")
        return `${yyyy}-${mm}-${dd}`
      }

      const fromDate = formatDateStr(firstVisibleDay)
      const toDate = formatDateStr(lastVisibleDay)

      const queryParams: TransactionQueryRequest = clearFilters
        ? {
            from_date: fromDate,
            to_date: toDate,
            limit: 1000,
          }
        : {
            ...toQueryFilters(filters),
            from_date: fromDate,
            to_date: toDate,
            limit: 1000,
          }

      Object.keys(queryParams).forEach(key => {
        const value = queryParams[key as keyof TransactionQueryRequest]
        if (Array.isArray(value) && value.length === 0) {
          delete queryParams[key as keyof TransactionQueryRequest]
        } else if (typeof value === "string" && value === "") {
          delete queryParams[key as keyof TransactionQueryRequest]
        }
      })

      const result = await getTransactions(queryParams)
      if (latestFetchIdRef.current === fetchId) {
        setCalendarTransactions(result.transactions)
      }
    } catch (err) {
      console.error("Error fetching calendar transactions:", err)
      if (latestFetchIdRef.current === fetchId) {
        showToast(t.common.unexpectedError, "error")
      }
    } finally {
      if (latestFetchIdRef.current === fetchId) {
        setLoadingTxs(false)
      }
    }
  }

  const handleCalendarMonthChange = (month: number, year: number) => {
    setCalendarMonth(month)
    setCalendarYear(year)
    fetchCalendarTransactions(month, year)
  }

  const handleViewModeChange = (mode: ViewMode) => {
    setViewMode(mode)
    if (mode === "calendar") {
      fetchCalendarTransactions(calendarMonth, calendarYear)
    }
  }

  const handlePageChange = (page: number) => {
    setCurrentPage(page)
    fetchTransactions(page, false)
  }

  const toggleCardExpansion = (transactionId: string) => {
    setExpandedCards(prev => {
      const newSet = new Set(prev)
      if (newSet.has(transactionId)) {
        newSet.delete(transactionId)
      } else {
        newSet.add(transactionId)
      }
      return newSet
    })
  }

  const handleBadgeClick = (
    type: "entity" | "productType" | "transactionType" | "label",
    value: string,
  ) => {
    const applied: string[] = {
      label: filters.labels,
      entity: filters.entities,
      productType: filters.product_types,
      transactionType: filters.types,
    }[type]
    if (applied.includes(value)) return

    triggerHaptic("selection")
    setFilters(prev => {
      switch (type) {
        case "label":
          if (!prev.labels.includes(value)) {
            return {
              ...prev,
              unlabeled: false,
              labels: [...prev.labels, value],
              excluded_labels: prev.excluded_labels.filter(id => id !== value),
            }
          }
          break
        case "entity":
          if (!prev.entities.includes(value)) {
            return {
              ...prev,
              entities: [...prev.entities, value],
            }
          }
          break
        case "productType":
          if (!prev.product_types.includes(value as ProductType)) {
            return {
              ...prev,
              scope: prev.scope === "account" ? "all" : prev.scope,
              product_types: [...prev.product_types, value as ProductType],
            }
          }
          break
        case "transactionType":
          if (!prev.types.includes(value as TxType)) {
            return {
              ...prev,
              scope: scopeTxTypes(prev.scope).includes(value as TxType)
                ? prev.scope
                : "all",
              types: [...prev.types, value as TxType],
            }
          }
          break
      }
      return prev
    })
  }

  const handleOpenCreateDialog = () => {
    setDialogMode("create")
    setSelectedTransaction(null)
    setIsDialogOpen(true)
  }

  const handleDialogClose = () => {
    if (isSubmittingTransaction) return
    setIsDialogOpen(false)
    setSelectedTransaction(null)
    setDialogMode("create")
  }

  const handleEditTransaction = (tx: TransactionItem) => {
    setDialogMode("edit")
    setSelectedTransaction(tx)
    setIsDialogOpen(true)
  }

  const handleRequestDelete = (tx: TransactionItem) => {
    setDeleteTarget(tx)
    setAdjustDeletedHolding(true)
    setIsDeleteDialogOpen(true)
  }

  const handleCancelDelete = () => {
    if (isDeletingTransaction) return
    setIsDeleteDialogOpen(false)
    setDeleteTarget(null)
  }

  const handleSubmitTransaction = async (
    result: ManualTransactionSubmitResult,
  ) => {
    const isEdit = dialogMode === "edit"
    setIsSubmittingTransaction(true)
    try {
      if (isEdit && result.transactionId) {
        const payload = Array.isArray(result.payload)
          ? result.payload[0]
          : result.payload
        await updateManualTransaction(result.transactionId, payload)
        if (payload.adjust_position !== undefined) {
          void refreshEntity(payload.entity_id)
        } else if (
          payload.product_type === ProductType.STOCK_ETF ||
          payload.product_type === ProductType.FUND
        ) {
          // price, fee and date changes can move what the holding cost
          void refreshEntity(payload.entity_id)
        }
        showToast(t.transactions.form.updateSuccess, "success")
      } else {
        await createManualTransaction(result.payload)
        showToast(t.transactions.form.createSuccess, "success")
        const payloads = Array.isArray(result.payload)
          ? result.payload
          : [result.payload]
        const hasBalanceUpdate = payloads.some(
          item =>
            "balance_account_id" in item && Boolean(item.balance_account_id),
        )
        const entityIds = [...new Set(payloads.map(item => item.entity_id))]
        entityIds.forEach(entityId =>
          updateEntityVirtualFeatures(
            entityId,
            hasBalanceUpdate ? ["TRANSACTIONS", "POSITION"] : ["TRANSACTIONS"],
          ),
        )
        if (hasBalanceUpdate) {
          void refreshData()
        } else if (payloads.some(item => item.update_position)) {
          entityIds.forEach(entityId => void refreshEntity(entityId))
        }
      }

      refreshGoalContributions?.()
      setIsDialogOpen(false)
      setSelectedTransaction(null)
      setDialogMode("create")

      if (viewMode === "calendar") {
        await fetchCalendarTransactions(calendarMonth, calendarYear)
      } else if (isEdit) {
        await fetchTransactions(currentPage, false)
      } else {
        await fetchTransactions(1, true)
      }
    } catch (error) {
      console.error("Error saving manual transaction:", error)
      const invalid = invalidTradeOf(error)
      showToast(
        invalid
          ? invalidTradeMessage(
              invalid,
              t.management.manualPositions.holdings.errors as Record<
                string,
                string
              >,
              locale,
              value =>
                formatNumber(value, locale, { maximumFractionDigits: 3 }),
              unitWords(
                t.management.manualPositions.holdings.units,
                (Array.isArray(result.payload)
                  ? result.payload[0]?.product_type
                  : result.payload.product_type) ?? ProductType.STOCK_ETF,
              ),
            )
          : t.transactions.form.submitError,
        "error",
      )
    } finally {
      setIsSubmittingTransaction(false)
    }
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return
    setIsDeletingTransaction(true)
    const targetId = deleteTarget.id
    try {
      await deleteManualTransaction(
        targetId,
        deleteHolding ? { adjustPosition: adjustDeletedHolding } : undefined,
      )
      if (deleteHolding && adjustDeletedHolding && deleteTarget) {
        void refreshEntity(deleteTarget.entity.id)
      }
      refreshGoalContributions?.()
      showToast(t.transactions.form.deleteSuccess, "success")
      setIsDeleteDialogOpen(false)
      setDeleteTarget(null)
      setExpandedCards(prev => {
        const next = new Set(prev)
        next.delete(targetId)
        return next
      })

      if (viewMode === "calendar") {
        await fetchCalendarTransactions(calendarMonth, calendarYear)
        return
      }

      const current = currentPage
      const result = await fetchTransactions(current, false)
      if (result && result.transactions.length === 0 && current > 1) {
        setCurrentPage(current - 1)
        await fetchTransactions(current - 1, false)
      }
    } catch (error) {
      console.error("Error deleting manual transaction:", error)
      showToast(t.transactions.form.deleteError, "error")
    } finally {
      setIsDeletingTransaction(false)
    }
  }

  const refreshCurrentView = async () => {
    if (viewMode === "calendar") {
      await fetchCalendarTransactions(calendarMonth, calendarYear)
    } else {
      await fetchTransactions(currentPage, false)
    }
  }

  const handleLabelsSaved = async () => {
    setLabelsTx(null)
    await Promise.all([refreshCurrentView(), refreshLabels()])
  }

  const handleCreateRuleFromTx = (tx: LabelableTx) => {
    setLabelsTx(null)
    setRuleFromTx(tx)
  }

  const handleRuleSaved = async () => {
    setRuleFromTx(null)
    await Promise.all([refreshCurrentView(), refreshLabels()])
  }

  const getTransactionTypeColor = (type: TxType): string => {
    switch (type) {
      case TxType.BUY:
      case TxType.INVESTMENT:
        return "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-100"
      case TxType.SELL:
      case TxType.REPAYMENT:
        return "bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-100"
      case TxType.DIVIDEND:
      case TxType.INTEREST:
        return "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100"
      case TxType.REWARD:
        return "bg-teal-100 text-teal-800 dark:bg-teal-900 dark:text-teal-100"
      case TxType.SWAP_FROM:
      case TxType.SWAP_TO:
      case TxType.TRANSFER_IN:
      case TxType.TRANSFER_OUT:
      case TxType.SWITCH_FROM:
      case TxType.SWITCH_TO:
        return "bg-gray-100 text-gray-800 dark:bg-gray-700 dark:text-gray-200"
      case TxType.FEE:
        return "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-100"
      case TxType.INFLOW:
        return "bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-100"
      case TxType.OUTFLOW:
        return "bg-rose-100 text-rose-800 dark:bg-rose-900 dark:text-rose-100"
      default:
        return "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100"
    }
  }

  const detailRowClass = "text-sm text-gray-600 dark:text-gray-400"
  const detailLabelClass = "font-medium text-gray-500 dark:text-gray-300"

  const getSourceInfo = (source: DataSource) => {
    if (source === DataSource.REAL) {
      return null
    }

    const Icon = getSourceIcon(source)

    return (
      <div className={`${detailRowClass} flex items-center gap-2`}>
        <span className={detailLabelClass}>{t.transactions.source}:</span>
        <span className="inline-flex items-center gap-1 text-gray-600 dark:text-gray-400">
          {Icon && <Icon className="h-3.5 w-3.5" />}
          {t.enums?.dataSource?.[source] || source}
        </span>
      </div>
    )
  }

  const renderTransactionDetails = (tx: any) => {
    const commonFields = <>{getSourceInfo(tx.source)}</>
    const grossAmountField =
      tx.type === TxType.DIVIDEND && tx.amount !== undefined ? (
        <div className={detailRowClass}>
          <span className={detailLabelClass}>
            {t.transactions.grossAmount}:
          </span>{" "}
          <Sensitive>
            {formatCurrency(
              tx.amount,
              locale,
              settings.general.defaultCurrency,
              tx.currency,
            )}
          </Sensitive>
        </div>
      ) : null

    switch (tx.product_type) {
      case ProductType.STOCK_ETF: {
        const stockTx = tx as StockTx
        return (
          <>
            {commonFields}
            {stockTx.ticker && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.ticker}:
                </span>{" "}
                {stockTx.ticker}
              </div>
            )}
            {stockTx.isin && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.isin}:</span>{" "}
                <span className="font-mono">{stockTx.isin}</span>
              </div>
            )}
            {stockTx.split_ratio != null && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.form.splitRatio}:
                </span>{" "}
                <Sensitive>
                  {formatNumber(stockTx.split_ratio, locale, {
                    maximumFractionDigits: 6,
                  })}
                </Sensitive>
              </div>
            )}
            {stockTx.shares != null && Number(stockTx.shares) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.shares}:
                </span>{" "}
                <Sensitive>
                  {formatNumber(stockTx.shares, locale, {
                    maximumFractionDigits: 3,
                  })}
                </Sensitive>
              </div>
            )}
            {Number(stockTx.price || 0) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.price}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    stockTx.price,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {grossAmountField}
            {stockTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    stockTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {stockTx.retentions != null && stockTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    stockTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {stockTx.market && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.market}:
                </span>{" "}
                {stockTx.market}
              </div>
            )}
          </>
        )
      }

      case ProductType.CRYPTO: {
        const cryptoTx = tx as CryptoCurrencyTx
        return (
          <>
            {commonFields}
            {cryptoTx.symbol && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.symbol}:
                </span>{" "}
                {cryptoTx.symbol}
              </div>
            )}
            {cryptoTx.currency_amount !== undefined && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.currencyAmount}:
                </span>{" "}
                <Sensitive>
                  {formatNumber(cryptoTx.currency_amount, locale, {
                    maximumFractionDigits: 3,
                  })}
                </Sensitive>
              </div>
            )}
            {Number(cryptoTx.price || 0) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.price}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    cryptoTx.price,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {grossAmountField}
            {cryptoTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    cryptoTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {cryptoTx.retentions != null && cryptoTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    cryptoTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
          </>
        )
      }

      case ProductType.MARKET_FORECAST: {
        const marketForecastTx = tx as MarketForecastTx
        return (
          <>
            {commonFields}
            {marketForecastTx.symbol && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.symbol}:
                </span>{" "}
                {marketForecastTx.symbol}
              </div>
            )}
            {marketForecastTx.size !== undefined && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.size}:</span>{" "}
                <Sensitive>
                  {formatNumber(marketForecastTx.size, locale, {
                    maximumFractionDigits: 3,
                  })}
                </Sensitive>
              </div>
            )}
            {Number(marketForecastTx.price || 0) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.price}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    marketForecastTx.price,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {grossAmountField}
            {marketForecastTx.retentions != null &&
              marketForecastTx.retentions > 0 && (
                <div className={detailRowClass}>
                  <span className={detailLabelClass}>
                    {t.transactions.retentions}:
                  </span>{" "}
                  <Sensitive>
                    {formatCurrency(
                      marketForecastTx.retentions,
                      locale,
                      settings.general.defaultCurrency,
                      tx.currency,
                    )}
                  </Sensitive>
                </div>
              )}
          </>
        )
      }

      case ProductType.FUND: {
        const fundTx = tx as FundTx
        return (
          <>
            {commonFields}
            <div className={detailRowClass}>
              <span className={detailLabelClass}>{t.transactions.isin}:</span>{" "}
              <span className="font-mono">{fundTx.isin}</span>
            </div>
            {fundTx.split_ratio != null && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.form.splitRatio}:
                </span>{" "}
                <Sensitive>
                  {formatNumber(fundTx.split_ratio, locale, {
                    maximumFractionDigits: 6,
                  })}
                </Sensitive>
              </div>
            )}
            {fundTx.shares != null && Number(fundTx.shares) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.shares}:
                </span>{" "}
                <Sensitive>
                  {formatNumber(fundTx.shares, locale, {
                    maximumFractionDigits: 3,
                  })}
                </Sensitive>
              </div>
            )}
            {Number(fundTx.price || 0) !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.price}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    fundTx.price,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {grossAmountField}
            {fundTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    fundTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {fundTx.retentions != null && fundTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    fundTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {fundTx.market && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.market}:
                </span>{" "}
                {fundTx.market}
              </div>
            )}
          </>
        )
      }
      case ProductType.FUND_PORTFOLIO: {
        const fpTx = tx as FundPortfolioTx & { portfolio_name?: string }
        return (
          <>
            {commonFields}
            {grossAmountField}
            {typeof fpTx.fees === "number" && fpTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    fpTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {fpTx.iban && (
              <div className={`${detailRowClass} break-all`}>
                <span className={detailLabelClass}>{t.transactions.iban}:</span>{" "}
                <span className="font-mono">{fpTx.iban}</span>
              </div>
            )}
            {fpTx.portfolio_name && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.portfolioName}:
                </span>{" "}
                {fpTx.portfolio_name}
              </div>
            )}
          </>
        )
      }

      case ProductType.ACCOUNT: {
        const accountTx = tx as AccountTx
        return (
          <>
            {commonFields}
            {accountTx.counterparty && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.labels.counterparty}:
                </span>{" "}
                {accountTx.counterparty}
              </div>
            )}
            {accountTx.iban && (
              <div className={`${detailRowClass} break-all`}>
                <span className={detailLabelClass}>{t.transactions.iban}:</span>{" "}
                <Sensitive>
                  <span className="font-mono" data-testid="tx-iban">
                    {formatIban(accountTx.iban, true)}
                  </span>
                </Sensitive>
              </div>
            )}
            {grossAmountField}
            {tx.type === TxType.INTEREST && tx.amount !== undefined && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.grossAmount}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    tx.amount,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {accountTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    accountTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {accountTx.retentions != null && accountTx.retentions !== 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    accountTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
                <EstimatedRetentionsNote tx={accountTx} />
              </div>
            )}
            {accountTx.interest_rate && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.interestRate}:
                </span>{" "}
                <Sensitive>
                  {(accountTx.interest_rate * 100).toFixed(2)}%
                </Sensitive>
              </div>
            )}
            {accountTx.avg_balance && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.avgBalance}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    accountTx.avg_balance,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
          </>
        )
      }

      case ProductType.FACTORING: {
        const factoringTx = tx as FactoringTx
        return (
          <>
            {commonFields}
            {grossAmountField}
            {factoringTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    factoringTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {factoringTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    factoringTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
          </>
        )
      }

      case ProductType.REAL_ESTATE_CF:
      case ProductType.ALTERNATIVE: {
        const projectTx = tx as RealEstateCFTx | AlternativeTx
        return (
          <>
            {commonFields}
            {grossAmountField}
            {projectTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    projectTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {projectTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    projectTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
                <EstimatedRetentionsNote tx={projectTx} />
              </div>
            )}
          </>
        )
      }

      case ProductType.DEPOSIT: {
        const depositTx = tx as DepositTx
        return (
          <>
            {commonFields}
            {grossAmountField}
            {depositTx.fees > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>{t.transactions.fees}:</span>{" "}
                <Sensitive>
                  {formatCurrency(
                    depositTx.fees,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
            {depositTx.retentions > 0 && (
              <div className={detailRowClass}>
                <span className={detailLabelClass}>
                  {t.transactions.retentions}:
                </span>{" "}
                <Sensitive>
                  {formatCurrency(
                    depositTx.retentions,
                    locale,
                    settings.general.defaultCurrency,
                    tx.currency,
                  )}
                </Sensitive>
              </div>
            )}
          </>
        )
      }

      default:
        return (
          <>
            {commonFields}
            {grossAmountField}
          </>
        )
    }
  }

  const hasTransactionDetails = (tx: any): boolean => {
    if (tx.type === TxType.DIVIDEND && tx.amount !== undefined) return true

    if (tx.source !== DataSource.REAL) return true

    switch (tx.product_type) {
      case ProductType.STOCK_ETF: {
        const stockTx = tx as StockTx
        return !!(
          stockTx.ticker ||
          stockTx.isin ||
          stockTx.shares ||
          Number(stockTx.price || 0) !== 0 ||
          (stockTx.fees && stockTx.fees > 0) ||
          (stockTx.retentions != null && stockTx.retentions > 0) ||
          stockTx.market
        )
      }
      case ProductType.FUND: {
        const fundTx = tx as FundTx
        return !!(
          fundTx.isin ||
          fundTx.shares ||
          fundTx.price ||
          fundTx.fees > 0 ||
          (fundTx.retentions != null && fundTx.retentions > 0) ||
          fundTx.market
        )
      }
      case ProductType.FUND_PORTFOLIO: {
        const fpTx = tx as FundPortfolioTx
        return !!(
          (typeof fpTx.fees === "number" && fpTx.fees > 0) ||
          fpTx.iban ||
          (fpTx as any).portfolio_name
        )
      }
      case ProductType.ACCOUNT: {
        const accountTx = tx as AccountTx
        return !!(
          tx.type === TxType.INTEREST ||
          isLabelableTx(tx) ||
          accountTx.iban ||
          accountTx.fees > 0 ||
          accountTx.retentions > 0 ||
          (accountTx.interest_rate && accountTx.interest_rate > 0) ||
          (accountTx.avg_balance && accountTx.avg_balance > 0)
        )
      }
      case ProductType.FACTORING: {
        const factoringTx = tx as FactoringTx
        return !!(factoringTx.fees > 0 || factoringTx.retentions > 0)
      }
      case ProductType.REAL_ESTATE_CF:
      case ProductType.ALTERNATIVE: {
        const projectTx = tx as RealEstateCFTx | AlternativeTx
        return !!(projectTx.fees > 0 || projectTx.retentions > 0)
      }
      case ProductType.DEPOSIT: {
        const depositTx = tx as DepositTx
        return !!(depositTx.fees > 0 || depositTx.retentions > 0)
      }
      case ProductType.CRYPTO: {
        const cryptoTx = tx as CryptoCurrencyTx
        return !!(
          cryptoTx.symbol ||
          cryptoTx.currency_amount ||
          cryptoTx.price ||
          cryptoTx.fees > 0 ||
          (cryptoTx.retentions != null && cryptoTx.retentions > 0)
        )
      }
      case ProductType.MARKET_FORECAST: {
        const marketForecastTx = tx as MarketForecastTx
        return !!(
          marketForecastTx.symbol ||
          marketForecastTx.size ||
          Number(marketForecastTx.price || 0) !== 0 ||
          (marketForecastTx.retentions != null &&
            marketForecastTx.retentions > 0)
        )
      }
      default:
        return false
    }
  }

  const renderTxActions = (tx: TransactionItem) => {
    const labelable = isLabelableTx(tx)
    const isManual = tx.source === DataSource.MANUAL
    if (!labelable && !isManual) return null
    return (
      <div className="mt-3 flex items-center gap-1 border-t border-border/60 pt-2">
        {labelable && (
          <>
            <button
              type="button"
              onClick={() => setLabelsTx(tx)}
              className={TX_ACTION_CLASS}
            >
              <Tag className="h-3.5 w-3.5" />
              {t.labels.editTransactionLabels}
            </button>
            <button
              type="button"
              onClick={() => setRuleFromTx(tx)}
              className={TX_ACTION_CLASS}
            >
              <Wand2 className="h-3.5 w-3.5" />
              {t.labels.createRuleFromMovement}
            </button>
          </>
        )}
        {isManual && (
          <div className="ml-auto flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => handleEditTransaction(tx)}
              className={TX_ICON_ACTION_CLASS}
              aria-label={t.common.edit}
              title={t.common.edit}
            >
              <Pencil className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => handleRequestDelete(tx)}
              className={cn(
                TX_ICON_ACTION_CLASS,
                "hover:bg-red-500/10 hover:text-red-600 dark:hover:text-red-400",
              )}
              aria-label={t.common.delete}
              title={t.common.delete}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>
    )
  }

  interface GroupedDay {
    dateKey: string
    dayLabel: string
    transactions: TransactionItem[]
  }

  interface GroupedMonth {
    monthKey: string
    monthLabel: string
    days: GroupedDay[]
  }

  const groupedTransactions = useMemo((): GroupedMonth[] => {
    if (!transactions?.transactions.length) return []

    const monthsMap = new Map<string, Map<string, TransactionItem[]>>()

    transactions.transactions.forEach(tx => {
      const date = new Date(tx.date)
      const monthKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`
      const dayKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`

      if (!monthsMap.has(monthKey)) {
        monthsMap.set(monthKey, new Map())
      }
      const daysMap = monthsMap.get(monthKey)!
      if (!daysMap.has(dayKey)) {
        daysMap.set(dayKey, [])
      }
      daysMap.get(dayKey)!.push(tx)
    })

    const result: GroupedMonth[] = []

    const sortedMonths = Array.from(monthsMap.keys()).sort((a, b) =>
      b.localeCompare(a),
    )

    sortedMonths.forEach(monthKey => {
      const daysMap = monthsMap.get(monthKey)!
      const [year, month] = monthKey.split("-").map(Number)

      const monthLabel = new Intl.DateTimeFormat(locale, {
        month: "long",
        year: "numeric",
      }).format(new Date(year, month - 1, 1))

      const sortedDays = Array.from(daysMap.keys()).sort((a, b) =>
        b.localeCompare(a),
      )

      const days: GroupedDay[] = sortedDays.map(dayKey => {
        const [, , day] = dayKey.split("-").map(Number)
        const dayDate = new Date(year, month - 1, day)

        const dayLabel = new Intl.DateTimeFormat(locale, {
          weekday: "short",
          day: "numeric",
        }).format(dayDate)

        return {
          dateKey: dayKey,
          dayLabel,
          transactions: daysMap.get(dayKey)!,
        }
      })

      result.push({
        monthKey,
        monthLabel,
        days,
      })
    })

    return result
  }, [transactions, locale])

  const renderFilterFields = () => (
    <>
      <div className="w-full sm:w-auto">
        <Label className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1">
          <ListFilter className="h-3 w-3" />
          <span>{t.transactions.scope.label}</span>
        </Label>
        <div
          role="radiogroup"
          aria-label={t.transactions.scope.label}
          className="flex h-10 w-full gap-0.5 rounded-md border border-input bg-background p-1 sm:w-auto"
        >
          {TX_SCOPES.map(scope => (
            <button
              key={scope}
              type="button"
              role="radio"
              aria-checked={filters.scope === scope}
              onClick={() => handleScopeChange(scope)}
              data-testid={`tx-scope-${scope}`}
              className={cn(
                "flex-1 whitespace-nowrap rounded px-3 text-xs font-medium transition-colors sm:flex-none",
                filters.scope === scope
                  ? "bg-foreground text-background"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {t.transactions.scope[scope]}
            </button>
          ))}
        </div>
      </div>

      <div className="w-full sm:flex-1 sm:min-w-[180px] sm:max-w-[240px]">
        <Label
          htmlFor="entities"
          className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
        >
          <Landmark className="h-3 w-3" />
          <span>{t.transactions.entities}</span>
        </Label>
        <EntitySelector
          entities={filteredEntities}
          selectedEntityIds={filters.entities}
          onSelectionChange={value => handleFilterChange("entities", value)}
          className="w-full"
        />
      </div>

      {filters.scope !== "account" && (
        <div className="w-full sm:flex-1 sm:min-w-[180px] sm:max-w-[240px]">
          <Label
            htmlFor="product-types"
            className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
          >
            <Layers className="h-3 w-3" />
            <span>{t.transactions.productTypes}</span>
          </Label>
          <MultiSelect
            options={productTypeOptions}
            value={filters.product_types}
            onChange={value => handleFilterChange("product_types", value)}
            placeholder={t.transactions.selectProductTypes}
            className="w-full"
          />
        </div>
      )}

      <div className="w-full sm:flex-1 sm:min-w-[180px] sm:max-w-[240px]">
        <Label
          htmlFor="transaction-types"
          className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
        >
          <ArrowLeftRight className="h-3 w-3" />
          <span>{t.transactions.transactionTypes}</span>
        </Label>
        <MultiSelect
          options={transactionTypeOptions}
          value={filters.types}
          onChange={value => handleFilterChange("types", value)}
          placeholder={t.transactions.selectTransactionTypes}
          className="w-full"
        />
      </div>

      {filters.scope !== "investment" && (
        <div className="w-full sm:flex-1 sm:min-w-[240px] sm:max-w-[320px]">
          <Label
            htmlFor="transaction-labels"
            className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
          >
            <Tag className="h-3 w-3" />
            <span>{t.labels.title}</span>
          </Label>
          <LabelFilterSelect
            value={labelFilterValue}
            onChange={handleLabelFilterChange}
            placeholder={t.labels.anyLabel}
            className="w-full"
          />
        </div>
      )}

      <div className="w-full sm:flex-1 sm:min-w-[180px] sm:max-w-[240px]">
        <Label
          htmlFor="transaction-search"
          className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
        >
          <Search className="h-3 w-3" />
          <span>{t.transactions.name}</span>
        </Label>
        <Input
          id="transaction-search"
          value={filters.search}
          maxLength={100}
          placeholder={t.labels.searchTextPlaceholder}
          onChange={event => handleFilterChange("search", event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter") handleApplyFilters()
          }}
        />
      </div>

      {viewMode === "list" && (
        <>
          <div className="w-full sm:flex-1 sm:min-w-[200px] sm:max-w-[240px]">
            <Label
              htmlFor="from-date"
              className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
            >
              <Calendar className="h-3 w-3" />
              {t.transactions.fromDate}
            </Label>
            <DatePicker
              id="from-date"
              value={filters.from_date}
              onChange={value => handleFilterChange("from_date", value)}
              placeholder={t.transactions.fromDate}
            />
          </div>

          <div className="w-full sm:flex-1 sm:min-w-[200px] sm:max-w-[240px]">
            <Label
              htmlFor="to-date"
              className="text-xs font-medium mb-1 block text-gray-500 dark:text-gray-400 flex items-center gap-1"
            >
              <Calendar className="h-3 w-3" />
              {t.transactions.toDate}
            </Label>
            <DatePicker
              id="to-date"
              value={filters.to_date}
              onChange={value => handleFilterChange("to_date", value)}
              placeholder={t.transactions.toDate}
            />
          </div>
        </>
      )}

      <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
        <Button
          onClick={handleApplyFilters}
          disabled={loadingTxs}
          size="icon"
          title={t.transactions.search}
        >
          <Search className="h-4 w-4" />
        </Button>
        <Button
          variant="outline"
          onClick={handleClearFilters}
          disabled={loadingTxs}
          size="icon"
          title={t.transactions.clear}
        >
          <Eraser className="h-4 w-4" />
        </Button>
      </div>
    </>
  )

  return (
    <>
      <div ref={pageRootRef} className="space-y-6">
        {returnTo && (
          <div className="-mb-4">
            <button
              type="button"
              data-testid="return-to-origin"
              onClick={handleReturn}
              className="-ml-1 inline-flex min-h-8 items-center gap-1.5 rounded-md px-1 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              <ArrowLeft className="h-4 w-4" />
              {t.common.backTo.replace("{page}", returnTo.label)}
            </button>
          </div>
        )}
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-2xl sm:text-3xl font-bold text-gray-900 dark:text-gray-100 shrink-0">
            {t.transactions.title}
          </h1>
          <div className="flex items-center gap-1.5 sm:gap-2">
            <div className="flex h-8 items-center rounded-md border border-gray-200 dark:border-gray-700 p-0.5 sm:h-9 sm:p-1">
              <button
                onClick={() => handleViewModeChange("list")}
                aria-pressed={viewMode === "list"}
                className={`flex h-full items-center gap-1 rounded px-2 py-0 text-xs font-medium transition-colors sm:px-2.5 sm:text-sm ${
                  viewMode === "list"
                    ? "bg-gray-900 text-white dark:bg-white dark:text-gray-900"
                    : "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
                }`}
              >
                <List className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
                <span className="hidden sm:inline">
                  {t.transactions.calendar.listView}
                </span>
              </button>
              <button
                onClick={() => handleViewModeChange("calendar")}
                aria-pressed={viewMode === "calendar"}
                className={`flex h-full items-center gap-1 rounded px-2 py-0 text-xs font-medium transition-colors sm:px-2.5 sm:text-sm ${
                  viewMode === "calendar"
                    ? "bg-gray-900 text-white dark:bg-white dark:text-gray-900"
                    : "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
                }`}
              >
                <CalendarDays className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
                <span className="hidden sm:inline">
                  {t.transactions.calendar.calendarView}
                </span>
              </button>
            </div>
            <Button
              onClick={handleOpenCreateDialog}
              size="sm"
              className="flex items-center gap-1.5 px-2.5 sm:px-3 h-8 sm:h-9"
            >
              <Plus className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
              <span className="hidden sm:inline">
                {t.transactions.addManualTransaction}
              </span>
            </Button>
          </div>
        </div>

        <div className="sm:hidden">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowMobileFilters(prev => !prev)}
            className="flex items-center gap-2 h-8"
          >
            <SlidersHorizontal size={14} />
            <span>{t.transactions.filters}</span>
            {activeFilterCount > 0 && (
              <span className="inline-flex items-center justify-center rounded-full bg-foreground text-background text-[0.65rem] font-semibold h-5 min-w-5 px-1">
                {activeFilterCount}
              </span>
            )}
            <ChevronDown
              size={14}
              className={cn(
                "transition-transform",
                showMobileFilters && "rotate-180",
              )}
            />
          </Button>
          <AnimatePresence initial={false}>
            {showMobileFilters && (
              <motion.div
                initial={{ height: 0, opacity: 0 }}
                animate={{ height: "auto", opacity: 1 }}
                exit={{ height: 0, opacity: 0 }}
                transition={{ duration: 0.2, ease: "easeInOut" }}
                className={cn(
                  "-mx-6",
                  showMobileFilters ? "overflow-visible" : "overflow-hidden",
                )}
              >
                <Card className="mt-3 rounded-none border-x-0 p-4">
                  <div className="flex flex-wrap items-end gap-3">
                    {renderFilterFields()}
                  </div>
                </Card>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        <Card className="hidden sm:block p-4">
          <div className="flex flex-wrap items-end gap-3">
            {renderFilterFields()}
          </div>
        </Card>

        {filters.historic_entry_id && (
          <div className="flex flex-col gap-3 rounded-md border border-blue-200 bg-blue-50 p-4 text-blue-700 dark:border-blue-500/40 dark:bg-blue-900/20 dark:text-blue-200 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <p className="text-sm font-semibold">
                {t.transactions.historicFilter.title}
              </p>
              <p className="text-xs">
                {historicEntryName
                  ? t.transactions.historicFilter.description.replace(
                      "{project}",
                      historicEntryName,
                    )
                  : t.transactions.historicFilter.descriptionGeneric}
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="self-start sm:self-auto"
              onClick={clearHistoricFilter}
            >
              {t.transactions.historicFilter.clear}
            </Button>
          </div>
        )}

        {filters.holding && (
          <div
            className="flex flex-col gap-3 rounded-md border border-blue-200 bg-blue-50 p-4 text-blue-700 dark:border-blue-500/40 dark:bg-blue-900/20 dark:text-blue-200 sm:flex-row sm:items-center sm:justify-between"
            data-testid="transactions-holding-filter"
          >
            <div className="space-y-1">
              <p className="text-sm font-semibold">
                {t.transactions.holdingFilter.title.replace(
                  "{name}",
                  filters.holding_name ||
                    filters.holding.slice(filters.holding.indexOf(":") + 1),
                )}
              </p>
              <p className="text-xs">
                {t.transactions.holdingFilter.description}
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="self-start sm:self-auto"
              onClick={clearIdFilter}
            >
              {t.transactions.holdingFilter.clear}
            </Button>
          </div>
        )}

        {filters.ids.length > 0 && (
          <div
            className="flex flex-col gap-3 rounded-md border border-blue-200 bg-blue-50 p-4 text-blue-700 dark:border-blue-500/40 dark:bg-blue-900/20 dark:text-blue-200 sm:flex-row sm:items-center sm:justify-between"
            data-testid="transactions-id-filter"
          >
            <div className="space-y-1">
              <p className="text-sm font-semibold">
                {t.transactions.idFilter.title}
              </p>
              <p className="text-xs">{t.transactions.idFilter.description}</p>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="self-start sm:self-auto"
              onClick={clearIdFilter}
            >
              {t.transactions.idFilter.clear}
            </Button>
          </div>
        )}

        {viewMode === "calendar" && (
          <TransactionsCalendarView
            transactions={calendarTransactions}
            loading={loadingTxs}
            currentMonth={calendarMonth}
            currentYear={calendarYear}
            onMonthChange={handleCalendarMonthChange}
            onBadgeClick={handleBadgeClick}
            onEditLabels={setLabelsTx}
            renderActions={renderTxActions}
          />
        )}

        {viewMode === "list" && transactions && (
          <>
            {/* Desktop Results Card */}
            <Card className="hidden md:block overflow-hidden">
              {transactions.transactions.length === 0 ? (
                <EmptyState
                  icon={Search}
                  title={t.transactions.noTransactionsFound}
                  className="py-16"
                />
              ) : (
                <>
                  {/* Desktop Grouped List */}
                  <div className="px-6 pt-6 pb-4 space-y-6">
                    {groupedTransactions.map((monthGroup, monthIndex) => (
                      <div key={monthGroup.monthKey}>
                        <div className="mb-3 flex items-center justify-between gap-3">
                          <h3 className="min-w-0 truncate text-sm font-semibold uppercase tracking-wider text-gray-500 dark:text-gray-400 capitalize">
                            {monthGroup.monthLabel}
                          </h3>
                          {monthIndex === 0 && (
                            <div className="flex shrink-0 items-center gap-1.5">
                              {loadingTxs && <LoadingSpinner size="sm" />}
                              <TransactionPagination
                                currentPage={currentPage}
                                canGoPrevious={currentPage > 1}
                                canGoNext={
                                  transactions?.transactions.length >=
                                  ITEMS_PER_PAGE
                                }
                                loading={loadingTxs}
                                onPageChange={handlePageChange}
                                className="shrink-0"
                              />
                            </div>
                          )}
                        </div>
                        <div className="space-y-1">
                          {monthGroup.days.map(dayGroup => (
                            <div key={dayGroup.dateKey}>
                              <div className="flex items-center gap-3 py-2">
                                <span className="text-xs font-medium text-gray-400 dark:text-gray-500 w-16 capitalize">
                                  {dayGroup.dayLabel}
                                </span>
                                <div className="flex-1 h-px bg-gray-100 dark:bg-gray-800" />
                              </div>
                              <div className="space-y-1 ml-0">
                                {dayGroup.transactions.map(tx => {
                                  const isExpanded = expandedCards.has(tx.id)
                                  const hasDetails = hasTransactionDetails(tx)
                                  const displayAmount =
                                    getTransactionDisplayAmount(
                                      tx.amount,
                                      tx.net_amount,
                                    )
                                  const receivedUnits = getReceivedUnits(
                                    tx as any,
                                    locale,
                                  )
                                  const displayType = getTransactionDisplayType(
                                    tx.type,
                                    displayAmount,
                                  )
                                  return (
                                    <div
                                      key={tx.id}
                                      className="group rounded-lg hover:bg-gray-50 dark:hover:bg-gray-900/50 transition-colors"
                                    >
                                      <div className="py-3 px-3">
                                        <div
                                          onClick={
                                            hasDetails
                                              ? () => toggleCardExpansion(tx.id)
                                              : undefined
                                          }
                                          className={cn(
                                            "min-w-0 font-medium text-sm text-gray-900 dark:text-gray-100 whitespace-normal break-words leading-snug",
                                            hasDetails && "cursor-pointer",
                                          )}
                                        >
                                          {tx.name}
                                        </div>
                                        <div className="mt-1 flex items-center justify-between gap-3">
                                          <div className="min-w-0 flex-1 flex flex-wrap items-center gap-2">
                                            <Badge
                                              className={`${getTransactionTypeColor(tx.type)} text-xs inline-flex items-center justify-center gap-1 cursor-pointer hover:opacity-80 transition-opacity text-center whitespace-normal break-words leading-tight`}
                                              onClick={() =>
                                                handleBadgeClick(
                                                  "transactionType",
                                                  tx.type,
                                                )
                                              }
                                            >
                                              {getIconForTxType(
                                                tx.type,
                                                "h-3 w-3",
                                              )}
                                              <span className="text-center leading-tight">
                                                {t.enums?.transactionType?.[
                                                  tx.type
                                                ] || tx.type}
                                              </span>
                                            </Badge>
                                            <Badge
                                              className={`${getProductTypeColor(tx.product_type)} text-xs inline-flex items-center justify-center gap-1 cursor-pointer hover:opacity-80 transition-opacity text-center whitespace-normal break-words leading-tight max-w-[11rem]`}
                                              onClick={() =>
                                                handleBadgeClick(
                                                  "productType",
                                                  tx.product_type,
                                                )
                                              }
                                            >
                                              {getIconForProductType(
                                                tx.product_type,
                                              )}
                                              <span className="text-center leading-tight">
                                                {t.enums?.productType?.[
                                                  tx.product_type
                                                ] || tx.product_type}
                                              </span>
                                            </Badge>
                                            <EntityBadge
                                              name={tx.entity.name}
                                              origin={tx.entity.origin}
                                              onClick={() =>
                                                handleBadgeClick(
                                                  "entity",
                                                  tx.entity.id,
                                                )
                                              }
                                              className="text-xs justify-center text-center leading-tight max-w-[11rem]"
                                            />
                                            {isLabelableTx(tx) && (
                                              <TransactionLabels
                                                tx={tx}
                                                onLabelClick={labelId =>
                                                  handleBadgeClick(
                                                    "label",
                                                    labelId,
                                                  )
                                                }
                                                onEdit={() => setLabelsTx(tx)}
                                              />
                                            )}
                                          </div>

                                          <div className="shrink-0 flex items-center gap-1.5 self-center -translate-y-0.5">
                                            {(receivedUnits ||
                                              shouldDisplayTransactionAmount(
                                                tx.type,
                                                tx.amount,
                                              )) && (
                                              <div
                                                onClick={
                                                  hasDetails
                                                    ? () =>
                                                        toggleCardExpansion(
                                                          tx.id,
                                                        )
                                                    : undefined
                                                }
                                                className={cn(
                                                  "text-right",
                                                  hasDetails &&
                                                    "cursor-pointer",
                                                )}
                                              >
                                                <div
                                                  className={`font-semibold ${
                                                    displayType === "in"
                                                      ? "text-green-600 dark:text-green-400"
                                                      : tx.type === TxType.FEE
                                                        ? "text-red-600 dark:text-red-400"
                                                        : "text-gray-900 dark:text-gray-100"
                                                  }`}
                                                >
                                                  <Sensitive>
                                                    {receivedUnits ?? (
                                                      <>
                                                        {getTransactionDisplaySign(
                                                          tx.type,
                                                          displayAmount,
                                                        )}
                                                        <FormattedMarketValue
                                                          value={formatCurrency(
                                                            Math.abs(
                                                              displayAmount,
                                                            ),
                                                            locale,
                                                            settings.general
                                                              .defaultCurrency,
                                                            tx.currency,
                                                          )}
                                                          locale={locale}
                                                        />
                                                      </>
                                                    )}
                                                  </Sensitive>
                                                </div>
                                              </div>
                                            )}

                                            {hasDetails && (
                                              <button
                                                data-testid="expand-tx"
                                                onClick={() =>
                                                  toggleCardExpansion(tx.id)
                                                }
                                                className="p-1 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 transition-colors"
                                              >
                                                {isExpanded ? (
                                                  <ChevronUp className="h-4 w-4" />
                                                ) : (
                                                  <ChevronDown className="h-4 w-4" />
                                                )}
                                              </button>
                                            )}
                                          </div>
                                        </div>
                                      </div>
                                      {hasDetails && (
                                        <AnimatePresence initial={false}>
                                          {isExpanded && (
                                            <motion.div
                                              initial={{
                                                height: 0,
                                                opacity: 0,
                                              }}
                                              animate={{
                                                height: "auto",
                                                opacity: 1,
                                              }}
                                              exit={{ height: 0, opacity: 0 }}
                                              transition={{
                                                duration: 0.2,
                                                ease: "easeInOut",
                                              }}
                                              className="overflow-hidden"
                                            >
                                              <div className="px-3 pb-3 ml-0">
                                                <div className="pl-4 space-y-2 border-l-2 border-gray-200 dark:border-gray-700">
                                                  {renderTransactionDetails(tx)}
                                                  {renderTxActions(tx)}
                                                </div>
                                              </div>
                                            </motion.div>
                                          )}
                                        </AnimatePresence>
                                      )}
                                    </div>
                                  )
                                })}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>

                  <TransactionPagination
                    currentPage={currentPage}
                    canGoPrevious={currentPage > 1}
                    canGoNext={
                      transactions?.transactions.length >= ITEMS_PER_PAGE
                    }
                    loading={loadingTxs}
                    onPageChange={handlePageChange}
                    showScrollToTop={showScrollToTop}
                    onScrollToTop={handleScrollToTop}
                    className="w-full px-6 pb-6"
                  />
                </>
              )}
            </Card>

            {/* Mobile No Results */}
            {transactions.transactions.length === 0 && (
              <EmptyState
                icon={Search}
                title={t.transactions.noTransactionsFound}
                className="py-16 md:hidden"
              />
            )}

            {/* Mobile Grouped List */}
            {transactions.transactions.length > 0 && (
              <div className="md:hidden space-y-6">
                {groupedTransactions.map((monthGroup, monthIndex) => (
                  <div key={monthGroup.monthKey}>
                    <div className="mb-3 flex items-center justify-between gap-3">
                      <h3 className="min-w-0 truncate text-sm font-semibold uppercase tracking-wider text-gray-500 dark:text-gray-400 capitalize">
                        {monthGroup.monthLabel}
                      </h3>
                      {monthIndex === 0 && (
                        <div className="flex shrink-0 items-center gap-1.5">
                          {loadingTxs && <LoadingSpinner size="sm" />}
                          <TransactionPagination
                            currentPage={currentPage}
                            canGoPrevious={currentPage > 1}
                            canGoNext={
                              transactions?.transactions.length >=
                              ITEMS_PER_PAGE
                            }
                            loading={loadingTxs}
                            onPageChange={handlePageChange}
                            className="shrink-0"
                          />
                        </div>
                      )}
                    </div>
                    <div className="space-y-1">
                      {monthGroup.days.map(dayGroup => (
                        <div key={dayGroup.dateKey}>
                          <div className="flex items-center gap-3 py-2">
                            <span className="text-xs font-medium text-gray-400 dark:text-gray-500 w-16 capitalize">
                              {dayGroup.dayLabel}
                            </span>
                            <div className="flex-1 h-px bg-gray-100 dark:bg-gray-800" />
                          </div>
                          <div className="space-y-1 ml-0">
                            {dayGroup.transactions.map(tx => {
                              const isExpanded = expandedCards.has(tx.id)
                              const hasDetails = hasTransactionDetails(tx)
                              const displayAmount = getTransactionDisplayAmount(
                                tx.amount,
                                tx.net_amount,
                              )
                              const receivedUnits = getReceivedUnits(
                                tx as any,
                                locale,
                              )
                              const displayType = getTransactionDisplayType(
                                tx.type,
                                displayAmount,
                              )
                              return (
                                <div
                                  key={tx.id}
                                  className="group rounded-lg hover:bg-gray-50 dark:hover:bg-gray-900/50 transition-colors"
                                >
                                  <div className="py-3 pl-3 pr-1.5">
                                    <div
                                      onClick={
                                        hasDetails
                                          ? () => toggleCardExpansion(tx.id)
                                          : undefined
                                      }
                                      className={cn(
                                        "min-w-0 font-medium text-sm text-gray-900 dark:text-gray-100 whitespace-normal break-words leading-snug",
                                        hasDetails && "cursor-pointer",
                                      )}
                                    >
                                      {tx.name}
                                    </div>
                                    <div className="mt-1 flex items-center justify-between gap-3">
                                      <div className="min-w-0 flex-1 flex flex-wrap items-center gap-2">
                                        <Badge
                                          className={`${getTransactionTypeColor(tx.type)} text-xs inline-flex items-center justify-center gap-1 cursor-pointer hover:opacity-80 transition-opacity text-center whitespace-normal break-words leading-tight`}
                                          title={
                                            t.enums?.transactionType?.[
                                              tx.type
                                            ] || tx.type
                                          }
                                          onClick={() =>
                                            handleBadgeClick(
                                              "transactionType",
                                              tx.type,
                                            )
                                          }
                                        >
                                          {getIconForTxType(tx.type, "h-3 w-3")}
                                          <span
                                            className={cn(
                                              "text-center leading-tight",
                                              ACCOUNT_MOVEMENT_TX_TYPES.includes(
                                                tx.type,
                                              ) && "sr-only",
                                            )}
                                          >
                                            {t.enums?.transactionType?.[
                                              tx.type
                                            ] || tx.type}
                                          </span>
                                        </Badge>
                                        <Badge
                                          className={`${getProductTypeColor(tx.product_type)} text-xs inline-flex items-center justify-center gap-1 cursor-pointer hover:opacity-80 transition-opacity text-center whitespace-normal break-words leading-tight max-w-[11rem]`}
                                          onClick={() =>
                                            handleBadgeClick(
                                              "productType",
                                              tx.product_type,
                                            )
                                          }
                                        >
                                          {getIconForProductType(
                                            tx.product_type,
                                          )}
                                          <span className="text-center leading-tight">
                                            {t.enums?.productType?.[
                                              tx.product_type
                                            ] || tx.product_type}
                                          </span>
                                        </Badge>
                                        <EntityBadge
                                          name={tx.entity.name}
                                          origin={tx.entity.origin}
                                          onClick={() =>
                                            handleBadgeClick(
                                              "entity",
                                              tx.entity.id,
                                            )
                                          }
                                          className="text-xs justify-center text-center leading-tight max-w-[11rem]"
                                        />
                                        {isLabelableTx(tx) && (
                                          <TransactionLabels
                                            tx={tx}
                                            onLabelClick={labelId =>
                                              handleBadgeClick("label", labelId)
                                            }
                                            onEdit={() => setLabelsTx(tx)}
                                            compact
                                          />
                                        )}
                                      </div>

                                      <div className="shrink-0 flex items-center gap-1.5 self-center -translate-y-3">
                                        <div
                                          onClick={
                                            hasDetails
                                              ? () => toggleCardExpansion(tx.id)
                                              : undefined
                                          }
                                          className={cn(
                                            "text-right",
                                            hasDetails && "cursor-pointer",
                                            !receivedUnits &&
                                              !shouldDisplayTransactionAmount(
                                                tx.type,
                                                tx.amount,
                                              ) &&
                                              "hidden",
                                          )}
                                        >
                                          <div
                                            className={`font-semibold ${
                                              displayType === "in"
                                                ? "text-green-600 dark:text-green-400"
                                                : tx.type === TxType.FEE
                                                  ? "text-red-600 dark:text-red-400"
                                                  : "text-gray-900 dark:text-gray-100"
                                            }`}
                                          >
                                            {!receivedUnits &&
                                              getTransactionDisplaySign(
                                                tx.type,
                                                displayAmount,
                                              )}
                                            <Sensitive>
                                              {receivedUnits ?? (
                                                <FormattedMarketValue
                                                  value={formatCurrency(
                                                    Math.abs(displayAmount),
                                                    locale,
                                                    settings.general
                                                      .defaultCurrency,
                                                    tx.currency,
                                                  )}
                                                  locale={locale}
                                                />
                                              )}
                                            </Sensitive>
                                          </div>
                                        </div>

                                        {hasDetails && (
                                          <button
                                            data-testid="expand-tx"
                                            onClick={() =>
                                              toggleCardExpansion(tx.id)
                                            }
                                            className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 transition-colors"
                                          >
                                            {isExpanded ? (
                                              <ChevronUp className="h-4 w-4" />
                                            ) : (
                                              <ChevronDown className="h-4 w-4" />
                                            )}
                                          </button>
                                        )}
                                      </div>
                                    </div>
                                  </div>
                                  {hasDetails && (
                                    <AnimatePresence initial={false}>
                                      {isExpanded && (
                                        <motion.div
                                          initial={{ height: 0, opacity: 0 }}
                                          animate={{
                                            height: "auto",
                                            opacity: 1,
                                          }}
                                          exit={{ height: 0, opacity: 0 }}
                                          transition={{
                                            duration: 0.2,
                                            ease: "easeInOut",
                                          }}
                                          className="overflow-hidden"
                                        >
                                          <div className="px-3 pb-3 ml-0">
                                            <div className="pl-4 space-y-2 border-l-2 border-gray-200 dark:border-gray-700">
                                              {renderTransactionDetails(tx)}
                                              {renderTxActions(tx)}
                                            </div>
                                          </div>
                                        </motion.div>
                                      )}
                                    </AnimatePresence>
                                  )}
                                </div>
                              )
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}

                <TransactionPagination
                  currentPage={currentPage}
                  canGoPrevious={currentPage > 1}
                  canGoNext={
                    transactions?.transactions.length >= ITEMS_PER_PAGE
                  }
                  loading={loadingTxs}
                  onPageChange={handlePageChange}
                  showScrollToTop={showScrollToTop}
                  onScrollToTop={handleScrollToTop}
                  className="mt-6 w-full"
                />
              </div>
            )}
          </>
        )}
      </div>

      <ManualTransactionDialog
        isOpen={isDialogOpen}
        mode={dialogMode}
        transaction={selectedTransaction}
        entities={manualEntityOptions}
        currencyOptions={currencyOptions}
        defaultCurrency={defaultCurrency}
        onClose={handleDialogClose}
        onSubmit={handleSubmitTransaction}
        isSubmitting={isSubmittingTransaction}
      />

      <ConfirmationDialog
        isOpen={isDeleteDialogOpen}
        title={t.transactions.deleteManualTransactionTitle}
        message={t.transactions.deleteManualTransactionMessage}
        confirmText={t.common.delete}
        cancelText={t.common.cancel}
        onConfirm={handleConfirmDelete}
        onCancel={handleCancelDelete}
        isLoading={isDeletingTransaction}
        warning={t.transactions.deleteManualTransactionWarning}
        details={
          deleteHolding && deleteTarget ? (
            <div
              className="mb-3 flex items-start gap-3 rounded-md border border-border p-3"
              data-testid="delete-tx-holding"
            >
              <Switch
                id="delete-tx-follow-holding"
                data-testid="delete-tx-follow-holding"
                checked={adjustDeletedHolding}
                onCheckedChange={setAdjustDeletedHolding}
                disabled={isDeletingTransaction}
              />
              <div className="space-y-0.5">
                <Label
                  htmlFor="delete-tx-follow-holding"
                  className="cursor-pointer text-sm"
                >
                  {withUnits(
                    deleteTarget.type === TxType.SELL
                      ? t.management.manualPositions.holdings.transactions
                          .adjustDeleteSale
                      : t.management.manualPositions.holdings.transactions
                          .adjustDelete,
                    unitWords(
                      t.management.manualPositions.holdings.units,
                      deleteTarget.product_type,
                      deleteTarget.symbol,
                    ),
                  )
                    .replace("{name}", deleteHolding.name)
                    .replace(
                      "{shares}",
                      formatQuantity(
                        Number(
                          (deleteTarget.product_type === ProductType.CRYPTO
                            ? deleteTarget.currency_amount
                            : deleteTarget.shares) ?? 0,
                        ),
                        locale,
                        deleteTarget.product_type,
                      ),
                    )}
                </Label>
                <p className="text-xs text-muted-foreground">
                  {
                    t.management.manualPositions.holdings.transactions
                      .adjustHint
                  }
                </p>
              </div>
            </div>
          ) : undefined
        }
      />

      <TransactionLabelsDialog
        isOpen={labelsTx !== null}
        tx={labelsTx}
        onClose={() => setLabelsTx(null)}
        onSaved={handleLabelsSaved}
        onCreateRule={handleCreateRuleFromTx}
      />

      <LabelingRuleDialog
        isOpen={ruleFromTx !== null}
        rule={null}
        fromTx={ruleFromTx}
        onClose={() => setRuleFromTx(null)}
        onSaved={handleRuleSaved}
      />
    </>
  )
}
