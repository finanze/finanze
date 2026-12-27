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
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  Maximize2,
  Minimize2,
  SlidersHorizontal,
  X,
} from "lucide-react"

import {
  ExtraLoans,
  QUIET_BUTTON,
} from "@/components/calculations/rental/LoanFields"
import {
  fade,
  FIGURES,
  FigureValue,
} from "@/components/calculations/rental/ScenarioComparison"
import { BackButtonClose } from "@/components/ui/BackButtonClose"
import { Button } from "@/components/ui/Button"
import { Collapse } from "@/components/ui/Collapse"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { useRentalAnalyses } from "@/hooks/useRentalAnalysis"
import { useI18n } from "@/i18n"
import { formatCurrency, formatNumber } from "@/lib/formatters"
import { cn, getCurrencySymbol } from "@/lib/utils"
import type { RentalAnalysis } from "@/types/rental"
import {
  buildFinancingsRequest,
  combineFinancings,
  FINANCING_YEARS,
  financingOptionsFrom,
  MAX_FINANCINGS,
  type BuyerInputs,
  type FinancingOptions,
  type MortgageOption,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

const MAX_MORTGAGES = 6

interface Row {
  inputs: RentalScenarioInputs
  analysis: RentalAnalysis
}

/** The ones where less is better start from the lowest. */
const COLUMNS = [
  { key: "ownCapital", lowFirst: true },
  { key: "installment", lowFirst: true },
  { key: "cashflow" },
  { key: "netCashflow" },
  { key: "cashToAdd", lowFirst: true },
  { key: "debtCoverage" },
  { key: "coc" },
  { key: "netCoc" },
  { key: "irr" },
  { key: "profit" },
  { key: "payback", lowFirst: true },
  { key: "debtRatio", lowFirst: true },
  { key: "cashLeft" },
] as const

type ColumnKey = (typeof COLUMNS)[number]["key"]

interface FinancingTableProps {
  name: string
  inputs: RentalScenarioInputs
  buyer: BuyerInputs
  currency: string
  canOpen: boolean
  onOpen: (inputs: RentalScenarioInputs, name: string) => void
}

/** Every mix of mortgages, terms and other loans for the same property. */
export function FinancingTable({
  name,
  inputs,
  buyer,
  currency,
  canOpen,
  onOpen,
}: FinancingTableProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental
  const contentId = useId()
  const symbol = getCurrencySymbol(currency)

  const [isOpen, setIsOpen] = useState(false)
  const [options, setOptions] = useState<FinancingOptions | null>(null)
  const [sort, setSort] = useState<{ key: ColumnKey; lowFirst: boolean }>()
  const [onlyWithinLimits, setOnlyWithinLimits] = useState(false)
  const [rows, setRows] = useState<Row[]>([])
  // what it takes in the page while it fills the screen, so nothing moves below
  const [inlineHeight, setInlineHeight] = useState<number | null>(null)
  const isFullScreen = inlineHeight !== null
  const contentRef = useRef<HTMLDivElement>(null)
  const expandRef = useRef<HTMLButtonElement>(null)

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
          financings[index]
            ? [{ inputs: option, analysis: financings[index] }]
            : [],
        ),
      )
    }
  }, [financings, combined])

  const toggle = () => {
    if (!options) setOptions(financingOptionsFrom(inputs))
    setIsOpen(!isOpen)
  }

  const closeFullScreen = () => {
    setInlineHeight(null)
    expandRef.current?.focus({ preventScroll: true })
  }

  const open = (row: Row, optionName: string) => {
    setInlineHeight(null)
    onOpen(row.inputs, optionName)
  }

  const analyses = rows.map(row => row.analysis)
  const hasTax = analyses.some(analysis => analysis.full_occupancy.tax !== null)
  const hiddenKeys: ColumnKey[] = hasTax
    ? ["cashflow", "coc"]
    : ["netCashflow", "netCoc"]
  const columns = COLUMNS.filter(({ key }) => !hiddenKeys.includes(key))
    .map(column => ({
      ...FIGURES.find(figure => figure.key === column.key)!,
      key: column.key,
      lowFirst: "lowFirst" in column,
      label:
        column.key in texts.financings.columns
          ? texts.financings.columns[
              column.key as keyof typeof texts.financings.columns
            ]
          : texts.figures[column.key],
    }))
    .filter(({ applies }) => !applies || analyses.some(applies))
  // not by return: that puts first whatever borrows the most
  const sortedBy =
    columns.find(({ key }) => key === sort?.key) ??
    columns.find(({ key }) => key === "cashflow" || key === "netCashflow")
  const lowFirst = sortedBy?.key === sort?.key && Boolean(sort?.lowFirst)

  const [withoutLoan, ...withLoans] = rows
  const hasLimits = analyses.some(({ affordability }) => affordability)
  const isWithinLimits = ({ analysis }: Row) =>
    analysis.affordability?.within_limits !== false
  const visible = withLoans
    .filter(row => !hasLimits || !onlyWithinLimits || isWithinLimits(row))
    .sort((a, b) => {
      const [first, second] = [a, b].map(
        row => sortedBy?.value(row.analysis) ?? null,
      )
      if (first === null || second === null) {
        return Number(first === null) - Number(second === null)
      }
      return lowFirst ? first - second : second - first
    })

  const percent = (text: string) =>
    formatNumber(Number(text) / 100, locale, {
      style: "percent",
      maximumFractionDigits: 2,
    })
  const describe = ({ inputs: option }: Row) => ({
    mortgage: texts.financings.option
      .replace("{financed}", percent(option.financed))
      .replace("{rate}", percent(option.interestRate))
      .replace("{years}", option.loanYears),
    extra: option.extraLoans
      .map(loan =>
        texts.financings.extraLoan
          .replace(
            "{amount}",
            formatCurrency(Number(loan.amount), locale, currency, undefined, {
              minimumFractionDigits: 0,
              maximumFractionDigits: 0,
            }),
          )
          .replace("{rate}", percent(loan.interestRate))
          .replace("{years}", loan.years),
      )
      .join(" "),
  })

  const cells = (row: Row) =>
    columns.map(column => (
      <td
        key={column.key}
        className="whitespace-nowrap px-3 py-2 text-right tabular-nums last:pr-4 sm:last:pr-5"
      >
        <FigureValue
          figure={column}
          analysis={row.analysis}
          currency={currency}
        />
      </td>
    ))

  const description = texts.financings.description.replace("{name}", name)
  const headerCell = cn(
    "bg-card",
    isFullScreen && "sticky top-0 shadow-[inset_0_-1px_0_hsl(var(--border))]",
  )
  const limits = hasLimits && (
    <Label className="flex items-center gap-2 text-sm font-normal">
      <Switch
        size="sm"
        checked={onlyWithinLimits}
        onCheckedChange={setOnlyWithinLimits}
      />
      {texts.financings.onlyWithinLimits}
    </Label>
  )
  const warning = isTooMany && (
    <p className="text-sm text-amber-600 dark:text-amber-400">
      {texts.financings.tooMany
        .replace("{count}", String(combined.length))
        .replace("{max}", String(MAX_FINANCINGS))}
    </p>
  )
  const note = (
    <p className="text-xs text-muted-foreground">{texts.financings.note}</p>
  )
  const table = !isTooMany && withoutLoan && (
    <>
      <table
        className={cn(
          "w-full text-sm",
          fade({ isUpdating: all?.isUpdating ?? false }),
        )}
        aria-busy={all?.isUpdating}
      >
        <thead>
          <tr>
            <th
              scope="col"
              className={cn(
                headerCell,
                "sticky left-0 z-20 py-2 pl-4 pr-3 text-left text-xs font-normal text-muted-foreground sm:pl-5",
              )}
            >
              {texts.financings.columns.option}
            </th>
            {columns.map(column => {
              const isSorted = column.key === sortedBy?.key
              const Arrow = lowFirst ? ArrowUp : ArrowDown
              return (
                <th
                  key={column.key}
                  scope="col"
                  aria-sort={
                    isSorted
                      ? lowFirst
                        ? "ascending"
                        : "descending"
                      : undefined
                  }
                  className={cn(
                    headerCell,
                    "z-10 px-3 py-2 text-right text-xs font-normal last:pr-4 sm:last:pr-5",
                  )}
                >
                  <button
                    type="button"
                    onClick={() =>
                      setSort({
                        key: column.key,
                        lowFirst: isSorted ? !lowFirst : column.lowFirst,
                      })
                    }
                    className={cn(
                      "inline-flex items-center gap-1 whitespace-nowrap",
                      QUIET_BUTTON,
                      isSorted && "font-medium text-foreground",
                    )}
                  >
                    {isSorted && <Arrow className="h-3 w-3" />}
                    {column.label}
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          <tr className="border-y">
            <th
              scope="row"
              className="sticky left-0 z-10 bg-card py-2 pl-4 pr-3 text-left font-medium sm:pl-5"
            >
              {texts.financings.withoutLoan}
            </th>
            {cells(withoutLoan)}
          </tr>
          {visible.map(row => {
            const { mortgage, extra } = describe(row)
            return (
              <tr
                key={`${mortgage}${row.inputs.extraLoans.map(l => l.id)}`}
                className="border-t border-border/60"
              >
                <th
                  scope="row"
                  className="sticky left-0 z-10 bg-card py-2 pl-4 pr-3 text-left font-normal sm:whitespace-nowrap sm:pl-5"
                >
                  <button
                    type="button"
                    disabled={!canOpen}
                    onClick={() => open(row, mortgage)}
                    title={texts.financings.open}
                    className="group inline-flex items-start gap-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span>
                      <span className="whitespace-nowrap">{mortgage}</span>
                      {extra && (
                        <span className="block text-xs text-muted-foreground">
                          {extra}
                        </span>
                      )}
                    </span>
                    {canOpen && (
                      <ArrowUpRight className="mt-0.5 hidden h-3.5 w-3.5 shrink-0 text-muted-foreground group-hover:text-foreground sm:block" />
                    )}
                  </button>
                  {!isWithinLimits(row) && (
                    <span className="block text-xs text-amber-600 dark:text-amber-400">
                      {texts.financings.outsideLimits}
                    </span>
                  )}
                </th>
                {cells(row)}
              </tr>
            )
          })}
        </tbody>
      </table>
      {visible.length === 0 && withLoans.length > 0 && (
        <p className="border-t border-border/60 px-4 py-3 text-sm text-muted-foreground sm:px-5">
          {texts.financings.noneWithinLimits}
        </p>
      )}
    </>
  )

  return (
    <section>
      <div className="relative">
        <h3>
          <button
            type="button"
            onClick={toggle}
            aria-expanded={isOpen}
            aria-controls={contentId}
            className="flex w-full items-center justify-between gap-4 text-left"
          >
            <span className={cn(isOpen && "pr-9")}>
              <span className="block text-sm font-medium">
                {texts.financings.title}
              </span>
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
      {/* the table goes from side to side of the card, and collapsing clips */}
      <div className="-mx-4 sm:-mx-5">
        <Collapse open={isOpen} id={contentId}>
          {isFullScreen ? (
            <div style={{ height: inlineHeight }} />
          ) : (
            options && (
              <div
                ref={contentRef}
                className="space-y-5 [&>:not(.overflow-x-auto)]:mx-4 sm:[&>:not(.overflow-x-auto)]:mx-5"
              >
                <Options
                  options={options}
                  onChange={setOptions}
                  symbol={symbol}
                />
                {limits}
                {warning}
                {table && <div className="overflow-x-auto">{table}</div>}
                {note}
              </div>
            )
          )}
        </Collapse>
      </div>
      {isFullScreen &&
        options &&
        createPortal(
          <FullScreen
            title={texts.financings.title}
            description={description}
            onClose={closeFullScreen}
            options={
              <Options
                options={options}
                onChange={setOptions}
                symbol={symbol}
                className="lg:grid-cols-1"
              />
            }
            toolbar={
              <>
                {limits}
                {warning}
              </>
            }
          >
            {table}
            <div className="sticky left-0 p-4 sm:px-5">{note}</div>
          </FullScreen>,
          document.body,
        )}
    </section>
  )
}

interface FullScreenProps {
  title: string
  description: string
  onClose: () => void
  options: ReactNode
  toolbar: ReactNode
  children: ReactNode
}

/** The table on all the screen, with what is combined only when asked for. */
function FullScreen({
  title,
  description,
  onClose,
  options,
  toolbar,
  children,
}: FullScreenProps) {
  const { t } = useI18n()
  const optionsId = useId()
  const [showOptions, setShowOptions] = useState(false)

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
          onClick={() => setShowOptions(!showOptions)}
          aria-expanded={showOptions}
          aria-controls={optionsId}
        >
          <SlidersHorizontal className="mr-1.5 h-4 w-4" />
          {t.calculations.rental.financings.options}
        </Button>
        {toolbar}
      </div>
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {showOptions && (
          <div
            id={optionsId}
            className="max-h-[60%] shrink-0 overflow-y-auto overscroll-contain border-b p-4 sm:px-5 lg:max-h-none lg:w-96 lg:border-b-0 lg:border-r"
          >
            {options}
          </div>
        )}
        <div className="min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain">
          {children}
        </div>
      </div>
    </div>
  )
}

interface OptionsProps {
  options: FinancingOptions
  onChange: (options: FinancingOptions) => void
  symbol: string
  className?: string
}

function Options({ options, onChange, symbol, className }: OptionsProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental
  const { mortgages, years, extraLoans } = options

  const updateMortgage = (id: string, changes: Partial<MortgageOption>) =>
    onChange({
      ...options,
      mortgages: mortgages.map(m => (m.id === id ? { ...m, ...changes } : m)),
    })
  // the last one stays, as without a term there is nothing to work out
  const toggleYears = (value: number) => {
    const next = years.includes(value)
      ? years.filter(y => y !== value)
      : [...years, value].sort((a, b) => a - b)
    if (next.length > 0) onChange({ ...options, years: next })
  }

  return (
    <div className={cn("grid gap-x-8 gap-y-5 md:grid-cols-2", className)}>
      <div className="space-y-2">
        <p className="text-sm font-medium">{texts.financings.mortgages}</p>
        {mortgages.map(mortgage => (
          <div key={mortgage.id} className="flex items-center gap-2">
            <DecimalInput
              value={mortgage.financed}
              onStringChange={financed =>
                updateMortgage(mortgage.id, { financed })
              }
              aria-label={texts.fields.financed}
              suffix="%"
              className="h-9"
            />
            <DecimalInput
              value={mortgage.interestRate}
              onStringChange={interestRate =>
                updateMortgage(mortgage.id, { interestRate })
              }
              aria-label={texts.fields.interestRate}
              suffix="%"
              className="h-9"
            />
            <button
              type="button"
              onClick={() =>
                onChange({
                  ...options,
                  mortgages: mortgages.filter(m => m !== mortgage),
                })
              }
              aria-label={texts.financings.removeMortgage}
              className={cn("shrink-0 p-1", QUIET_BUTTON)}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
        {mortgages.length < MAX_MORTGAGES && (
          <button
            type="button"
            onClick={() =>
              onChange({
                ...options,
                mortgages: [
                  ...mortgages,
                  {
                    id: `${Date.now()}`,
                    financed: "",
                    interestRate: mortgages.at(-1)?.interestRate ?? "3",
                  },
                ],
              })
            }
            className={cn("text-xs", QUIET_BUTTON)}
          >
            {texts.financings.addMortgage}
          </button>
        )}
        <p className="text-xs text-muted-foreground">
          {texts.financings.mortgagesHint}
        </p>
      </div>
      <div className="space-y-5">
        <div className="space-y-2">
          <p className="text-sm font-medium">{texts.financings.years}</p>
          <div className="flex flex-wrap gap-1.5">
            {FINANCING_YEARS.map(value => (
              <button
                key={value}
                type="button"
                aria-pressed={years.includes(value)}
                onClick={() => toggleYears(value)}
                className={cn(
                  "h-8 min-w-10 rounded-full border px-3 text-sm transition-colors",
                  years.includes(value)
                    ? "border-foreground/40 bg-muted font-medium"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {value}
              </button>
            ))}
          </div>
        </div>
        <div className="space-y-3">
          <p className="text-sm font-medium">{texts.financings.extraLoans}</p>
          <div className="grid grid-cols-2 gap-3 [&>fieldset:first-child]:border-t-0 [&>fieldset:first-child]:pt-0">
            <ExtraLoans
              loans={extraLoans}
              onChange={next => onChange({ ...options, extraLoans: next })}
              symbol={symbol}
            />
          </div>
        </div>
      </div>
    </div>
  )
}
