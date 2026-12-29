import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react"
import { createPortal } from "react-dom"
import {
  ChevronDown,
  Maximize2,
  Minimize2,
  SlidersHorizontal,
} from "lucide-react"

import {
  FinancingEvolution,
  type YearMetric,
} from "@/components/calculations/rental/FinancingEvolution"
import {
  chipClass,
  FinancingForm,
} from "@/components/calculations/rental/FinancingForm"
import { FinancingGrid } from "@/components/calculations/rental/FinancingGrid"
import { FinancingMap } from "@/components/calculations/rental/FinancingMap"
import {
  FinancingTable,
  type FinancingSort,
} from "@/components/calculations/rental/FinancingTable"
import {
  isWithinLimits,
  MAX_CHOSEN,
  METRICS,
  useFinancingFigures,
  type FinancingFigureKey,
  type FinancingRow,
  type Metric,
} from "@/components/calculations/rental/financings"
import { fade } from "@/components/calculations/rental/ScenarioComparison"
import { BackButtonClose } from "@/components/ui/BackButtonClose"
import { Button } from "@/components/ui/Button"
import { Collapse } from "@/components/ui/Collapse"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/Tabs"
import { TooltipProvider } from "@/components/ui/tooltip"
import { useCoverScreen } from "@/context/LayoutScrollContext"
import { useRentalAnalyses } from "@/hooks/useRentalAnalysis"
import { useI18n } from "@/i18n"
import { cn, getCurrencySymbol } from "@/lib/utils"
import type { FinancingMix } from "@/utils/rentalCalculation"
import {
  buildBuyerRequest,
  buildEvolutionRequest,
  buildFinancingsRequest,
  combineFinancings,
  currentFinancingKey,
  financingOptionsFrom,
  MAX_FINANCINGS,
  type BuyerInputs,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

type View = "grid" | "map" | "evolution" | "table"

/** The figures each view can show, and none when it already has them all. */
const VIEW_METRICS: Record<View, Metric[]> = {
  grid: ["cashflow", "irr", "profit", "coc", "debtRatio"],
  map: ["cashflow", "irr", "profit", "debtRatio"],
  evolution: ["cashflow", "irr", "profit", "coc"],
  table: [],
}
/** The more is borrowed the more they grow, whatever is left each month. */
const LEVERAGED: Metric[] = ["irr", "coc"]

// tables go from side to side of the card, and collapsing clips
const EDGES =
  "space-y-5 [&>:not(.overflow-x-auto)]:mx-4 sm:[&>:not(.overflow-x-auto)]:mx-5"

const mixFrom = (inputs: RentalScenarioInputs): FinancingMix => ({
  options: financingOptionsFrom(inputs),
  chosen: [
    currentFinancingKey(inputs),
    ...Array.from({ length: MAX_CHOSEN - 1 }, () => null),
  ],
})

interface FinancingCombinerProps {
  /** Its scenarios share the options and the chosen ones. */
  mixId: string
  /** Undefined until something of the usual ones is changed. */
  mix: FinancingMix | undefined
  onMixChange: (mix: FinancingMix) => void
  name: string
  inputs: RentalScenarioInputs
  buyer: BuyerInputs
  currency: string
  canOpen: boolean
  onOpen: (inputs: RentalScenarioInputs, name: string) => void
}

/** Every mix of mortgages, terms and other loans for the same property. */
export function FinancingCombiner({
  mixId,
  mix: changedMix,
  onMixChange,
  name,
  inputs,
  buyer,
  currency,
  canOpen,
  onOpen,
}: FinancingCombinerProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental.financings
  const contentId = useId()

  const [isOpen, setIsOpen] = useState(false)
  const [usualMixes, setUsualMixes] = useState<Record<string, FinancingMix>>({})
  const [selectedView, setSelectedView] = useState<View>("grid")
  const [selectedMetric, setSelectedMetric] = useState<Metric>("cashflow")
  const [sort, setSort] = useState<FinancingSort>()
  const [onlyWithinLimits, setOnlyWithinLimits] = useState(false)
  const [rows, setRows] = useState<FinancingRow[]>([])
  // what it takes in the page while it fills the screen, so nothing moves below
  const [inlineHeight, setInlineHeight] = useState<number | null>(null)
  const isFullScreen = inlineHeight !== null
  const contentRef = useRef<HTMLDivElement>(null)
  const expandRef = useRef<HTMLButtonElement>(null)

  if (isOpen && !changedMix && !usualMixes[mixId]) {
    setUsualMixes({ ...usualMixes, [mixId]: mixFrom(inputs) })
  }
  const mix = changedMix ?? usualMixes[mixId]
  const { options, chosen } = mix ?? { options: null, chosen: [] }
  const updateMix = (changes: Partial<FinancingMix>) =>
    onMixChange({ ...mix, ...changes })

  const combined = useMemo(
    () => (isOpen && options ? combineFinancings(inputs, options) : []),
    [isOpen, options, inputs],
  )
  const isTooMany = combined.length > MAX_FINANCINGS
  const request = useMemo(
    () =>
      combined.length > 0
        ? buildFinancingsRequest(combined, currency, buyer)
        : null,
    [combined, currency, buyer],
  )
  const { all } = useRentalAnalyses({ all: request })
  const financings = all?.isUpdating ? undefined : all?.analysis?.financings

  // the last figures stay with the options they belong to
  useEffect(() => {
    if (financings) {
      setRows(
        combined.flatMap((option, index) =>
          financings[index] ? [{ ...option, analysis: financings[index] }] : [],
        ),
      )
    }
  }, [financings, combined])

  const [withoutLoan, ...withLoans] = rows
  const hasSale = rows.some(row => row.analysis.projection)
  const views = (Object.keys(VIEW_METRICS) as View[]).filter(
    key => key !== "evolution" || hasSale,
  )
  const view = views.includes(selectedView) ? selectedView : "grid"

  const chosenRows = chosen.map(
    key => withLoans.find(row => row.key === key) ?? null,
  )
  const evolution = useRentalAnalyses(
    isOpen && view === "evolution"
      ? Object.fromEntries(
          [withoutLoan, ...chosenRows].flatMap(row =>
            row ? [[row.key, buildEvolutionRequest(row.inputs, currency)]] : [],
          ),
        )
      : {},
  )

  const figures = useFinancingFigures(rows)
  const figureOf = (metric: Metric) => {
    const keys: readonly FinancingFigureKey[] = METRICS[metric]
    return figures.find(figure => keys.includes(figure.key))
  }
  const metrics = VIEW_METRICS[view].filter(figureOf)
  const metric = metrics.includes(selectedMetric) ? selectedMetric : metrics[0]
  const figure = metric && figureOf(metric)

  // not by return: that puts first whatever borrows the most
  const sortedBy = figures.find(({ key }) => key === sort?.key)
  const order: FinancingSort = sortedBy
    ? sort!
    : { key: figureOf("cashflow")?.key ?? "cashflow", lowFirst: false }

  const hasLimits = rows.some(({ analysis }) => analysis.affordability)
  const isShown = (row: FinancingRow) =>
    !hasLimits || !onlyWithinLimits || isWithinLimits(row)
  const isAnyShown = withLoans.some(isShown)
  const sorted = withLoans.filter(isShown).sort((a, b) => {
    const { value } = figures.find(({ key }) => key === order.key)!
    const [first, second] = [a, b].map(row => value(row.analysis) ?? null)
    if (first === null || second === null) {
      return Number(first === null) - Number(second === null)
    }
    return order.lowFirst ? first - second : second - first
  })

  /** Each one keeps its place, and with no more left the last one changes. */
  const toggleChosen = (key: string) => {
    const free = chosenRows.indexOf(null)
    const slot = chosen.includes(key)
      ? chosen.indexOf(key)
      : free >= 0
        ? free
        : MAX_CHOSEN - 1
    updateMix({
      chosen: chosen.map((k, i) => (i === slot ? (k === key ? null : key) : k)),
    })
  }

  const closeFullScreen = () => {
    setInlineHeight(null)
    expandRef.current?.focus({ preventScroll: true })
  }

  const table = {
    withoutLoan,
    figures,
    chosen,
    onToggle: toggleChosen,
    canOpen,
    onOpen: (row: FinancingRow, optionName: string) => {
      setInlineHeight(null)
      onOpen(row.inputs, optionName)
    },
    currency,
  }
  const viewProps = figure && {
    rows: withLoans,
    isShown,
    figures,
    figure,
    chosen,
    onToggle: toggleChosen,
    currency,
  }
  const buyerRequest = buildBuyerRequest(buyer)
  const compared = chosenRows.filter(row => row !== null)

  const description = texts.description.replace("{name}", name)
  const form = (className?: string) =>
    options && (
      <FinancingForm
        options={options}
        onChange={changed => updateMix({ options: changed })}
        symbol={getCurrencySymbol(currency)}
        className={className}
      />
    )
  const tabs = withLoans.length > 0 && !isTooMany && (
    <TabsList className="w-full sm:w-auto">
      {views.map(key => (
        <TabsTrigger key={key} value={key} className="flex-1 px-2 sm:px-3">
          {texts.views[key]}
        </TabsTrigger>
      ))}
    </TabsList>
  )
  const limits = hasLimits && (
    <Label className="flex items-center gap-2 text-sm font-normal">
      <Switch
        size="sm"
        checked={onlyWithinLimits}
        onCheckedChange={setOnlyWithinLimits}
      />
      {texts.onlyWithinLimits}
    </Label>
  )
  const warning = isTooMany && (
    <p className="text-sm text-amber-600 dark:text-amber-400">
      {texts.tooMany
        .replace("{count}", String(combined.length))
        .replace("{max}", String(MAX_FINANCINGS))}
    </p>
  )
  const note = (view === "table" || LEVERAGED.includes(metric)) && (
    <p className="text-xs text-muted-foreground">{texts.note}</p>
  )
  const noneShown = withLoans.length > 0 && !isAnyShown && (
    <p className="text-sm text-muted-foreground">{texts.noneWithinLimits}</p>
  )

  const allOptions = (
    <FinancingTable
      {...table}
      rows={sorted}
      sort={order}
      onSort={setSort}
      hasStickyHeader={isFullScreen}
    />
  )
  const hint =
    view === "evolution"
      ? [
          texts.hints.evolution[metric as YearMetric],
          ...(compared.length > 0 ? [] : [texts.hints.chooseFirst]),
        ].join(" ")
      : `${view === "map" ? texts.hints.map : texts.hints.grid} ${texts.hints.choose}`
  const chart = viewProps && (
    <>
      <div className="space-y-3">
        <div className="flex flex-wrap gap-1.5">
          {metrics.map(key => (
            <button
              key={key}
              type="button"
              aria-pressed={key === metric}
              onClick={() => setSelectedMetric(key)}
              className={chipClass(key === metric)}
            >
              {figureOf(key)!.label}
            </button>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
      {view === "grid" && isAnyShown && <FinancingGrid {...viewProps} />}
      {view === "map" && isAnyShown && (
        <FinancingMap
          {...viewProps}
          availableCash={buyerRequest?.available_cash ?? null}
          maxDebtRatio={buyerRequest?.max_debt_ratio ?? 0}
        />
      )}
      {view === "evolution" ? (
        <FinancingEvolution
          withoutLoan={withoutLoan}
          chosen={chosenRows}
          evolution={evolution}
          metric={metric as YearMetric}
          figure={figure}
          currency={currency}
          className={cn(isFullScreen && "h-96")}
        />
      ) : (
        noneShown
      )}
      <div className="overflow-x-auto">
        <FinancingTable
          {...table}
          rows={compared}
          isLegend={view === "evolution"}
        />
      </div>
    </>
  )

  const inTabs = (children: ReactNode) => (
    <TooltipProvider delayDuration={200} disableHoverableContent>
      <Tabs
        value={view}
        onValueChange={value => setSelectedView(value as View)}
        className="contents"
      >
        {children}
      </Tabs>
    </TooltipProvider>
  )
  const updating = fade({ isUpdating: all?.isUpdating ?? false })

  return (
    <section>
      <div className="relative">
        <h3>
          <button
            type="button"
            onClick={() => setIsOpen(!isOpen)}
            aria-expanded={isOpen}
            aria-controls={contentId}
            className="flex w-full items-center justify-between gap-4 text-left"
          >
            <span className={cn(isOpen && "pr-9")}>
              <span className="block text-sm font-medium">{texts.title}</span>
              <span className="block text-xs text-muted-foreground">
                {description}
              </span>
            </span>
            <ChevronDown
              className={cn(
                "h-4 w-4 shrink-0 text-muted-foreground transition-transform",
                isOpen && "rotate-180",
              )}
            />
          </button>
        </h3>
        {isOpen && (
          <Button
            ref={expandRef}
            variant="outline"
            size="sm"
            onClick={() =>
              setInlineHeight(contentRef.current?.offsetHeight ?? 0)
            }
            aria-label={t.netWorthTimeline.expand}
            title={t.netWorthTimeline.expand}
            className="absolute right-7 top-1/2 h-8 w-8 -translate-y-1/2 p-0"
          >
            <Maximize2 className="h-4 w-4" />
          </Button>
        )}
      </div>
      <div className="-mx-4 sm:-mx-5">
        <Collapse open={isOpen} id={contentId}>
          {isFullScreen ? (
            <div style={{ height: inlineHeight }} />
          ) : (
            options &&
            inTabs(
              <div ref={contentRef} className={EDGES}>
                {form()}
                {(tabs || limits) && (
                  <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
                    {tabs}
                    {limits}
                  </div>
                )}
                {warning}
                {!isTooMany && withoutLoan && (
                  <TabsContent
                    value={view}
                    aria-busy={all?.isUpdating}
                    className={cn("!mx-0 mt-0", EDGES, updating)}
                  >
                    {view === "table" || withLoans.length === 0 ? (
                      <>
                        <div className="overflow-x-auto">{allOptions}</div>
                        {noneShown}
                      </>
                    ) : (
                      chart
                    )}
                    {note}
                  </TabsContent>
                )}
              </div>,
            )
          )}
        </Collapse>
      </div>
      {isFullScreen &&
        options &&
        createPortal(
          inTabs(
            <FullScreen
              title={texts.title}
              description={description}
              onClose={closeFullScreen}
              form={form("lg:grid-cols-1")}
              toolbar={
                <>
                  {tabs}
                  {limits}
                  {warning}
                </>
              }
            >
              {!isTooMany && withoutLoan && (
                <TabsContent
                  value={view}
                  aria-busy={all?.isUpdating}
                  className={cn("mt-0", updating)}
                >
                  {view === "table" || withLoans.length === 0 ? (
                    <>
                      {allOptions}
                      <div className="sticky left-0 space-y-3 p-4 sm:px-5">
                        {noneShown}
                        {note}
                      </div>
                    </>
                  ) : (
                    <div className={cn("py-4", EDGES)}>
                      {chart}
                      {note}
                    </div>
                  )}
                </TabsContent>
              )}
            </FullScreen>,
          ),
          document.body,
        )}
    </section>
  )
}

interface FullScreenProps {
  title: string
  description: string
  onClose: () => void
  form: ReactNode
  toolbar: ReactNode
  children: ReactNode
}

/** The options on all the screen, with what is combined only when asked for. */
function FullScreen({
  title,
  description,
  onClose,
  form,
  toolbar,
  children,
}: FullScreenProps) {
  const { t } = useI18n()
  const formId = useId()
  const [showForm, setShowForm] = useState(false)
  useCoverScreen(true)

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      tabIndex={-1}
      onKeyDown={event => event.key === "Escape" && onClose()}
      className="fixed inset-0 z-[18000] flex flex-col bg-card pb-[var(--safe-area-inset-bottom,0px)] pt-[max(1rem,var(--safe-area-inset-top,0px))] outline-none"
    >
      <BackButtonClose onClose={onClose} />
      <div className="flex items-start justify-between gap-4 px-4 sm:px-5">
        <div className="min-w-0">
          <h2 className="text-lg font-bold">{title}</h2>
          <p className="text-xs text-muted-foreground">{description}</p>
        </div>
        <Button
          autoFocus
          variant="outline"
          size="sm"
          onClick={onClose}
          aria-label={t.netWorthTimeline.collapse}
          title={t.netWorthTimeline.collapse}
          className="h-8 w-8 shrink-0 p-0"
        >
          <Minimize2 className="h-4 w-4" />
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b px-4 py-3 sm:px-5">
        <Button
          variant="outline"
          size="sm"
          onClick={() => setShowForm(!showForm)}
          aria-expanded={showForm}
          aria-controls={formId}
        >
          <SlidersHorizontal className="mr-1.5 h-4 w-4" />
          {t.calculations.rental.financings.options}
        </Button>
        {toolbar}
      </div>
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {showForm && (
          <div
            id={formId}
            className="max-h-[60%] shrink-0 overflow-y-auto overscroll-contain border-b p-4 sm:px-5 lg:max-h-none lg:w-96 lg:border-b-0 lg:border-r"
          >
            {form}
          </div>
        )}
        <div className="min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain">
          {children}
        </div>
      </div>
    </div>
  )
}
