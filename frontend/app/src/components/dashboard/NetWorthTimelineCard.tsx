import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { createPortal } from "react-dom"
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import {
  CalendarDays,
  Check,
  LineChart as LineChartIcon,
  Maximize2,
  Minimize2,
  SlidersHorizontal,
  X,
} from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card"
import { Button } from "@/components/ui/Button"
import { DatePicker } from "@/components/ui/DatePicker"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { Sensitive } from "@/components/ui/Sensitive"
import { BenchmarkSelector } from "@/components/benchmark/BenchmarkSelector"
import { BenchmarkSummary } from "@/components/benchmark/BenchmarkSummary"
import { ReturnsTooltip } from "@/components/benchmark/ReturnsTooltip"
import { BetaNotice } from "@/components/BetaNotice"
import { GainsWarningsNotice } from "@/components/GainsWarningsNotice"
import { useI18n } from "@/i18n"
import { useAppContext } from "@/context/AppContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import {
  formatCompactCurrency,
  formatCurrency,
  formatDate,
  formatPercentTick,
} from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { useCoverScreen } from "@/context/LayoutScrollContext"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useBenchmarkHistory } from "@/hooks/useBenchmarkHistory"
import { useBenchmarkPreference } from "@/hooks/useBenchmarkPreference"
import { useInvestmentReturnsTimeline } from "@/hooks/useInvestmentReturnsTimeline"
import {
  ASSET_TYPE_TO_COLOR_MAP,
  getIconForAssetType,
} from "@/utils/dashboardUtils"
import { getNetworthTimeline } from "@/services/api"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { DataDisplayMode } from "@/types"
import type { NetworthTimelinePoint } from "@/types/networthTimeline"
import type { ComparisonWindow, ReturnsChartRow } from "@/types/benchmark"
import { ProductType, type EntitiesPosition } from "@/types/position"
import {
  buildBenchmarkComparison,
  buildPortfolioReturns,
  getDelayedStartDate,
  getEarlyEnd,
  getUnobservedSince,
  hasIndexValues,
  isBenchmarkCurrency,
} from "@/utils/benchmarkComparison"

type RangeKey = "ALL" | "1Y" | "6M" | "3M" | "1M" | "1W"

type TimelineView = "networth" | "returns"

const TIMELINE_VIEWS: TimelineView[] = ["networth", "returns"]

const RETURNS_PRODUCT_TYPES = [ProductType.STOCK_ETF, ProductType.FUND]

function hasProductEntries(
  positionsData: EntitiesPosition | null,
  productTypes: ProductType[],
): boolean {
  if (!positionsData?.positions) return false
  return Object.values(positionsData.positions)
    .flat()
    .some(position =>
      productTypes.some(productType => {
        const product = position.products[productType] as
          { entries?: unknown[] } | undefined
        return (product?.entries?.length ?? 0) > 0
      }),
    )
}

// Identifies the stock and fund positions the returns history is built from,
// so refreshing an unrelated entity (e.g. crypto) keeps the cached history.
function returnsSourceSignature(
  positionsData: EntitiesPosition | null,
): string {
  if (!positionsData?.positions) return ""
  const parts: string[] = []
  for (const entityId of Object.keys(positionsData.positions).sort()) {
    for (const position of positionsData.positions[entityId]) {
      const counts = RETURNS_PRODUCT_TYPES.map(productType => {
        const product = position.products[productType] as
          { entries?: unknown[] } | undefined
        return product?.entries?.length ?? 0
      })
      if (counts.every(count => count === 0)) continue
      parts.push([entityId, position.id, position.date, ...counts].join(":"))
    }
  }
  return parts.join("|")
}

const RANGE_KEYS: RangeKey[] = ["ALL", "1Y", "6M", "3M", "1M", "1W"]

const TYPE_ORDER = [
  "ACCOUNT",
  "DEPOSIT",
  "FUND",
  "STOCK_ETF",
  "CRYPTO",
  "COMMODITY",
  "FACTORING",
  "REAL_ESTATE_CF",
  "ALTERNATIVE",
  "CROWDLENDING",
  "DERIVATIVE",
  "REAL_ESTATE",
  "REAL_ESTATE_RESIDENCE",
  "CARD",
  "CREDIT",
  "LOAN",
]

const FALLBACK_COLORS = [
  "#6366f1",
  "#0ea5e9",
  "#22c55e",
  "#a855f7",
  "#f43f5e",
  "#64748b",
]

function colorForType(type: string, index: number): string {
  const sharedKey = type === "ACCOUNT" ? "CASH" : type
  return (
    ASSET_TYPE_TO_COLOR_MAP[sharedKey] ??
    FALLBACK_COLORS[index % FALLBACK_COLORS.length]
  )
}

function orderTypes(types: string[]): string[] {
  return [...types].sort((a, b) => {
    const ia = TYPE_ORDER.indexOf(a)
    const ib = TYPE_ORDER.indexOf(b)
    return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib)
  })
}

function seededShuffle<T>(items: T[], seed: number): T[] {
  const result = [...items]
  let state = (seed + result.length * 2654435761) & 0x7fffffff
  const next = () => {
    state = (state * 1103515245 + 12345) & 0x7fffffff
    return state / 0x7fffffff
  }
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(next() * (i + 1))
    ;[result[i], result[j]] = [result[j], result[i]]
  }
  return result
}

function niceGridTicks(max: number, target: number, min = 0): number[] {
  const range = max - min
  if (!(range > 0)) return []
  const rawStep = range / target
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)))
  const norm = rawStep / mag
  let step: number
  if (norm <= 1) step = 1
  else if (norm <= 2) step = 2
  else if (norm <= 2.5) step = 2.5
  else if (norm <= 5) step = 5
  else step = 10
  step *= mag
  const ticks: number[] = []
  const start = Math.ceil(min / step) * step
  for (let v = start; v < max; v += step) ticks.push(v)
  return ticks
}

function rangeCutoff(range: RangeKey): string | null {
  if (range === "ALL") return null
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  switch (range) {
    case "1Y":
      d.setFullYear(d.getFullYear() - 1)
      break
    case "6M":
      d.setMonth(d.getMonth() - 6)
      break
    case "3M":
      d.setMonth(d.getMonth() - 3)
      break
    case "1M":
      d.setMonth(d.getMonth() - 1)
      break
    case "1W":
      d.setDate(d.getDate() - 7)
      break
  }
  return d.toISOString().split("T")[0]
}

const PREFS_KEY = "finanze.networth-timeline-opts"

function readPrefs(): {
  chartType: "stacked" | "lines"
  showTotal: boolean
  fitYAxis?: boolean
  hiddenTypes: string[]
  view?: TimelineView
} | null {
  try {
    const raw = localStorage.getItem(PREFS_KEY)
    if (!raw) return null
    return JSON.parse(raw)
  } catch {
    return null
  }
}

const INITIAL_RANGE: RangeKey = "1Y"

// Lower bound of the data a given selection needs. `null` means "from the very
// beginning" (e.g. the ALL range, or a custom range with only an upper bound).
function neededCutoff(
  range: RangeKey,
  customFrom: string,
  customTo: string,
): string | null {
  if (customFrom) return customFrom
  if (customTo) return null
  return rangeCutoff(range)
}

let hasLoadedTimelineThisSession = false

interface NetWorthTimelineCardProps {
  todayPoint?: NetworthTimelinePoint | null
  forecastPoint?: NetworthTimelinePoint | null
  defaultHiddenTypes?: string[]
}

export default function NetWorthTimelineCard({
  todayPoint,
  forecastPoint,
  defaultHiddenTypes,
}: NetWorthTimelineCardProps) {
  const { t, locale } = useI18n()
  const { settings } = useAppContext()
  const { positionsData } = useFinancialData()
  const { mode } = useDataDisplayMode()
  const isPrivate = mode === DataDisplayMode.PRIVATE
  const defaultCurrency = settings.general.defaultCurrency

  const [backendPoints, setBackendPoints] = useState<NetworthTimelinePoint[]>(
    [],
  )
  const [currency, setCurrency] = useState<string>(defaultCurrency)
  const [loading, setLoading] = useState(!hasLoadedTimelineThisSession)
  const [rangeLoading, setRangeLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [range, setRange] = useState<RangeKey>(INITIAL_RANGE)
  const [customFrom, setCustomFrom] = useState<string>("")
  const [customTo, setCustomTo] = useState<string>("")
  // Lower bound currently loaded into `backendPoints`. `null` means everything
  // (down to the very first point) is loaded, so no further fetch is needed.
  const [coveredFrom, setCoveredFrom] = useState<string | null>(
    rangeCutoff(INITIAL_RANGE),
  )
  const [chartType, setChartType] = useState<"stacked" | "lines">(
    () => readPrefs()?.chartType ?? "stacked",
  )
  const [showTotal, setShowTotal] = useState(
    () => readPrefs()?.showTotal ?? true,
  )
  const [fitYAxis, setFitYAxis] = useState(() => readPrefs()?.fitYAxis ?? false)
  const [dragStart, setDragStart] = useState<string | null>(null)
  const [dragEnd, setDragEnd] = useState<string | null>(null)
  const [hiddenTypes, setHiddenTypes] = useState<Set<string>>(
    () => new Set(readPrefs()?.hiddenTypes ?? defaultHiddenTypes ?? []),
  )
  const [expanded, setExpanded] = useState(false)
  const [view, setView] = useState<TimelineView>(
    () => readPrefs()?.view ?? "networth",
  )

  useEffect(() => {
    try {
      localStorage.setItem(
        PREFS_KEY,
        JSON.stringify({
          chartType,
          showTotal,
          fitYAxis,
          hiddenTypes: [...hiddenTypes],
          view,
        }),
      )
    } catch (e) {
      void e
    }
  }, [chartType, showTotal, fitYAxis, hiddenTypes, view])

  useModalBackHandler(expanded, () => setExpanded(false))
  useCoverScreen(expanded)

  const loadedRef = useRef(false)
  const fetchSeqRef = useRef(0)
  // read by the first load, which may start long after the selection changed
  // (e.g. a range picked in the returns view before switching to net worth)
  const neededCutoffRef = useRef(neededCutoff(range, customFrom, customTo))
  neededCutoffRef.current = neededCutoff(range, customFrom, customTo)

  // Forecast mode replaces the whole series with just the present point and the
  // projected one, so the user reads the relative change between the two.
  const isForecast = !!forecastPoint

  const canShowReturns = useMemo(
    () =>
      !isForecast && hasProductEntries(positionsData, RETURNS_PRODUCT_TYPES),
    [isForecast, positionsData],
  )
  const isReturnsView = canShowReturns && view === "returns"
  // the net worth history is only requested once its view has been shown
  const [networthRequested, setNetworthRequested] = useState(
    () => !isReturnsView,
  )

  useEffect(() => {
    if (!isReturnsView) setNetworthRequested(true)
  }, [isReturnsView])

  useEffect(() => {
    if (!networthRequested || loadedRef.current) return
    loadedRef.current = true
    let cancelled = false

    const apply = (points: NetworthTimelinePoint[], cur: string) => {
      if (cancelled) return
      setBackendPoints(points)
      setCurrency(cur || defaultCurrency)
    }

    const initialCutoff = neededCutoffRef.current

    const load = async () => {
      try {
        const fast = await getNetworthTimeline({
          base_currency: defaultCurrency,
          no_calculation: true,
          from_date: initialCutoff ?? undefined,
        })
        apply(fast.points, fast.currency)
      } catch {
        // ignore, the full load below will surface errors
      } finally {
        if (!cancelled) setLoading(false)
      }

      try {
        const full = await getNetworthTimeline({
          base_currency: defaultCurrency,
          from_date: initialCutoff ?? undefined,
        })
        apply(full.points, full.currency)
        if (!cancelled) setCoveredFrom(initialCutoff)
        hasLoadedTimelineThisSession = true
      } catch (err) {
        console.error("Error loading net worth timeline:", err)
        if (!cancelled && !hasLoadedTimelineThisSession) {
          setError(t.common.unexpectedError)
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    load()
    return () => {
      cancelled = true
    }
  }, [defaultCurrency, t, networthRequested])

  // Widen the loaded window on demand when the user selects a range/custom range
  // that needs older data than what is currently cached. Narrower selections are
  // served from memory; we only ever fetch (and cache) a wider window.
  useEffect(() => {
    if (!loadedRef.current || isReturnsView) return
    if (coveredFrom === null) return // everything is already loaded

    const needed = neededCutoff(range, customFrom, customTo)
    const needsWider = needed === null || needed < coveredFrom
    if (!needsWider) return

    let cancelled = false
    const seq = ++fetchSeqRef.current
    setRangeLoading(true)

    const widen = async () => {
      try {
        const res = await getNetworthTimeline({
          base_currency: defaultCurrency,
          no_calculation: true,
          from_date: needed ?? undefined,
        })
        if (cancelled || seq !== fetchSeqRef.current) return
        setBackendPoints(res.points)
        setCurrency(res.currency || defaultCurrency)
        setCoveredFrom(needed)
      } catch (err) {
        console.error("Error widening net worth timeline:", err)
      } finally {
        if (!cancelled && seq === fetchSeqRef.current) setRangeLoading(false)
      }
    }

    widen()
    return () => {
      cancelled = true
    }
  }, [range, customFrom, customTo, coveredFrom, defaultCurrency, isReturnsView])

  const allPoints = useMemo(() => {
    if (isForecast) {
      return todayPoint ? [todayPoint, forecastPoint!] : [forecastPoint!]
    }
    if (!todayPoint) return backendPoints
    if (
      backendPoints.length &&
      backendPoints[backendPoints.length - 1].date >= todayPoint.date
    ) {
      return backendPoints
    }
    return [...backendPoints, todayPoint]
  }, [backendPoints, todayPoint, forecastPoint, isForecast])

  const allTypes = useMemo(() => {
    const present = new Set<string>()
    for (const point of allPoints) {
      for (const key of Object.keys(point.breakdown)) {
        present.add(key)
      }
    }
    return orderTypes([...present])
  }, [allPoints])

  const visibleTypes = useMemo(
    () => allTypes.filter(type => !hiddenTypes.has(type)),
    [allTypes, hiddenTypes],
  )

  const privateColorMap = useMemo(() => {
    if (!isPrivate) return null
    const palette = allTypes.map((type, index) => colorForType(type, index))
    const shuffled = seededShuffle(palette, allTypes.length + 11)
    const map: Record<string, string> = {}
    allTypes.forEach((type, index) => {
      map[type] = shuffled[index]
    })
    return map
  }, [isPrivate, allTypes])

  const colorOf = useCallback(
    (type: string, index: number) =>
      privateColorMap?.[type] ?? colorForType(type, index),
    [privateColorMap],
  )

  const displayTypes = useMemo(
    () =>
      isPrivate
        ? seededShuffle(visibleTypes, visibleTypes.length + 5)
        : visibleTypes,
    [isPrivate, visibleTypes],
  )

  const filteredPoints = useMemo(() => {
    if (isForecast) return allPoints
    if (customFrom || customTo) {
      return allPoints.filter(
        p =>
          (!customFrom || p.date >= customFrom) &&
          (!customTo || p.date <= customTo),
      )
    }
    const cutoff = rangeCutoff(range)
    if (!cutoff) return allPoints
    return allPoints.filter(p => p.date >= cutoff)
  }, [allPoints, range, customFrom, customTo, isForecast])

  const returnsSource = useMemo(
    () => returnsSourceSignature(positionsData),
    [positionsData],
  )
  const returnsState = useInvestmentReturnsTimeline(
    isReturnsView,
    defaultCurrency,
    returnsSource,
  )
  const returnsTimeline = returnsState.timeline
  const returnsCurrency = returnsTimeline?.currency || defaultCurrency
  const [benchmarkPreference, setBenchmarkPreference] = useBenchmarkPreference()
  const canCompare = isBenchmarkCurrency(defaultCurrency)
  const benchmarkId = isReturnsView && canCompare ? benchmarkPreference : null
  // an index-less history cannot be compared, so it does not need a benchmark
  const returnsCanCompare =
    returnsTimeline === null || hasIndexValues(returnsTimeline.points)
  // the full benchmark history is requested once and sliced per window
  const benchmarkState = useBenchmarkHistory(
    returnsCanCompare ? benchmarkId : null,
    defaultCurrency,
  )

  const returnsWindow = useMemo<ComparisonWindow>(() => {
    if (customFrom || customTo) {
      return { from: customFrom || undefined, to: customTo || undefined }
    }
    return { from: rangeCutoff(range) ?? undefined }
  }, [range, customFrom, customTo])

  const portfolioReturns = useMemo(
    () =>
      isReturnsView && returnsTimeline
        ? buildPortfolioReturns(returnsTimeline.points, returnsWindow)
        : null,
    [isReturnsView, returnsTimeline, returnsWindow],
  )

  const comparison = useMemo(
    () =>
      portfolioReturns && returnsTimeline && benchmarkState.data
        ? buildBenchmarkComparison(
            returnsTimeline.points,
            benchmarkState.data.points,
            returnsWindow,
            returnsTimeline.observed_until,
          )
        : null,
    [portfolioReturns, returnsTimeline, benchmarkState.data, returnsWindow],
  )

  const returnRows: ReturnsChartRow[] =
    comparison?.rows ?? portfolioReturns?.rows ?? []
  const comparedBenchmark = comparison ? benchmarkId : null

  const stackedFit = fitYAxis && chartType === "stacked"

  const typeBaselines = useMemo(() => {
    const base: Record<string, number> = {}
    if (!stackedFit) return base
    for (const type of visibleTypes) {
      let m = Infinity
      for (const point of filteredPoints) {
        const v = point.breakdown[type] ?? 0
        if (v < m) m = v
      }
      base[type] = m === Infinity ? 0 : m
    }
    return base
  }, [stackedFit, filteredPoints, visibleTypes])

  const plotOffset = useMemo(
    () => Object.values(typeBaselines).reduce((acc, v) => acc + v, 0),
    [typeBaselines],
  )

  const chartData = useMemo(() => {
    return filteredPoints.map(point => {
      const row: Record<string, number | string> = { date: point.date }
      let total = 0
      for (const type of visibleTypes) {
        const value = point.breakdown[type] ?? 0
        row[type] = value
        row[`__p_${type}`] = value - (typeBaselines[type] ?? 0)
        total += value
      }
      row.__total = total
      row.__p_total = total - plotOffset
      return row
    })
  }, [filteredPoints, visibleTypes, typeBaselines, plotOffset])

  const toggleType = useCallback((type: string) => {
    setHiddenTypes(prev => {
      const next = new Set(prev)
      if (next.has(type)) {
        next.delete(type)
      } else {
        next.add(type)
      }
      return next
    })
  }, [])

  const selectRange = useCallback((next: RangeKey) => {
    setRange(next)
    setCustomFrom("")
    setCustomTo("")
  }, [])

  const handleDragStart = useCallback((e: { activeLabel?: string } | null) => {
    if (e?.activeLabel) {
      setDragStart(e.activeLabel)
      setDragEnd(e.activeLabel)
    }
  }, [])

  const handleDragMove = useCallback(
    (e: { activeLabel?: string } | null) => {
      if (dragStart && e?.activeLabel) {
        setDragEnd(e.activeLabel)
      }
    },
    [dragStart],
  )

  const handleDragEnd = useCallback(() => {
    if (dragStart && dragEnd && dragStart !== dragEnd) {
      const [from, to] = [dragStart, dragEnd].sort()
      setCustomFrom(from)
      setCustomTo(to)
    }
    setDragStart(null)
    setDragEnd(null)
  }, [dragStart, dragEnd])

  const typeLabel = useCallback(
    (type: string) => {
      const labels = (t.enums?.productType ?? {}) as Record<string, string>
      return labels[type] ?? type
    },
    [t],
  )

  const formatYAxis = useCallback(
    (value: number) =>
      isPrivate ? "" : formatCompactCurrency(value, locale, currency),
    [locale, currency, isPrivate],
  )

  const maxTotal = useMemo(() => {
    let m = 0
    for (const row of chartData) {
      const v = typeof row.__total === "number" ? row.__total : 0
      if (v > m) m = v
    }
    return m
  }, [chartData])

  const minTotal = useMemo(() => {
    let m = Infinity
    for (const row of chartData) {
      const v = typeof row.__total === "number" ? row.__total : Infinity
      if (v < m) m = v
    }
    return m === Infinity ? 0 : m
  }, [chartData])

  const linesFit = fitYAxis && chartType === "lines"

  const yAxisMax = useMemo(() => {
    if (chartType !== "lines" || (showTotal && !linesFit)) return maxTotal
    let m = showTotal ? maxTotal : 0
    for (const row of chartData) {
      for (const type of visibleTypes) {
        const v = typeof row[type] === "number" ? (row[type] as number) : 0
        if (v > m) m = v
      }
    }
    return m
  }, [chartType, showTotal, linesFit, chartData, visibleTypes, maxTotal])

  const yAxisMin = useMemo(() => {
    if (chartType !== "lines" || (showTotal && !linesFit)) return minTotal
    let m = showTotal ? minTotal : Infinity
    for (const row of chartData) {
      for (const type of visibleTypes) {
        const v =
          typeof row[type] === "number" ? (row[type] as number) : Infinity
        if (v < m) m = v
      }
    }
    return m === Infinity ? 0 : m
  }, [chartType, showTotal, linesFit, chartData, visibleTypes, minTotal])

  const yAxisLower = useMemo(() => {
    if (stackedFit) return plotOffset
    if (fitYAxis) return yAxisMin
    if (chartType === "stacked") return 0
    return Math.max(0, yAxisMin - (yAxisMax - yAxisMin) * 0.1)
  }, [stackedFit, plotOffset, fitYAxis, chartType, yAxisMin, yAxisMax])

  const yAxisDomain = useMemo(() => {
    if (stackedFit) {
      const plotMax = maxTotal - plotOffset
      return [0, plotMax > 0 ? plotMax * 1.1 : 1] as [number, number]
    }
    if (fitYAxis) {
      const range = yAxisMax - yAxisMin
      const pad = range * 0.1 || Math.abs(yAxisMax) * 0.05
      return [yAxisMin, yAxisMax + pad] as [number, number]
    }
    if (chartType === "stacked") {
      return [0, (dataMax: number) => dataMax * 1.1] as [
        number,
        (v: number) => number,
      ]
    }
    const range = yAxisMax - yAxisMin
    const pad = range * 0.1 || yAxisMax * 0.05
    return [Math.max(0, yAxisMin - pad), yAxisMax + pad] as [number, number]
  }, [
    stackedFit,
    maxTotal,
    plotOffset,
    fitYAxis,
    chartType,
    yAxisMin,
    yAxisMax,
  ])

  const makeGridLabel = (text: string) => {
    const GridLabel = (props: {
      viewBox?: { x?: number; y?: number; width?: number }
    }) => {
      const x = (props.viewBox?.x ?? 0) + 6
      const y = (props.viewBox?.y ?? 0) - 3
      return (
        <text
          x={x}
          y={y}
          textAnchor="start"
          fontSize={9}
          className="fill-muted-foreground"
          opacity={0.55}
        >
          {text}
        </text>
      )
    }
    GridLabel.displayName = "GridLabel"
    return GridLabel
  }

  const formatAxisDate = useCallback(
    (value: string) => {
      const date = new Date(value)
      if (Number.isNaN(date.getTime())) return value
      const sameYear = date.getFullYear() === new Date().getFullYear()
      return formatDate(date, locale, {
        month: "short",
        day: "numeric",
        ...(sameYear ? {} : { year: "2-digit" }),
      })
    },
    [locale],
  )

  const hasData = allPoints.length > 0
  const isHistoryBuilding =
    !isForecast && allPoints.length > 0 && allPoints.length <= 2

  const renderChart = (height: number | string, isExpanded: boolean) => {
    const gridTicks = niceGridTicks(yAxisMax, isExpanded ? 7 : 4, yAxisLower)
    return (
      <div className="relative" style={{ height }}>
        {rangeLoading && (
          <div className="absolute right-2 top-2 z-10">
            <LoadingSpinner size="sm" />
          </div>
        )}
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={chartData}
            margin={{ top: 10, right: 0, left: 0, bottom: 0 }}
            onMouseDown={handleDragStart}
            onMouseMove={handleDragMove}
            onMouseUp={handleDragEnd}
            onMouseLeave={handleDragEnd}
            style={{ cursor: dragStart ? "col-resize" : "crosshair" }}
          >
            {chartType === "stacked" && (
              <defs>
                {displayTypes.map((type, index) => {
                  const c = colorOf(type, index)
                  return (
                    <linearGradient
                      id={`nwt-grad-${index}`}
                      key={`${type}-${index}`}
                      x1="0"
                      y1="0"
                      x2="0"
                      y2="1"
                    >
                      <stop offset="0%" stopColor={c} stopOpacity={0.5} />
                      <stop offset="100%" stopColor={c} stopOpacity={0.3} />
                    </linearGradient>
                  )
                })}
              </defs>
            )}
            {isExpanded && (
              <CartesianGrid
                horizontal={false}
                vertical
                strokeDasharray="3 3"
                stroke="hsl(var(--foreground))"
                strokeOpacity={0.12}
              />
            )}
            {gridTicks.map(tick => (
              <ReferenceLine
                key={tick}
                y={tick - plotOffset}
                stroke="hsl(var(--foreground))"
                strokeOpacity={0.07}
                label={
                  isPrivate
                    ? undefined
                    : makeGridLabel(
                        formatCompactCurrency(tick, locale, currency),
                      )
                }
              />
            ))}
            <XAxis
              dataKey="date"
              height={28}
              tick={{ fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: "hsl(var(--border))", strokeWidth: 1 }}
              tickMargin={8}
              minTickGap={isExpanded ? 24 : 64}
              tickFormatter={formatAxisDate}
            />
            <YAxis
              mirror
              width={0}
              domain={yAxisDomain}
              allowDataOverflow={linesFit}
              tick={false}
              tickLine={false}
              axisLine={false}
              tickFormatter={formatYAxis}
            />
            <Tooltip
              cursor={!dragStart}
              content={({ active, payload, label }) => {
                if (dragStart) return null
                if (!active || !payload || payload.length === 0) return null
                const row = payload[0].payload as Record<string, number>
                return (
                  <div className="rounded-md border bg-background px-3 py-2 text-xs shadow-md">
                    <p className="font-semibold mb-1">
                      {formatDate(String(label), locale)}
                    </p>
                    <p className="mb-1 flex items-center justify-between gap-4">
                      <span className="text-muted-foreground">
                        {t.netWorthTimeline.showTotal}
                      </span>
                      <Sensitive className="font-bold text-foreground">
                        {formatCurrency(row.__total ?? 0, locale, currency)}
                      </Sensitive>
                    </p>
                    {displayTypes.map(type => (
                      <p
                        key={type}
                        className="flex items-center justify-between gap-4"
                      >
                        <span className="flex items-center gap-1.5">
                          <span
                            className="inline-block h-2 w-2 rounded-full"
                            style={{ backgroundColor: colorOf(type, 0) }}
                          />
                          {typeLabel(type)}
                        </span>
                        <Sensitive>
                          {formatCurrency(row[type] ?? 0, locale, currency)}
                        </Sensitive>
                      </p>
                    ))}
                  </div>
                )
              }}
            />
            {chartType === "stacked"
              ? displayTypes.map((type, index) => (
                  <Area
                    key={type}
                    type="monotone"
                    dataKey={`__p_${type}`}
                    name={typeLabel(type)}
                    stackId="networth"
                    stroke="none"
                    fill={`url(#nwt-grad-${index})`}
                    fillOpacity={1}
                    connectNulls
                    isAnimationActive={false}
                  />
                ))
              : displayTypes.map((type, index) => (
                  <Line
                    key={type}
                    type="monotone"
                    dataKey={type}
                    name={typeLabel(type)}
                    stroke={colorOf(type, index)}
                    strokeWidth={1.5}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                ))}
            <Line
              type="monotone"
              dataKey="__p_total"
              name={t.netWorthTimeline.showTotal}
              stroke="hsl(var(--primary))"
              strokeWidth={2}
              dot={false}
              hide={!showTotal}
              isAnimationActive={false}
            />
            {dragStart && dragEnd && dragStart !== dragEnd && (
              <ReferenceArea
                x1={dragStart}
                x2={dragEnd}
                fill="hsl(var(--primary))"
                fillOpacity={0.12}
                stroke="hsl(var(--primary))"
                strokeOpacity={0.4}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderReturnsChart = (height: number | string, isExpanded: boolean) => {
    let minValue = 0
    let maxValue = 0
    for (const row of returnRows) {
      minValue = Math.min(minValue, row.portfolioPct, row.benchmarkPct ?? 0)
      maxValue = Math.max(maxValue, row.portfolioPct, row.benchmarkPct ?? 0)
    }
    const padding = (maxValue - minValue) * 0.1 || 0.01
    const domain: [number, number] = [minValue - padding, maxValue + padding]
    const gridTicks = niceGridTicks(
      domain[1],
      isExpanded ? 7 : 4,
      domain[0],
    ).filter(tick => Math.abs(tick) > 1e-9)

    return (
      <div
        className="relative"
        style={{ height }}
        data-testid="networth-returns-chart"
      >
        {returnsState.isLoading && (
          <div className="absolute right-2 top-2 z-10">
            <LoadingSpinner size="sm" />
          </div>
        )}
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={returnRows}
            margin={{ top: 10, right: 0, left: 0, bottom: 0 }}
            onMouseDown={handleDragStart}
            onMouseMove={handleDragMove}
            onMouseUp={handleDragEnd}
            onMouseLeave={handleDragEnd}
            style={{ cursor: dragStart ? "col-resize" : "crosshair" }}
          >
            {isExpanded && (
              <CartesianGrid
                horizontal={false}
                vertical
                strokeDasharray="3 3"
                stroke="hsl(var(--foreground))"
                strokeOpacity={0.12}
              />
            )}
            {gridTicks.map(tick => (
              <ReferenceLine
                key={tick}
                y={tick}
                stroke="hsl(var(--foreground))"
                strokeOpacity={0.07}
                label={makeGridLabel(formatPercentTick(tick, locale))}
              />
            ))}
            <ReferenceLine
              y={0}
              stroke="hsl(var(--muted-foreground))"
              strokeOpacity={0.45}
              label={makeGridLabel(formatPercentTick(0, locale))}
            />
            <XAxis
              dataKey="date"
              height={28}
              tick={{ fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: "hsl(var(--border))", strokeWidth: 1 }}
              tickMargin={8}
              minTickGap={isExpanded ? 24 : 64}
              tickFormatter={formatAxisDate}
            />
            <YAxis
              mirror
              width={0}
              domain={domain}
              tick={false}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              cursor={!dragStart}
              content={({ active, payload, label }) => {
                if (dragStart) return null
                if (!active || !payload || payload.length === 0) return null
                return (
                  <ReturnsTooltip
                    date={String(label)}
                    row={payload[0].payload as ReturnsChartRow}
                    benchmarkId={comparedBenchmark}
                    currency={returnsCurrency}
                  />
                )
              }}
            />
            <Line
              type="monotone"
              dataKey="portfolioPct"
              name={t.benchmarks.yourInvestments}
              stroke="hsl(var(--chart-1))"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
            {comparedBenchmark && (
              <Line
                type="monotone"
                dataKey="benchmarkPct"
                name={t.benchmarks.names[comparedBenchmark]}
                stroke="hsl(var(--chart-3))"
                strokeWidth={2}
                strokeDasharray="5 4"
                dot={false}
                isAnimationActive={false}
              />
            )}
            {dragStart && dragEnd && dragStart !== dragEnd && (
              <ReferenceArea
                x1={dragStart}
                x2={dragEnd}
                fill="hsl(var(--primary))"
                fillOpacity={0.12}
                stroke="hsl(var(--primary))"
                strokeOpacity={0.4}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    )
  }

  const renderTitle = (isExpanded: boolean) => {
    if (!canShowReturns) {
      const Title = isExpanded ? "h2" : CardTitle
      return (
        <Title
          className={cn(
            "font-bold flex items-center shrink-0",
            isExpanded ? "text-xl" : "text-lg",
          )}
        >
          <LineChartIcon className="h-5 w-5 mr-2 text-primary" />
          {t.netWorthTimeline.title}
        </Title>
      )
    }
    return (
      <div className="flex min-w-0 items-center gap-2">
        <div
          className="inline-flex min-w-0 items-center gap-3"
          role="tablist"
          aria-label={t.netWorthTimeline.view}
          data-testid="networth-view-toggle"
        >
          <LineChartIcon className="h-5 w-5 shrink-0 text-primary" />
          {TIMELINE_VIEWS.map(kind => {
            const active = (isReturnsView ? "returns" : "networth") === kind
            return (
              <button
                key={kind}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setView(kind)}
                data-testid={`networth-view-${kind}`}
                className={cn(
                  "font-medium transition-colors",
                  isExpanded ? "text-lg" : "text-base",
                  active
                    ? "text-foreground font-extrabold"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {t.netWorthTimeline.views[kind]}
              </button>
            )
          })}
        </div>
        {isReturnsView && (
          <>
            <BetaNotice
              message={t.netWorthTimeline.returns.betaNotice}
              contentClassName="z-[18050]"
              testId="networth-returns-beta"
            />
            <GainsWarningsNotice
              warnings={returnsTimeline?.warnings ?? []}
              contentClassName="z-[18050]"
            />
          </>
        )}
      </div>
    )
  }

  const renderReturnsSummary = () => {
    if (!isReturnsView || !portfolioReturns) return null
    return (
      <div data-testid="networth-returns-summary">
        <BenchmarkSummary
          benchmarkId={benchmarkId}
          benchmark={benchmarkState}
          comparison={comparison}
          portfolioReturn={
            comparison?.summary.portfolioReturn ??
            portfolioReturns.summary.portfolioReturn
          }
          currency={returnsCurrency}
          delayedStartDate={getDelayedStartDate(
            comparison,
            portfolioReturns.startDate,
          )}
          earlyEnd={getEarlyEnd(comparison, portfolioReturns.summary.endDate)}
          unobservedSince={getUnobservedSince(
            returnsTimeline?.points,
            returnsWindow,
            returnsTimeline?.observed_until,
          )}
          fxWarning={returnsTimeline?.warnings?.includes("FX_AT_CURRENT_RATES")}
          about={{
            title: t.netWorthTimeline.returns.aboutTitle,
            content: (
              <ul className="space-y-1.5" data-testid="networth-returns-scope">
                <li>{t.netWorthTimeline.returns.scope}</li>
                <li>{t.netWorthTimeline.returns.flows}</li>
                <li>{t.netWorthTimeline.returns.excluded}</li>
              </ul>
            ),
          }}
          showWhatIf
          contentClassName="z-[18050]"
        />
      </div>
    )
  }

  const renderReturnsBody = (chartHeight: number, isExpanded: boolean) => {
    if (!returnsTimeline && returnsState.hasError) {
      return (
        <div
          className="flex h-[260px] flex-col items-center justify-center gap-3 text-center text-sm text-muted-foreground"
          data-testid="networth-returns-error"
        >
          <p>{t.netWorthTimeline.returns.error}</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={returnsState.retry}
          >
            {t.netWorthTimeline.returns.retry}
          </Button>
        </div>
      )
    }
    if (!returnsTimeline) {
      return (
        <div
          className="flex h-[260px] items-center justify-center gap-3 text-sm text-muted-foreground"
          data-testid="networth-returns-loading"
        >
          <LoadingSpinner size="sm" />
          {t.netWorthTimeline.returns.loading}
        </div>
      )
    }
    if (returnRows.length === 0) {
      return (
        <div className="flex h-[260px] flex-col items-center justify-center text-center text-sm text-muted-foreground">
          <LineChartIcon className="mb-3 h-10 w-10 opacity-50" />
          <p>{t.netWorthTimeline.returns.noData}</p>
        </div>
      )
    }
    return renderReturnsChart(chartHeight, isExpanded)
  }

  const renderRangeButtons = () => (
    <div className="inline-flex h-7 items-center overflow-hidden rounded-md border border-input">
      {RANGE_KEYS.map((key, index) => {
        const active = !customFrom && !customTo && range === key
        return (
          <button
            key={key}
            type="button"
            onClick={() => selectRange(key)}
            aria-pressed={active}
            className={cn(
              "h-full px-2.5 text-xs font-medium transition-colors",
              index > 0 && "border-l border-input",
              active
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
            )}
          >
            {t.netWorthTimeline.ranges[key]}
          </button>
        )
      })}
    </div>
  )

  const renderDateRange = () => (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          variant={customFrom || customTo ? "default" : "outline"}
          size="sm"
          className="h-7 px-2 text-xs"
        >
          <CalendarDays className="h-3.5 w-3.5 sm:mr-1" />
          <span className="hidden sm:inline">
            {t.netWorthTimeline.dateRange}
          </span>
          {(customFrom || customTo) && (
            <span
              onClick={e => {
                e.stopPropagation()
                setCustomFrom("")
                setCustomTo("")
              }}
              className="ml-1.5 text-xs font-semibold opacity-80 hover:opacity-100 cursor-pointer"
              aria-label={t.netWorthTimeline.clear}
            >
              ×
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-72 z-[18050]" align="end">
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {t.netWorthTimeline.from}
            </label>
            <DatePicker
              value={customFrom}
              onChange={setCustomFrom}
              placeholder={t.netWorthTimeline.from}
              contentClassName="z-[18100]"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">
              {t.netWorthTimeline.to}
            </label>
            <DatePicker
              value={customTo}
              onChange={setCustomTo}
              placeholder={t.netWorthTimeline.to}
              contentClassName="z-[18100]"
            />
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="w-full text-xs"
            onClick={() => {
              setCustomFrom("")
              setCustomTo("")
            }}
          >
            {t.netWorthTimeline.clear}
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  )

  const renderTypeFilter = () => {
    if (allTypes.length === 0) return null
    const hiddenCount = allTypes.filter(type => hiddenTypes.has(type)).length
    const active = hiddenCount > 0
    return (
      <Popover>
        <PopoverTrigger asChild>
          <Button
            variant={active ? "default" : "outline"}
            size="sm"
            className="h-7 px-2 text-xs"
          >
            <SlidersHorizontal className="h-3.5 w-3.5 sm:mr-1" />
            <span className="hidden sm:inline">
              {t.netWorthTimeline.options}
            </span>
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-60 z-[18050] p-1" align="end">
          <div className="px-1 pt-1 space-y-1">
            <div className="inline-flex h-7 w-full overflow-hidden rounded-md border border-input">
              {(["stacked", "lines"] as const).map((kind, index) => (
                <button
                  key={kind}
                  type="button"
                  onClick={() => setChartType(kind)}
                  aria-pressed={chartType === kind}
                  className={cn(
                    "flex-1 text-xs font-medium transition-colors",
                    index > 0 && "border-l border-input",
                    chartType === kind
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  {t.netWorthTimeline[kind]}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setShowTotal(prev => !prev)}
              className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-xs hover:bg-accent hover:text-accent-foreground"
            >
              <span>{t.netWorthTimeline.showTotal}</span>
              {showTotal && <Check className="h-3.5 w-3.5 text-primary" />}
            </button>
            <button
              type="button"
              onClick={() => setFitYAxis(prev => !prev)}
              className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-xs hover:bg-accent hover:text-accent-foreground"
            >
              <span>{t.netWorthTimeline.fitYAxis}</span>
              {fitYAxis && <Check className="h-3.5 w-3.5 text-primary" />}
            </button>
          </div>
          <div className="my-1 border-t border-border" />
          <div className="flex items-center justify-between px-2 py-1">
            <button
              type="button"
              className="text-[11px] text-muted-foreground hover:text-foreground"
              onClick={() => setHiddenTypes(new Set())}
            >
              {t.netWorthTimeline.selectAll}
            </button>
            <button
              type="button"
              className="text-[11px] text-muted-foreground hover:text-foreground"
              onClick={() => setHiddenTypes(new Set(allTypes))}
            >
              {t.netWorthTimeline.clearAll}
            </button>
          </div>
          <div className="max-h-72 overflow-auto">
            {allTypes.map(type => {
              const hidden = hiddenTypes.has(type)
              return (
                <button
                  key={type}
                  type="button"
                  onClick={() => toggleType(type)}
                  className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-xs hover:bg-accent hover:text-accent-foreground"
                >
                  <span
                    className={`flex items-center gap-2 ${
                      hidden ? "opacity-40" : "opacity-100"
                    }`}
                  >
                    {getIconForAssetType(type, "h-4 w-4", colorOf(type, 0))}
                    {typeLabel(type)}
                  </span>
                  {!hidden && <Check className="h-3.5 w-3.5 text-primary" />}
                </button>
              )
            })}
          </div>
        </PopoverContent>
      </Popover>
    )
  }

  const renderBody = (chartHeight: number, isExpanded: boolean) => {
    if (isReturnsView) return renderReturnsBody(chartHeight, isExpanded)
    if (!isForecast && loading) {
      return (
        <div className="flex justify-center items-center h-[260px]">
          <LoadingSpinner size="md" />
        </div>
      )
    }
    if (!isForecast && error) {
      return (
        <div className="flex flex-col items-center justify-center h-[260px] text-center text-sm text-muted-foreground">
          <p>{error}</p>
        </div>
      )
    }
    if (!hasData) {
      return (
        <div className="flex flex-col items-center justify-center h-[260px] text-center text-sm text-muted-foreground">
          <LineChartIcon className="h-10 w-10 mb-3 opacity-50" />
          <p>{t.netWorthTimeline.noData}</p>
        </div>
      )
    }
    if (isHistoryBuilding) {
      return (
        <div className="flex flex-col items-center justify-center h-[260px] text-center text-sm text-muted-foreground">
          <LineChartIcon className="h-10 w-10 mb-3 opacity-50" />
          <p>{t.netWorthTimeline.buildingHistory}</p>
        </div>
      )
    }
    return renderChart(chartHeight, isExpanded)
  }

  const renderControls = () => (
    <div className="flex flex-wrap items-center gap-2 justify-end">
      {!isForecast && renderRangeButtons()}
      {isReturnsView
        ? canCompare && (
            <BenchmarkSelector
              value={benchmarkId}
              onChange={setBenchmarkPreference}
              variant="outline"
              contentClassName="z-[18050]"
            />
          )
        : renderTypeFilter()}
      {!isForecast && renderDateRange()}
    </div>
  )

  const isChartReady = isReturnsView
    ? returnRows.length > 0
    : !(loading || error || !hasData || isHistoryBuilding)

  return (
    <>
      <Card className="-mx-6 rounded-none border-0 bg-transparent shadow-none select-none">
        <div className="bg-card border-t border-b border-border">
          <CardHeader className="flex flex-col gap-3 pb-3">
            <div className="flex flex-row items-center justify-between gap-2">
              {renderTitle(false)}
              <div className="flex items-center gap-2">
                <div className="hidden lg:block">{renderControls()}</div>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 w-7 p-0 flex-shrink-0"
                  onClick={() => setExpanded(true)}
                  aria-label={t.netWorthTimeline.expand}
                >
                  <Maximize2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
            <div className="lg:hidden">{renderControls()}</div>
            {renderReturnsSummary()}
          </CardHeader>
          <CardContent className="p-0 overflow-visible">
            <div className="-mb-7">{renderBody(300, false)}</div>
          </CardContent>
        </div>
        <div className="h-7" aria-hidden="true" />
      </Card>

      {expanded &&
        createPortal(
          <div className="fixed inset-0 z-[18000] bg-background flex flex-col px-4 pb-4 md:px-6 md:pb-6 pt-[max(1rem,var(--safe-area-inset-top,0px))] md:pt-[max(1.5rem,var(--safe-area-inset-top,0px))] select-none">
            <div className="flex flex-row items-center justify-between gap-2 mb-4">
              {renderTitle(true)}
              <Button
                variant="ghost"
                size="sm"
                className="h-8 w-8 p-0"
                onClick={() => setExpanded(false)}
                aria-label={t.netWorthTimeline.collapse}
              >
                <Minimize2 className="h-4 w-4" />
              </Button>
            </div>
            <div className="mb-4">{renderControls()}</div>
            {isReturnsView && portfolioReturns && (
              <div className="mb-4">{renderReturnsSummary()}</div>
            )}
            <div className="flex-1 min-h-0 flex flex-col">
              {isChartReady ? (
                <div className="flex-1 min-h-0">
                  {isReturnsView
                    ? renderReturnsChart("100%", true)
                    : renderChart("100%", true)}
                </div>
              ) : (
                renderBody(400, true)
              )}
            </div>
            <button
              type="button"
              className="absolute top-4 right-4 hidden"
              onClick={() => setExpanded(false)}
            >
              <X className="h-4 w-4" />
            </button>
          </div>,
          document.body,
        )}
    </>
  )
}
