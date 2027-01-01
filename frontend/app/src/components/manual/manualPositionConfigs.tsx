import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
} from "react"
import { createPortal } from "react-dom"
import {
  DERIVED_INPUT_CLASS,
  HoldingFormTransactions,
  holdingFormDefaults,
  holdingFormFromDraft,
  holdingTxOptions,
  lotsDriveTotals,
  validateHoldingTransactions,
  type HoldingTransactionFields,
} from "./holdings/HoldingFormTransactions"
import { formatUnitPrice, roundMoney } from "./holdings/holdingUtils"
import type { PriceInstrument } from "./holdings/priceSuggestion"
import {
  asHoldingForm,
  averageInput,
  cryptoCost,
  cryptoTradeCurrency,
  plainNumber,
  type CryptoCostFields,
} from "./cryptoHoldingForm"
import { Label } from "@/components/ui/Label"
import { Input } from "@/components/ui/Input"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { AnimatedPopup } from "@/components/ui/AnimatedPopup"
import { DatePicker } from "@/components/ui/DatePicker"
import { Slider } from "@/components/ui/Slider"
import { Badge } from "@/components/ui/Badge"
import { Button } from "@/components/ui/Button"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import {
  Account,
  AccountType,
  Card,
  CardType,
  Loan,
  LoanType,
  InterestType,
  InstallmentFrequency,
  FundDetail,
  FundPortfolio,
  FundType,
  AssetType,
  StockDetail,
  Deposit,
  FactoringDetail,
  RealEstateCFDetail,
  AlternativeCategory,
  AlternativeDetail,
  AlternativeInterestPayment,
  AlternativeState,
  AlternativeStructure,
  AlternativeValueSource,
  ProductType,
  EquityType,
  CryptoCurrencyPosition,
  CryptoCurrencyType,
  CryptoAsset,
  CreditDetail,
  type ManualEntryTxOptions,
} from "@/types/position"
import {
  DataSource,
  InstrumentDataRequest,
  InstrumentInfo,
  InstrumentType,
  ExchangeRates,
  CryptoAssetDetails,
  CryptoAssetPlatform,
  AvailableCryptoAsset,
  EntityType,
} from "@/types"
import type { LoanCalculationRequest } from "@/types"
import { calculateLoan, getEuriborRates } from "@/services/api"
import { useAppContext } from "@/context/AppContext"
import {
  ManualFormErrors,
  ManualFormFieldRenderProps,
  ManualPositionDraft,
  ManualPositionFormBase,
  ManualPositionConfigMap,
  RenderSummaryHelpers,
} from "./manualPositionTypes"
import {
  parseNumberInput,
  formatNumberInput,
  normalizeDateInput,
  isValidIsin,
} from "@/utils/manualData"
import { EntitySelector } from "@/components/EntitySelector"
import {
  Calculator,
  ChevronDown,
  Loader2,
  Plus,
  Search,
  X,
  AlertTriangle,
  Building2,
  Coins,
  Home,
  User,
} from "lucide-react"
import {
  getInstrumentDetails,
  getInstruments,
  getCryptoAssets,
  preloadCryptoAssets,
  getCryptoAssetDetails,
} from "@/services/api"
import { convertCurrency, tryConvertCurrency } from "@/utils/financialDataUtils"
import type { ApiErrorException } from "@/utils/apiErrors"
import { isKnownCategory } from "@/utils/alternatives"
import { cryptoAssetIdentity, cryptoUnitPrice } from "@/utils/cryptoAssets"
import { BadgeOption } from "@/components/ui/BadgeOption"
import { Switch } from "@/components/ui/Switch"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { formatCurrency, formatDate, formatNumber } from "@/lib/formatters"
import { localDay } from "./depositDates"
import { getIssuerIconPath } from "@/utils/issuerIcons"

const renderBadgeSelector = <FormState extends ManualPositionFormBase>(
  field: keyof FormState,
  label: string,
  props: ManualFormFieldRenderProps<FormState>,
  options: { value: string; label: string; icon?: React.ReactNode }[],
  clearable = false,
) => (
  <div className="space-y-1.5">
    <Label htmlFor={String(field)}>{label}</Label>
    <div
      className="flex flex-wrap items-center gap-2 min-h-[2.5rem] py-1"
      role="group"
      aria-label={label}
    >
      {options.map(option => (
        <BadgeOption
          key={option.value}
          active={props.form[field] === option.value}
          icon={option.icon}
          onSelect={() => {
            props.updateField(field, option.value)
            props.clearError(field)
          }}
        >
          {option.label}
        </BadgeOption>
      ))}
      {clearable && Boolean(props.form[field]) && (
        <button
          type="button"
          aria-label={props.t("common.clear")}
          title={props.t("common.clear")}
          onClick={() => {
            props.updateField(field, "")
            props.clearError(field)
          }}
          className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-border text-muted-foreground transition-colors hover:border-foreground/40 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
    {props.errors[field] && (
      <p className="text-xs text-red-600 dark:text-red-400 mt-1">
        {props.errors[field]}
      </p>
    )}
  </div>
)

const renderTextInputWithSuggestions = <
  FormState extends ManualPositionFormBase,
>(
  field: keyof FormState,
  label: string,
  props: ManualFormFieldRenderProps<FormState>,
  suggestions: { value: string; label: string }[],
  options?: {
    placeholder?: string
  },
) => {
  const current = ((props.form[field] as string) ?? "").trim().toUpperCase()
  const isPreset = suggestions.some(s => s.value === current)
  return (
    <div className="space-y-1.5">
      <Label htmlFor={String(field)}>{label}</Label>
      <div className="flex flex-wrap items-center gap-1.5">
        {suggestions.map(option => {
          const isActive = option.value === current
          return (
            <button
              key={option.value}
              type="button"
              onClick={() => {
                props.updateField(field, isActive ? "" : option.value)
                props.clearError(field)
              }}
              aria-pressed={isActive}
              className={cn(
                "px-2 py-0.5 text-xs font-medium rounded-full border transition-all select-none",
                isActive
                  ? "bg-foreground text-background border-foreground"
                  : "bg-transparent text-muted-foreground border-border hover:border-foreground/40 hover:text-foreground",
              )}
            >
              {option.label}
            </button>
          )
        })}
      </div>
      {!isPreset && (
        <Input
          id={String(field)}
          type="text"
          placeholder={options?.placeholder}
          value={(props.form[field] as string) ?? ""}
          onChange={event => {
            props.updateField(field, event.target.value)
            props.clearError(field)
          }}
        />
      )}
      {props.errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {props.errors[field]}
        </p>
      )}
    </div>
  )
}

const renderTextInput = <FormState extends ManualPositionFormBase>(
  field: keyof FormState,
  label: string,
  props: ManualFormFieldRenderProps<FormState>,
  options?: {
    type?: string
    placeholder?: string
    inputMode?: React.HTMLAttributes<HTMLInputElement>["inputMode"]
    step?: string
    onValueChange?: (
      value: string,
      helpers: ManualFormFieldRenderProps<FormState>,
    ) => void
    helperText?: string
    disabled?: boolean
    // shows a value worked out elsewhere
    readOnly?: boolean
    suffix?: string
    inputClassName?: string
    autoUpperCase?: boolean
    allowNegative?: boolean
    slider?: { min: number; max: number; step?: number }
  },
) => {
  const isNumeric = options?.type === "number"
  const handleChange = (value: string) => {
    props.updateField(field, value)
    props.clearError(field)
    if (options?.onValueChange) {
      options.onValueChange(value, props)
    }
  }
  return (
    <div className="space-y-1.5">
      <Label htmlFor={String(field)}>{label}</Label>
      <div className={options?.suffix ? "relative" : undefined}>
        {isNumeric ? (
          <DecimalInput
            id={String(field)}
            placeholder={options?.placeholder}
            className={cn(
              options?.suffix ? "pr-10" : undefined,
              options?.inputClassName,
              options?.readOnly && DERIVED_INPUT_CLASS,
            )}
            value={(props.form[field] as string) ?? ""}
            disabled={options?.disabled}
            readOnly={options?.readOnly}
            allowNegative={options?.allowNegative}
            onStringChange={handleChange}
          />
        ) : (
          <Input
            id={String(field)}
            type={options?.type ?? "text"}
            inputMode={options?.inputMode}
            placeholder={options?.placeholder}
            className={cn(
              options?.suffix ? "pr-10" : undefined,
              options?.inputClassName,
            )}
            value={(props.form[field] as string) ?? ""}
            disabled={options?.disabled}
            onChange={event => {
              handleChange(
                options?.autoUpperCase
                  ? event.target.value.toUpperCase()
                  : event.target.value,
              )
            }}
          />
        )}
        {options?.suffix && (
          <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
            {options.suffix}
          </span>
        )}
      </div>
      {options?.slider && (
        <Slider
          value={parseNumberInput((props.form[field] as string) ?? "")}
          onValueChange={value => handleChange(String(value))}
          min={options.slider.min}
          max={options.slider.max}
          step={options.slider.step}
          disabled={options.disabled}
          showValue={false}
          aria-label={label}
        />
      )}
      {props.errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {props.errors[field]}
        </p>
      )}
      {options?.helperText && (
        <p className="text-xs text-muted-foreground mt-1">
          {options.helperText}
        </p>
      )}
    </div>
  )
}

const renderSelectInput = <FormState extends ManualPositionFormBase>(
  field: keyof FormState,
  label: string,
  props: ManualFormFieldRenderProps<FormState>,
  options: { value: string; label: string }[],
  config?: { disabled?: boolean; selectClassName?: string },
) => (
  <div className="space-y-1.5">
    <Label htmlFor={String(field)}>{label}</Label>
    <select
      id={String(field)}
      className={cn(
        "w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
        config?.selectClassName,
      )}
      value={(props.form[field] as string) ?? ""}
      disabled={config?.disabled}
      onChange={event => {
        props.updateField(field, event.target.value)
        props.clearError(field)
      }}
    >
      <option value="">{props.t("common.selectOptions")}</option>
      {options.map(option => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
    {props.errors[field] && (
      <p className="text-xs text-red-600 dark:text-red-400 mt-1">
        {props.errors[field]}
      </p>
    )}
  </div>
)

const renderEntityField = <FormState extends ManualPositionFormBase>(
  props: ManualFormFieldRenderProps<FormState>,
) => {
  const allowEntityChanges = props.canEditEntity
  const isCreating = allowEntityChanges && props.form.entity_mode === "new"

  const switchToCreate = () => {
    if (!allowEntityChanges) return
    props.updateField("entity_mode", "new" as FormState["entity_mode"])
    props.updateField("entity_id", "")
    props.clearError("entity_id")
    props.clearError("new_entity_name" as keyof FormState)
  }

  const switchToSelect = () => {
    if (!allowEntityChanges) return
    props.updateField("entity_mode", "select" as FormState["entity_mode"])
    props.updateField("new_entity_name", "")
    props.clearError("entity_id")
    props.clearError("new_entity_name" as keyof FormState)
  }

  const handleToggle = () => {
    if (!allowEntityChanges) return
    if (isCreating) {
      switchToSelect()
    } else {
      switchToCreate()
    }
  }

  const buttonLabel = isCreating
    ? props.t("management.manualPositions.shared.cancelEntityCreation")
    : props.t("management.manualPositions.shared.createEntity")

  return (
    <div className="space-y-1.5">
      <Label htmlFor={isCreating ? "new_entity_name" : "entity_id"}>
        {props.t("management.manualPositions.shared.entity")}
      </Label>
      <div className="flex items-stretch gap-2">
        <div className="flex-1">
          {isCreating ? (
            <Input
              id="new_entity_name"
              value={props.form.new_entity_name}
              placeholder={props.t(
                "management.manualPositions.shared.newEntityPlaceholder",
              )}
              onChange={event => {
                props.updateField("new_entity_name", event.target.value)
                props.clearError("new_entity_name" as keyof FormState)
              }}
              readOnly={!allowEntityChanges}
              disabled={!allowEntityChanges}
            />
          ) : (
            <EntitySelector
              entities={props.entityOptions}
              selectedEntityIds={
                props.form.entity_id ? [props.form.entity_id] : []
              }
              onSelectionChange={ids => {
                props.updateField(
                  "entity_id",
                  (ids[0] ?? "") as FormState["entity_id"],
                )
                props.clearError("entity_id")
              }}
              singleSelect
              disabled={!allowEntityChanges}
              placeholder={props.t("common.selectOptions")}
              className="max-w-none"
            />
          )}
        </div>
        {allowEntityChanges && (
          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={handleToggle}
            aria-label={buttonLabel}
            title={buttonLabel}
            className="h-10 w-10 shrink-0"
          >
            {isCreating ? (
              <X className="h-4 w-4" />
            ) : (
              <Plus className="h-4 w-4" />
            )}
          </Button>
        )}
      </div>
      {isCreating
        ? props.errors.new_entity_name && (
            <p className="text-xs text-red-600 dark:text-red-400 mt-1">
              {props.errors.new_entity_name}
            </p>
          )
        : props.errors.entity_id && (
            <p className="text-xs text-red-600 dark:text-red-400 mt-1">
              {props.errors.entity_id}
            </p>
          )}
    </div>
  )
}

type DateShortcutUnit = "months" | "years"

interface DateShortcut {
  amount: number
  unit: DateShortcutUnit
}

interface DateInputOptions<FormState extends ManualPositionFormBase> {
  yearShortcutsFrom?: keyof FormState
  durationShortcutsFrom?: keyof FormState
  durationShortcuts?: readonly DateShortcut[]
}

const renderDateInput = <FormState extends ManualPositionFormBase>(
  field: keyof FormState,
  label: string,
  props: ManualFormFieldRenderProps<FormState>,
  options?: DateInputOptions<FormState>,
) => {
  const baseField = options?.yearShortcutsFrom ?? options?.durationShortcutsFrom
  const baseValue = baseField ? ((props.form[baseField] as string) ?? "") : ""
  const baseDate = baseField ? normalizeDateInput(baseValue) : ""
  const applyDuration = (amount: number, unit: DateShortcutUnit) => {
    if (!baseDate) return
    const [y, m, d] = baseDate.split("-").map(Number)
    if (!y || !m || !d) return
    const target = new Date(y, m - 1, d)
    if (unit === "years") {
      target.setFullYear(target.getFullYear() + amount)
    } else {
      const originalDay = target.getDate()
      target.setDate(1)
      target.setMonth(target.getMonth() + amount)
      const lastDay = new Date(
        target.getFullYear(),
        target.getMonth() + 1,
        0,
      ).getDate()
      target.setDate(Math.min(originalDay, lastDay))
    }
    const result = `${target.getFullYear()}-${String(
      target.getMonth() + 1,
    ).padStart(2, "0")}-${String(target.getDate()).padStart(2, "0")}`
    props.updateField(field, result)
    props.clearError(field)
  }
  const applyYears = (years: number) => applyDuration(years, "years")
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      <DatePicker
        value={(props.form[field] as string) ?? ""}
        onChange={value => {
          props.updateField(field, value)
          props.clearError(field)
        }}
      />
      {baseField && (
        <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
          <span className="text-xs text-muted-foreground">
            {props.t(
              options?.durationShortcuts
                ? "management.manualPositions.shared.termShortcut"
                : "management.manualPositions.bankLoans.fields.termShortcut",
            )}
          </span>
          {options?.durationShortcuts ? (
            options.durationShortcuts.map(shortcut => (
              <button
                key={`${shortcut.amount}-${shortcut.unit}`}
                type="button"
                disabled={!baseDate}
                onClick={() => applyDuration(shortcut.amount, shortcut.unit)}
                className="px-2 py-0.5 text-xs rounded-md border border-border select-none hover:bg-muted/50 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {shortcut.amount}
                {props.t(
                  shortcut.unit === "months"
                    ? "management.manualPositions.shared.monthsShort"
                    : "management.manualPositions.shared.yearsShort",
                )}
              </button>
            ))
          ) : (
            <>
              {[20, 25, 30].map(years => (
                <button
                  key={years}
                  type="button"
                  disabled={!baseDate}
                  onClick={() => applyYears(years)}
                  className="px-2 py-0.5 text-xs rounded-md border border-border select-none hover:bg-muted/50 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {years}
                  {props.t(
                    "management.manualPositions.bankLoans.fields.yearsShort",
                  )}
                </button>
              ))}
              <input
                type="text"
                inputMode="numeric"
                placeholder={props.t(
                  "management.manualPositions.bankLoans.fields.customYearsPlaceholder",
                )}
                disabled={!baseDate}
                onKeyDown={e => {
                  if (
                    !/[0-9]/.test(e.key) &&
                    e.key !== "Backspace" &&
                    e.key !== "Delete" &&
                    e.key !== "ArrowLeft" &&
                    e.key !== "ArrowRight" &&
                    e.key !== "Tab" &&
                    e.key !== "Enter"
                  ) {
                    e.preventDefault()
                    return
                  }
                  if (e.key === "Enter") {
                    e.preventDefault()
                    const n = parseInt(e.currentTarget.value, 10)
                    if (n > 0) applyYears(n)
                  }
                }}
                onBlur={e => {
                  const n = parseInt(e.target.value, 10)
                  if (n > 0) applyYears(n)
                }}
                className="w-20 px-2 py-0.5 text-xs rounded-md border border-border bg-transparent disabled:opacity-50 disabled:cursor-not-allowed"
              />
            </>
          )}
        </div>
      )}
      {props.errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {props.errors[field]}
        </p>
      )}
    </div>
  )
}

const buildPortfolioLabel = (
  portfolio?: Pick<FundPortfolio, "name" | "currency"> | null,
) => {
  if (!portfolio) return ""
  const name = portfolio.name?.trim()
  const currency = portfolio.currency?.toUpperCase()
  if (name && currency) return `${name} (${currency})`
  if (name) return name
  if (currency) return currency
  return ""
}

/** What is kept of an alternative investment while its edits are not saved. */
interface AlternativeDraftNotes {
  // as it is saved
  _saved?: Pick<
    AlternativeDetail,
    "amount" | "pending_amount" | "market_value" | "value_source" | "currency"
  >
  _tx_options?: ManualEntryTxOptions
}
type AlternativeDraft = ManualPositionDraft<AlternativeDetail> &
  AlternativeDraftNotes

/** How much larger its amount is than the one already saved, if it is. */
const amountGrowth = (form: {
  amount: string
  currency: string
  saved_amount: string
  saved_currency: string
}) => {
  const saved = parseNumberInput(form.saved_amount)
  const amount = parseNumberInput(form.amount)
  return saved === null ||
    amount === null ||
    form.currency !== form.saved_currency
    ? 0
    : Math.max(roundMoney(amount - saved), 0)
}

const requiredField = <FormState extends ManualPositionFormBase>(
  t: ManualFormFieldRenderProps<FormState>["t"],
): string => t("management.manualPositions.shared.validation.required")

const numberFieldError = <FormState extends ManualPositionFormBase>(
  t: ManualFormFieldRenderProps<FormState>["t"],
): string => t("management.manualPositions.shared.validation.number")

const invalidDateError = <FormState extends ManualPositionFormBase>(
  t: ManualFormFieldRenderProps<FormState>["t"],
): string => t("management.manualPositions.shared.validation.invalidDate")

const isManualSource = (entry: { source?: DataSource | null }) =>
  entry.source === DataSource.MANUAL

export interface BankLoanFormState extends ManualPositionFormBase {
  name: string
  type: LoanType
  currency: string
  loan_amount: string
  interest_rate: string
  current_installment: string
  principal_outstanding: string
  interest_type: InterestType
  installment_frequency: string
  fixed_interest_rate: string
  euribor_rate: string
  fixed_years: string
  creation: string
  maturity: string
  track_loan: string
}

export interface CreditFormState extends ManualPositionFormBase {
  currency: string
  credit_limit: string
  drawn_amount: string
  interest_rate: string
  name: string
  pledged_amount: string
  creation: string
}

function EuriborSuggestField(
  props: ManualFormFieldRenderProps<BankLoanFormState>,
) {
  const [rates, setRates] = useState<{ period: string; rate: number }[]>([])
  const [isOpen, setIsOpen] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [hasFetched, setHasFetched] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  const fetchRates = useCallback(async () => {
    if (hasFetched) return rates
    setIsLoading(true)
    try {
      const result = await getEuriborRates()
      const fetched = result.rates ?? []
      setRates(fetched)
      setHasFetched(true)
      return fetched
    } catch {
      setRates([])
      return []
    } finally {
      setIsLoading(false)
    }
  }, [hasFetched, rates])

  const handleToggle = useCallback(() => {
    const next = !isOpen
    setIsOpen(next)
    if (next && !hasFetched) {
      fetchRates()
    }
  }, [isOpen, hasFetched, fetchRates])

  const applyRate = useCallback(
    (rate: number) => {
      const formatted = formatNumberInput(rate, { maximumFractionDigits: 4 })
      props.updateField("euribor_rate", formatted)
      props.clearError("euribor_rate")
    },
    [props],
  )

  const handleSelect = useCallback(
    (rate: number) => {
      applyRate(rate)
      setIsOpen(false)
    },
    [applyRate],
  )

  const fetchRatesRef = useRef(fetchRates)
  fetchRatesRef.current = fetchRates
  const applyRateRef = useRef(applyRate)
  applyRateRef.current = applyRate

  useEffect(() => {
    const interestType = props.form.interest_type as InterestType
    const isVariableOrMixed =
      interestType === InterestType.VARIABLE ||
      interestType === InterestType.MIXED
    if (!isVariableOrMixed || props.form.euribor_rate) return
    ;(async () => {
      const fetched = await fetchRatesRef.current()
      if (fetched.length > 0) {
        applyRateRef.current(fetched[0].rate)
      }
    })()
  }, [props.form.interest_type, props.form.euribor_rate])

  useEffect(() => {
    if (!isOpen) return
    const handleClickOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false)
      }
    }
    document.addEventListener("mousedown", handleClickOutside)
    return () => document.removeEventListener("mousedown", handleClickOutside)
  }, [isOpen])

  const formatPeriodLabel = useCallback(
    (period: string) => {
      try {
        const [year, month] = period.split("-")
        const date = new Date(Number(year), Number(month) - 1)
        return formatDate(date, props.locale, {
          month: "short",
          year: "numeric",
        })
      } catch {
        return period
      }
    },
    [props.locale],
  )

  return (
    <div className="space-y-1.5" ref={containerRef}>
      <Label htmlFor="euribor_rate">
        {props.t("management.manualPositions.bankLoans.fields.euriborRate")}
      </Label>
      <div className="relative">
        <DecimalInput
          id="euribor_rate"
          value={props.form.euribor_rate ?? ""}
          onStringChange={value => {
            props.updateField("euribor_rate", value)
            props.clearError("euribor_rate")
          }}
          className="pr-9"
        />
        <button
          type="button"
          className="absolute inset-y-0 right-0 flex items-center px-2 text-muted-foreground hover:text-foreground transition-colors"
          onClick={handleToggle}
          aria-label="Euribor rates"
          aria-expanded={isOpen}
        >
          <ChevronDown
            className={`h-4 w-4 transition-transform ${isOpen ? "rotate-180" : ""}`}
          />
        </button>
      </div>
      <AnimatedPopup
        open={isOpen}
        onClose={() => setIsOpen(false)}
        className="rounded-md border bg-popover text-popover-foreground shadow-md max-h-48 overflow-y-auto"
      >
        {isLoading ? (
          <div className="flex items-center justify-center p-3">
            <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
          </div>
        ) : rates.length === 0 ? (
          <div className="p-3 text-xs text-muted-foreground text-center">
            {props.t(
              "management.manualPositions.bankLoans.helpers.euriborUnavailable",
            )}
          </div>
        ) : (
          <div className="py-1">
            {rates.map(rate => (
              <button
                key={rate.period}
                type="button"
                className="flex w-full items-center justify-between px-3 py-1.5 text-sm hover:bg-accent hover:text-accent-foreground cursor-pointer transition-colors"
                onClick={() => handleSelect(rate.rate)}
              >
                <span className="text-muted-foreground">
                  {formatPeriodLabel(rate.period)}
                </span>
                <span className="font-medium tabular-nums">
                  {rate.rate.toFixed(3)}%
                </span>
              </button>
            ))}
          </div>
        )}
      </AnimatedPopup>
      {props.errors.euribor_rate && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {props.errors.euribor_rate}
        </p>
      )}
    </div>
  )
}

function LoanCalculationHelper(
  props: ManualFormFieldRenderProps<BankLoanFormState>,
) {
  const { showToast } = useAppContext()
  const [isCalculating, setIsCalculating] = useState(false)

  const interestType = props.form.interest_type as InterestType

  const handleCalculate = async () => {
    const interestRatePercent = parseNumberInput(props.form.interest_rate)
    const creationDate = normalizeDateInput(props.form.creation)
    const maturityDate = normalizeDateInput(props.form.maturity)
    const principalOutstanding = parseNumberInput(
      props.form.principal_outstanding,
    )
    const loanAmount = parseNumberInput(props.form.loan_amount)

    if (
      !props.form.interest_type ||
      interestRatePercent === null ||
      !creationDate ||
      !maturityDate ||
      ((principalOutstanding === null || principalOutstanding <= 0) &&
        (loanAmount === null || loanAmount <= 0))
    ) {
      showToast(
        props.t("management.manualPositions.bankLoans.helpers.missingFields"),
        "warning",
      )
      return
    }

    if (
      (interestType === InterestType.VARIABLE ||
        interestType === InterestType.MIXED) &&
      parseNumberInput(props.form.euribor_rate) === null
    ) {
      showToast(
        props.t("management.manualPositions.bankLoans.helpers.missingEuribor"),
        "warning",
      )
      return
    }

    if (
      interestType === InterestType.MIXED &&
      parseNumberInput(props.form.fixed_years) === null
    ) {
      showToast(
        props.t(
          "management.manualPositions.bankLoans.helpers.missingFixedYears",
        ),
        "warning",
      )
      return
    }

    const euriborRate = parseNumberInput(props.form.euribor_rate)
    const fixedYears = parseNumberInput(props.form.fixed_years)
    const fixedInterestRate = parseNumberInput(props.form.fixed_interest_rate)

    const request: LoanCalculationRequest = {
      interest_rate: (interestRatePercent ?? 0) / 100,
      interest_type: interestType,
      start: creationDate,
      end: maturityDate,
      fixed_interest_rate:
        fixedInterestRate != null ? fixedInterestRate / 100 : undefined,
      installment_frequency: props.form.installment_frequency || undefined,
    }

    if (principalOutstanding !== null && principalOutstanding > 0) {
      request.principal_outstanding = principalOutstanding
    } else if (loanAmount !== null && loanAmount > 0) {
      request.loan_amount = loanAmount
    }

    if (
      interestType === InterestType.VARIABLE ||
      interestType === InterestType.MIXED
    ) {
      request.euribor_rate = euriborRate != null ? euriborRate / 100 : undefined
    }

    if (interestType === InterestType.MIXED && fixedYears !== null) {
      request.fixed_years = fixedYears
    }

    try {
      setIsCalculating(true)
      const result = await calculateLoan(request)

      if (
        typeof result.current_installment_payment === "number" &&
        Number.isFinite(result.current_installment_payment)
      ) {
        props.updateField(
          "current_installment",
          formatNumberInput(result.current_installment_payment, {
            maximumFractionDigits: 2,
          }),
        )
        props.clearError("current_installment")
      }

      const currentPrincipal = parseNumberInput(
        props.form.principal_outstanding,
      )
      if (
        typeof result.principal_outstanding === "number" &&
        Number.isFinite(result.principal_outstanding) &&
        (currentPrincipal === null || currentPrincipal <= 0)
      ) {
        props.updateField(
          "principal_outstanding",
          formatNumberInput(result.principal_outstanding, {
            maximumFractionDigits: 2,
          }),
        )
        props.clearError("principal_outstanding")
      }

      showToast(
        props.t(
          "management.manualPositions.bankLoans.helpers.calculationApplied",
        ),
        "success",
      )
    } catch (error) {
      console.error(error)
      showToast(
        props.t(
          "management.manualPositions.bankLoans.helpers.calculationFailed",
        ),
        "error",
      )
    } finally {
      setIsCalculating(false)
    }
  }

  return (
    <div className="md:col-span-2 rounded-lg border border-dashed border-muted p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          {props.t(
            "management.manualPositions.bankLoans.helpers.calculationHint",
          )}
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start sm:self-auto"
          disabled={isCalculating}
          onClick={handleCalculate}
        >
          {isCalculating ? (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          ) : (
            <Calculator className="mr-2 h-4 w-4" />
          )}
          {props.t(
            "management.manualPositions.bankLoans.helpers.calculateButton",
          )}
        </Button>
      </div>
    </div>
  )
}

export interface FundFormState
  extends ManualPositionFormBase, HoldingTransactionFields {
  name: string
  isin: string
  shares: string
  average_buy_price: string
  initial_investment: string
  market_value: string
  currency: string
  type: string
  asset_type: string
  portfolio_id: string
  _portfolio_label: string
  _portfolio_source: string
  _portfolio_name: string
  _portfolio_currency: string
  _last_investment_field: string
  _suggested_market_price: string
  _instrument_ticker: string
  _instrument_currency: string
  _instrument_price_value: string
  _instrument_issuer: string
  _tracker_candidate: string
  _tracker_status: "auto" | "on" | "off"
  _initial_tracker_key: string
}

export interface StockFormState
  extends ManualPositionFormBase, HoldingTransactionFields {
  name: string
  ticker: string
  isin: string
  shares: string
  average_buy_price: string
  initial_investment: string
  market_value: string
  currency: string
  type: string
  _last_investment_field: string
  // "1" once the ticker is complete: its field was left or it was picked
  _ticker_settled: string
  _suggested_market_price: string
  _instrument_currency: string
  _instrument_price_value: string
  _instrument_issuer: string
  _tracker_candidate: string
  _tracker_status: "auto" | "on" | "off"
  _initial_tracker_key: string
}

export interface CryptoFormState
  extends ManualPositionFormBase, CryptoCostFields {
  name: string
  symbol: string
  contract_address: string
  _search_query: string
  _search_mode: "symbol" | "name"
  _selected_asset: AvailableCryptoAsset | null
  _asset_details: CryptoAssetDetails | null
  _selected_platform: CryptoAssetPlatform | null
  _provider: string
  _new_entity_icon_url: string
  _net_crypto_entity_details: {
    provider_asset_id: string
    provider: string
  } | null
  _entity_type: EntityType
}

const convertPriceToCurrency = (
  price: number,
  instrumentCurrency: string | null,
  targetCurrency: string | null,
  exchangeRates: ExchangeRates | null,
) => {
  if (!Number.isFinite(price)) {
    return price
  }
  if (
    !instrumentCurrency ||
    !targetCurrency ||
    instrumentCurrency === targetCurrency
  ) {
    return price
  }
  return convertCurrency(
    price,
    instrumentCurrency,
    targetCurrency,
    exchangeRates,
  )
}

const TRACKING_SUPPORTED_CURRENCIES = ["EUR", "USD"] as const

const getTrackingCurrencyOptions = (options: string[]) => {
  const normalized = new Set(options.map(value => value.toUpperCase()))
  const filtered = TRACKING_SUPPORTED_CURRENCIES.filter(currency =>
    normalized.has(currency),
  )
  return filtered.length > 0 ? filtered : [...TRACKING_SUPPORTED_CURRENCIES]
}

const normalizeOptional = (value?: string | null) => {
  if (!value) return null
  const trimmed = value.trim()
  return trimmed.length > 0 ? trimmed : null
}

export const getFundTrackerCandidate = (form: FundFormState) => {
  const candidate = normalizeOptional(form._tracker_candidate)
  if (!candidate) {
    return null
  }

  const upperCandidate = candidate.toUpperCase()
  if (isValidIsin(upperCandidate)) {
    return upperCandidate
  }

  return candidate
}

export const getStockTrackerCandidate = (form: StockFormState) => {
  const candidate = normalizeOptional(form._tracker_candidate)
  if (!candidate) {
    return null
  }

  const upperCandidate = candidate.toUpperCase()
  if (isValidIsin(upperCandidate)) {
    return upperCandidate
  }

  return candidate
}

const deriveFundTrackerCandidate = (input: {
  isin?: string | null
  name?: string | null
  ticker?: string | null
}) => {
  const isinCandidate = normalizeOptional(input.isin)?.toUpperCase()
  if (isinCandidate && isValidIsin(isinCandidate)) {
    return isinCandidate
  }

  const nameCandidate = normalizeOptional(input.name)
  if (nameCandidate) {
    return nameCandidate
  }

  const tickerCandidate = normalizeOptional(input.ticker)?.toUpperCase()
  if (tickerCandidate) {
    return tickerCandidate
  }

  return null
}

const deriveStockTrackerCandidate = (input: {
  isin?: string | null
  ticker?: string | null
  name?: string | null
}) => {
  const isinCandidate = normalizeOptional(input.isin)?.toUpperCase()
  if (isinCandidate && isValidIsin(isinCandidate)) {
    return isinCandidate
  }

  const tickerCandidate = normalizeOptional(input.ticker)?.toUpperCase()
  if (tickerCandidate) {
    return tickerCandidate
  }

  const nameCandidate = normalizeOptional(input.name)
  if (nameCandidate) {
    return nameCandidate
  }

  return null
}

const buildInstrumentPrimaryLabel = (
  entry: InstrumentInfo,
  t: ManualFormFieldRenderProps<any>["t"],
) => {
  if (entry.name) return entry.name
  if (entry.symbol) return entry.symbol
  if (entry.isin) return entry.isin
  return t("common.notAvailable")
}

function InstrumentIssuerPreview({
  issuer,
  label,
}: {
  issuer?: string | null
  label: string
}) {
  const normalizedIssuer = issuer?.trim() ?? ""
  const iconPath = getIssuerIconPath(normalizedIssuer)
  const [failedIconPath, setFailedIconPath] = useState<string | null>(null)

  if (!normalizedIssuer) return null

  return (
    <div className="md:col-span-2 flex items-center gap-2 rounded-md border border-border/60 bg-muted/30 px-3 py-2">
      {iconPath && iconPath !== failedIconPath ? (
        <img
          src={iconPath}
          alt=""
          className="h-8 w-8 shrink-0 rounded-md object-contain"
          onError={() => setFailedIconPath(iconPath)}
        />
      ) : (
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-background">
          <Building2
            className="h-4 w-4 text-muted-foreground"
            aria-hidden="true"
          />
        </div>
      )}
      <div className="min-w-0">
        <div className="text-xs font-medium text-muted-foreground">{label}</div>
        <div className="truncate text-sm font-semibold text-foreground">
          {normalizedIssuer}
        </div>
      </div>
    </div>
  )
}

const buildInstrumentSecondaryInfo = (
  entry: InstrumentInfo,
  labels: { isin: string; ticker: string },
) => {
  const parts: string[] = []
  if (entry.isin) {
    parts.push(`${labels.isin}: ${entry.isin}`)
  }
  if (entry.symbol) {
    parts.push(`${labels.ticker}: ${entry.symbol}`)
  }
  return parts.join(" • ")
}

const formatInstrumentPriceLabel = (entry: InstrumentInfo, locale: string) => {
  if (entry.price == null) return null
  const formatted = formatNumber(entry.price, locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  })
  return formatted
}

const buildInstrumentResultKey = (entry: InstrumentInfo, index: number) => {
  const parts = [
    entry.type ?? null,
    entry.isin ? entry.isin.trim().toUpperCase() : null,
    entry.symbol ? entry.symbol.trim().toUpperCase() : null,
    entry.name ? entry.name.trim() : null,
    String(index),
  ]

  return parts.filter(Boolean).join("::")
}

type InstrumentLookupField = "ticker" | "isin" | "name"

type InstrumentLookupAttempt = {
  field: InstrumentLookupField
  value: string
}

const buildInstrumentLookupAttempts = (
  candidates: Array<{ field: InstrumentLookupField; value?: string | null }>,
) => {
  const seen = new Set<string>()
  const attempts: InstrumentLookupAttempt[] = []

  for (const candidate of candidates) {
    const rawValue = candidate.value
    if (rawValue == null) continue

    const trimmed = rawValue.trim()
    if (!trimmed) continue

    let normalized = trimmed
    if (candidate.field === "ticker" || candidate.field === "isin") {
      normalized = trimmed.toUpperCase()
    }

    if (candidate.field === "isin" && !isValidIsin(normalized)) {
      continue
    }

    const key = `${candidate.field}:${normalized}`
    if (seen.has(key)) continue

    seen.add(key)
    attempts.push({ field: candidate.field, value: normalized })
  }

  return attempts
}

const fetchInstrumentDetailsWithFallback = async (
  type: InstrumentType,
  attempts: InstrumentLookupAttempt[],
) => {
  for (const attempt of attempts) {
    const request: InstrumentDataRequest = { type }

    if (attempt.field === "ticker") {
      request.ticker = attempt.value
    } else if (attempt.field === "isin") {
      request.isin = attempt.value
    } else {
      request.name = attempt.value
    }

    try {
      const details = await getInstrumentDetails(request)
      if (details) {
        return details
      }
    } catch (error) {
      console.error("Instrument details fetch failed", error)
    }
  }

  return null
}

const mapEquityTypeToInstrumentType = (
  value?: string | null,
): InstrumentType | null => {
  if (value === EquityType.STOCK) return InstrumentType.STOCK
  if (value === EquityType.ETF) return InstrumentType.ETF
  return null
}

const mapInstrumentTypeToEquityType = (
  value?: InstrumentType | null,
): EquityType | null => {
  if (value === InstrumentType.STOCK) return EquityType.STOCK
  if (value === InstrumentType.ETF) return EquityType.ETF
  return null
}

const useInstrumentDropdown = (isOpen: boolean, onClose: () => void) => {
  const ref = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!isOpen) return

    const handlePointerDown = (event: MouseEvent | TouchEvent) => {
      if (!ref.current) return
      const target = event.target as Node | null
      if (target && !ref.current.contains(target)) {
        onClose()
      }
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose()
      }
    }

    document.addEventListener("mousedown", handlePointerDown)
    document.addEventListener("touchstart", handlePointerDown)
    document.addEventListener("keydown", handleKeyDown)

    return () => {
      document.removeEventListener("mousedown", handlePointerDown)
      document.removeEventListener("touchstart", handlePointerDown)
      document.removeEventListener("keydown", handleKeyDown)
    }
  }, [isOpen, onClose])

  return ref
}

interface FundInstrumentSearchFieldProps {
  field: "name" | "isin"
  label: string
  formProps: ManualFormFieldRenderProps<FundFormState>
}

function FundInstrumentSearchField({
  field,
  label,
  formProps,
}: FundInstrumentSearchFieldProps) {
  const { form, updateField, clearError, errors, t, locale, exchangeRates } =
    formProps
  const [results, setResults] = useState<InstrumentInfo[]>([])
  const [hasSearched, setHasSearched] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [detailsLoadingId, setDetailsLoadingId] = useState<string | null>(null)
  const dropdownLabels = {
    isin: t("management.manualPositions.funds.fields.isin"),
    ticker: t("management.manualPositions.stocks.fields.ticker"),
  }

  const inputValue = (form[field] as string) ?? ""

  useEffect(() => {
    if (field !== "name") return
    if (formProps.mode !== "edit") return

    const trackerStatus = form._tracker_status ?? "auto"
    if (trackerStatus === "off") return

    const trackerCandidate = form._tracker_candidate?.trim()
    const initialTrackerKey = form._initial_tracker_key?.trim()
    if (!trackerCandidate && !initialTrackerKey) return

    const hasInstrumentMetadata =
      Boolean(form._instrument_currency?.trim()) &&
      Boolean(form._instrument_price_value?.trim())
    if (hasInstrumentMetadata && form._instrument_issuer?.trim()) return

    const trackerLookupKey = initialTrackerKey || trackerCandidate || null

    const attempts = buildInstrumentLookupAttempts([
      { field: "ticker", value: trackerLookupKey },
      { field: "isin", value: trackerLookupKey },
      { field: "name", value: trackerLookupKey },
      { field: "ticker", value: form._instrument_ticker },
      { field: "isin", value: form.isin },
      { field: "name", value: form.name },
    ])

    if (attempts.length === 0) return

    let isActive = true

    const applyOverview = (overview: InstrumentInfo) => {
      updateField("_instrument_issuer", overview.issuer?.trim() ?? "")

      const instrumentCurrency = overview.currency
        ? overview.currency.toString().trim().toUpperCase()
        : ""
      if (instrumentCurrency) {
        updateField("_instrument_currency", instrumentCurrency)
      }

      if (!form._instrument_ticker && overview.symbol) {
        const tickerValue = overview.symbol.toString().trim().toUpperCase()
        if (tickerValue) {
          updateField("_instrument_ticker", tickerValue)
        }
      }

      const priceValue = overview.price != null ? Number(overview.price) : null

      if (priceValue != null && Number.isFinite(priceValue)) {
        updateField("_instrument_price_value", String(priceValue))

        const targetCurrency =
          form.currency?.trim().toUpperCase() || instrumentCurrency

        const priceInTarget = convertPriceToCurrency(
          priceValue,
          instrumentCurrency || null,
          targetCurrency || null,
          exchangeRates ?? null,
        )

        const formattedPrice = formatNumberInput(priceInTarget, {
          maximumFractionDigits: 6,
        })

        if (formattedPrice) {
          updateField("_suggested_market_price", formattedPrice)

          const sharesValue = parseNumberInput(form.shares)
          if (sharesValue != null && sharesValue > 0) {
            const total = priceInTarget * sharesValue
            const formattedTotal = formatNumberInput(total, {
              maximumFractionDigits: 4,
            })
            if (formattedTotal) {
              updateField("market_value", formattedTotal)
            }
          }
        }
      }

      const resolvedTracker = deriveFundTrackerCandidate({
        isin: overview.isin ?? null,
        name: overview.name ?? null,
        ticker: overview.symbol ?? null,
      })

      if (resolvedTracker) {
        if (!form._tracker_candidate?.trim()) {
          updateField("_tracker_candidate", resolvedTracker)
        }
        if (form._initial_tracker_key !== resolvedTracker) {
          updateField("_initial_tracker_key", resolvedTracker)
        }
      }
    }

    ;(async () => {
      const overview = await fetchInstrumentDetailsWithFallback(
        InstrumentType.MUTUAL_FUND,
        attempts,
      )

      if (!isActive || !overview) {
        return
      }

      applyOverview(overview)
    })()

    return () => {
      isActive = false
    }
  }, [
    exchangeRates,
    field,
    formProps.mode,
    form._initial_tracker_key,
    form._tracker_candidate,
    form._tracker_status,
    form._instrument_issuer,
    form.currency,
    form.isin,
    form.name,
    form.shares,
    updateField,
  ])

  useEffect(() => {
    setResults([])
    setHasSearched(false)
    setSearchError(null)
  }, [inputValue])

  const closeDropdown = useCallback(() => {
    setHasSearched(false)
    setSearchError(null)
    setResults([])
  }, [])

  const containerRef = useInstrumentDropdown(
    hasSearched || Boolean(searchError),
    closeDropdown,
  )

  const handleSearch = async () => {
    const normalizedValue =
      field === "isin" ? inputValue.trim().toUpperCase() : inputValue.trim()
    if (!normalizedValue || isSearching) return

    const request: InstrumentDataRequest = {
      type: InstrumentType.MUTUAL_FUND,
    }

    if (field === "name") {
      request.name = normalizedValue
    } else {
      request.isin = normalizedValue
    }

    setIsSearching(true)
    setSearchError(null)
    setHasSearched(false)

    try {
      const response = await getInstruments(request)
      const entries = response.entries ?? []
      setResults(entries)
      setHasSearched(true)
    } catch (error) {
      console.error("Instrument search failed", error)
      setSearchError(t("common.error"))
      setResults([])
      setHasSearched(true)
    } finally {
      setIsSearching(false)
    }
  }

  const handleSelect = async (entry: InstrumentInfo, index: number) => {
    if (detailsLoadingId) return

    const resultKey = buildInstrumentResultKey(entry, index)
    const detailsRequest: InstrumentDataRequest = {
      type: InstrumentType.MUTUAL_FUND,
    }

    if (entry.isin) {
      detailsRequest.isin = entry.isin
    }

    if (entry.name) {
      detailsRequest.name = entry.name
    }

    if (entry.symbol) {
      detailsRequest.ticker = entry.symbol
    }

    const applySelection = (details: InstrumentInfo | null) => {
      const resolvedName = (
        entry.name ??
        details?.name ??
        form.name ??
        ""
      ).trim()
      if (resolvedName) {
        updateField("name", resolvedName)
        clearError("name")
      }

      const resolvedIsin = (entry.isin ?? details?.isin ?? form.isin ?? "")
        .trim()
        .toUpperCase()
      if (resolvedIsin) {
        updateField("isin", resolvedIsin)
        clearError("isin")
      }

      const instrumentCurrencyRaw = (
        details?.currency ??
        entry.currency ??
        ""
      ).toString()
      const instrumentCurrency = instrumentCurrencyRaw
        ? instrumentCurrencyRaw.toUpperCase()
        : ""
      updateField("_instrument_currency", instrumentCurrency)

      const resolvedCurrencyBase = instrumentCurrency || form.currency || ""
      const resolvedCurrency = resolvedCurrencyBase
        ? resolvedCurrencyBase.toString().toUpperCase()
        : ""
      if (resolvedCurrency) {
        updateField("currency", resolvedCurrency)
        clearError("currency")
      }

      const resolvedTicker = (
        entry.symbol ??
        details?.symbol ??
        form._instrument_ticker ??
        ""
      )
        .toString()
        .trim()
        .toUpperCase()
      updateField("_instrument_ticker", resolvedTicker)
      updateField("_instrument_issuer", details?.issuer?.trim() ?? "")

      updateField("type", FundType.MUTUAL_FUND)
      clearError("type")

      const resolvedPriceValue =
        details?.price != null
          ? details.price
          : entry.price != null
            ? entry.price
            : null

      if (resolvedPriceValue != null) {
        updateField("_instrument_price_value", String(resolvedPriceValue))

        const priceInTargetCurrency = convertPriceToCurrency(
          resolvedPriceValue,
          instrumentCurrency || null,
          resolvedCurrency || null,
          exchangeRates ?? null,
        )

        const formattedPrice = formatNumberInput(priceInTargetCurrency, {
          maximumFractionDigits: 6,
        })

        if (formattedPrice) {
          updateField("_suggested_market_price", formattedPrice)

          const sharesValue = parseNumberInput(form.shares)
          if (sharesValue != null && sharesValue > 0) {
            const totalValue = sharesValue * priceInTargetCurrency
            const formattedTotal = formatNumberInput(totalValue)
            if (formattedTotal) {
              updateField("market_value", formattedTotal)
            } else {
              updateField("market_value", formattedPrice)
            }
          } else {
            updateField("market_value", formattedPrice)
          }

          clearError("market_value")
        } else {
          updateField("_suggested_market_price", "")
        }
      } else {
        updateField("_instrument_price_value", "")
        updateField("_suggested_market_price", "")
      }

      if (resolvedPriceValue != null) {
        const trackerCandidate = deriveFundTrackerCandidate({
          isin: resolvedIsin || null,
          name: resolvedName || null,
          ticker: resolvedTicker || null,
        })
        updateField("_tracker_candidate", trackerCandidate ?? "")
        updateField("_initial_tracker_key", trackerCandidate ?? "")
      } else {
        updateField("_tracker_candidate", "")
        if (form._initial_tracker_key) {
          updateField("_initial_tracker_key", "")
        }
      }
    }

    setDetailsLoadingId(resultKey)
    let details: InstrumentInfo | null = null

    try {
      details = await getInstrumentDetails(detailsRequest)
    } catch (error) {
      console.error("Instrument details fetch failed", error)
    } finally {
      setDetailsLoadingId(null)
    }

    applySelection(details)
    closeDropdown()
  }

  const disabled = !inputValue.trim() || isSearching

  return (
    <div ref={containerRef} className="space-y-1.5">
      <Label htmlFor={field}>{label}</Label>
      <div className="relative">
        <Input
          id={field}
          value={inputValue}
          onChange={event => {
            const rawValue = event.target.value
            const value = field === "isin" ? rawValue.toUpperCase() : rawValue
            updateField(field, value)
            clearError(field)
            if (form._suggested_market_price) {
              updateField("_suggested_market_price", "")
            }
            if (form._tracker_candidate) {
              updateField("_tracker_candidate", "")
            }
            if (form._instrument_currency) {
              updateField("_instrument_currency", "")
            }
            if (form._instrument_price_value) {
              updateField("_instrument_price_value", "")
            }
            if (form._instrument_issuer) {
              updateField("_instrument_issuer", "")
            }
            if (form._initial_tracker_key) {
              updateField("_initial_tracker_key", "")
              updateField("_tracker_status", "off")
            }
          }}
          onKeyDown={event => {
            if (event.key === "Enter") {
              event.preventDefault()
              handleSearch()
            }
          }}
          className={cn("pr-10", field === "isin" && "font-mono")}
        />
        <button
          type="button"
          className="absolute inset-y-0 right-2 flex items-center justify-center rounded-md p-1 text-muted-foreground transition hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
          onClick={handleSearch}
          disabled={disabled}
          title={t("common.search")}
        >
          {isSearching ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Search className="h-4 w-4" />
          )}
        </button>
        <AnimatedPopup
          open={hasSearched || Boolean(searchError)}
          onClose={closeDropdown}
          className="absolute left-0 right-0 top-full z-30 mt-2 overflow-hidden rounded-md border border-border bg-popover shadow-lg"
        >
          {searchError ? (
            <p className="px-3 py-2 text-xs text-red-600 dark:text-red-400">
              {searchError}
            </p>
          ) : results.length > 0 ? (
            <div className="max-h-60 overflow-y-auto py-1">
              {results.map((entry, index) => {
                const resultKey = buildInstrumentResultKey(entry, index)
                const waiting = detailsLoadingId === resultKey
                const priceLabel = formatInstrumentPriceLabel(entry, locale)
                const secondaryInfo = buildInstrumentSecondaryInfo(
                  entry,
                  dropdownLabels,
                )
                return (
                  <button
                    key={resultKey}
                    type="button"
                    className="flex w-full flex-col gap-1 px-3 py-2 text-left transition hover:bg-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                    onClick={() => handleSelect(entry, index)}
                    disabled={Boolean(detailsLoadingId)}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">
                        {buildInstrumentPrimaryLabel(entry, t)}
                      </span>
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        {entry.currency && (
                          <span>{entry.currency.toUpperCase()}</span>
                        )}
                        {priceLabel && <span>{priceLabel}</span>}
                        {waiting && (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        )}
                      </div>
                    </div>
                    {secondaryInfo && (
                      <p className="text-xs text-muted-foreground">
                        {secondaryInfo}
                      </p>
                    )}
                  </button>
                )
              })}
            </div>
          ) : (
            <p className="px-3 py-2 text-xs text-muted-foreground">
              {t("common.noOptionsFound")}
            </p>
          )}
        </AnimatedPopup>
      </div>
      {errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {errors[field]}
        </p>
      )}
    </div>
  )
}

interface StockInstrumentSearchFieldProps {
  field: "name" | "ticker" | "isin"
  label: string
  formProps: ManualFormFieldRenderProps<StockFormState>
}

function StockInstrumentSearchField({
  field,
  label,
  formProps,
}: StockInstrumentSearchFieldProps) {
  const { form, updateField, clearError, errors, t, locale, exchangeRates } =
    formProps
  const [results, setResults] = useState<InstrumentInfo[]>([])
  const [hasSearched, setHasSearched] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [detailsLoadingId, setDetailsLoadingId] = useState<string | null>(null)
  const dropdownLabels = {
    isin: t("management.manualPositions.stocks.fields.isin"),
    ticker: t("management.manualPositions.stocks.fields.ticker"),
  }

  const inputValue = (form[field] as string) ?? ""
  const selectedInstrumentType = mapEquityTypeToInstrumentType(form.type)

  useEffect(() => {
    if (field !== "name") return
    if (formProps.mode !== "edit") return

    const trackerStatus = form._tracker_status ?? "auto"
    if (trackerStatus === "off") return

    const trackerCandidate = form._tracker_candidate?.trim()
    const initialTrackerKey = form._initial_tracker_key?.trim()
    if (!trackerCandidate && !initialTrackerKey) return

    const hasInstrumentMetadata =
      Boolean(form._instrument_currency?.trim()) &&
      Boolean(form._instrument_price_value?.trim())
    if (hasInstrumentMetadata && form._instrument_issuer?.trim()) return

    const instrumentType =
      mapEquityTypeToInstrumentType(form.type) ?? InstrumentType.STOCK

    const trackerLookupKey = initialTrackerKey || trackerCandidate || null

    const attempts = buildInstrumentLookupAttempts([
      { field: "ticker", value: trackerLookupKey },
      { field: "isin", value: trackerLookupKey },
      { field: "name", value: trackerLookupKey },
      { field: "ticker", value: form.ticker },
      { field: "isin", value: form.isin },
      { field: "name", value: form.name },
    ])

    if (attempts.length === 0) return

    let isActive = true

    const applyOverview = (overview: InstrumentInfo) => {
      updateField("_instrument_issuer", overview.issuer?.trim() ?? "")

      const instrumentCurrency = overview.currency
        ? overview.currency.toString().trim().toUpperCase()
        : ""
      if (instrumentCurrency) {
        updateField("_instrument_currency", instrumentCurrency)
      }

      const priceValue = overview.price != null ? Number(overview.price) : null

      if (priceValue != null && Number.isFinite(priceValue)) {
        updateField("_instrument_price_value", String(priceValue))

        const targetCurrency =
          form.currency?.trim().toUpperCase() || instrumentCurrency

        const priceInTarget = convertPriceToCurrency(
          priceValue,
          instrumentCurrency || null,
          targetCurrency || null,
          exchangeRates ?? null,
        )

        const formattedPrice = formatNumberInput(priceInTarget, {
          maximumFractionDigits: 6,
        })

        if (formattedPrice) {
          updateField("_suggested_market_price", formattedPrice)

          const sharesValue = parseNumberInput(form.shares)
          if (sharesValue != null && sharesValue > 0) {
            const total = priceInTarget * sharesValue
            const formattedTotal = formatNumberInput(total, {
              maximumFractionDigits: 4,
            })
            if (formattedTotal) {
              updateField("market_value", formattedTotal)
            }
          }
        }
      }

      const resolvedTracker = deriveStockTrackerCandidate({
        isin: overview.isin ?? null,
        name: overview.name ?? null,
        ticker: overview.symbol ?? null,
      })

      if (resolvedTracker) {
        if (!form._tracker_candidate?.trim()) {
          updateField("_tracker_candidate", resolvedTracker)
        }
        if (form._initial_tracker_key !== resolvedTracker) {
          updateField("_initial_tracker_key", resolvedTracker)
        }
      }
    }

    ;(async () => {
      const overview = await fetchInstrumentDetailsWithFallback(
        instrumentType,
        attempts,
      )

      if (!isActive || !overview) {
        return
      }

      applyOverview(overview)
    })()

    return () => {
      isActive = false
    }
  }, [
    exchangeRates,
    field,
    formProps.mode,
    form._initial_tracker_key,
    form._tracker_candidate,
    form._tracker_status,
    form._instrument_issuer,
    form.currency,
    form.isin,
    form.name,
    form.shares,
    form.ticker,
    form.type,
    updateField,
  ])

  useEffect(() => {
    setResults([])
    setHasSearched(false)
    setSearchError(null)
  }, [inputValue, form.type])

  const closeDropdown = useCallback(() => {
    setHasSearched(false)
    setSearchError(null)
    setResults([])
  }, [])

  const containerRef = useInstrumentDropdown(
    hasSearched || Boolean(searchError),
    closeDropdown,
  )

  const handleSearch = async () => {
    const query = inputValue.trim()
    if (!query || isSearching || !selectedInstrumentType) return

    const trimmedValue = inputValue.trim()
    if (!trimmedValue) return

    const request: InstrumentDataRequest = {
      type: selectedInstrumentType,
    }

    if (field === "name") {
      request.name = trimmedValue
    } else if (field === "ticker") {
      request.ticker = trimmedValue.toUpperCase()
    } else {
      request.isin = trimmedValue.toUpperCase()
    }

    setIsSearching(true)
    setSearchError(null)
    setHasSearched(false)

    try {
      const response = await getInstruments(request)
      const entries = response.entries ?? []
      setResults(entries)
      setHasSearched(true)
    } catch (error) {
      console.error("Instrument search failed", error)
      setSearchError(t("common.error"))
      setResults([])
      setHasSearched(true)
    } finally {
      setIsSearching(false)
    }
  }

  const handleSelect = async (entry: InstrumentInfo, index: number) => {
    if (detailsLoadingId) return

    const requestType = entry.type ?? selectedInstrumentType
    const resultKey = buildInstrumentResultKey(entry, index)
    const detailsRequest: InstrumentDataRequest = {
      type: requestType ?? InstrumentType.STOCK,
    }

    if (entry.isin) {
      detailsRequest.isin = entry.isin
    }
    if (entry.name) {
      detailsRequest.name = entry.name
    }
    if (entry.symbol) {
      detailsRequest.ticker = entry.symbol
    }

    const applySelection = (details: InstrumentInfo | null) => {
      const resolvedName = (
        entry.name ??
        details?.name ??
        form.name ??
        ""
      ).trim()
      if (resolvedName) {
        updateField("name", resolvedName)
        clearError("name")
      }

      const resolvedTicker = (
        entry.symbol ??
        details?.symbol ??
        form.ticker ??
        ""
      )
        .trim()
        .toUpperCase()
      if (resolvedTicker) {
        updateField("ticker", resolvedTicker)
        updateField("_ticker_settled", "1")
        clearError("ticker")
      }

      const resolvedIsin = (entry.isin ?? details?.isin ?? form.isin ?? "")
        .trim()
        .toUpperCase()
      if (resolvedIsin) {
        updateField("isin", resolvedIsin)
        clearError("isin")
      }

      const instrumentCurrencyRaw = (
        details?.currency ??
        entry.currency ??
        ""
      ).toString()
      const instrumentCurrency = instrumentCurrencyRaw
        ? instrumentCurrencyRaw.toUpperCase()
        : ""
      updateField("_instrument_currency", instrumentCurrency)

      const resolvedCurrencyBase = instrumentCurrency || form.currency || ""
      const resolvedCurrency = resolvedCurrencyBase
        ? resolvedCurrencyBase.toString().toUpperCase()
        : ""
      if (resolvedCurrency) {
        updateField("currency", resolvedCurrency)
        clearError("currency")
      }

      updateField("_instrument_issuer", details?.issuer?.trim() ?? "")

      const mappedType = mapInstrumentTypeToEquityType(
        details?.type ?? entry.type ?? requestType ?? null,
      )
      if (mappedType) {
        updateField("type", mappedType)
        clearError("type")
      }

      const resolvedPriceValue =
        details?.price != null
          ? details.price
          : entry.price != null
            ? entry.price
            : null

      if (resolvedPriceValue != null) {
        const storedInstrumentPrice = formatNumberInput(resolvedPriceValue, {
          maximumFractionDigits: 6,
        })
        updateField("_instrument_price_value", storedInstrumentPrice)

        const priceInTargetCurrency = convertPriceToCurrency(
          resolvedPriceValue,
          instrumentCurrency || null,
          resolvedCurrency || null,
          exchangeRates ?? null,
        )

        const formattedPrice = formatNumberInput(priceInTargetCurrency, {
          maximumFractionDigits: 6,
        })

        if (formattedPrice) {
          updateField("_suggested_market_price", formattedPrice)

          const sharesValue = parseNumberInput(form.shares)
          if (sharesValue != null && sharesValue > 0) {
            const totalValue = sharesValue * priceInTargetCurrency
            const formattedTotal = formatNumberInput(totalValue)
            if (formattedTotal) {
              updateField("market_value", formattedTotal)
            } else {
              updateField("market_value", formattedPrice)
            }
          } else {
            updateField("market_value", formattedPrice)
          }

          clearError("market_value")
        } else {
          updateField("_suggested_market_price", "")
        }
      } else {
        updateField("_instrument_price_value", "")
        updateField("_suggested_market_price", "")
      }

      if (resolvedPriceValue != null) {
        const trackerCandidate = deriveStockTrackerCandidate({
          isin: resolvedIsin || null,
          ticker: resolvedTicker || null,
          name: resolvedName || null,
        })
        updateField("_tracker_candidate", trackerCandidate ?? "")
      } else {
        updateField("_tracker_candidate", "")
      }
    }

    setDetailsLoadingId(resultKey)
    let details: InstrumentInfo | null = null

    try {
      details = await getInstrumentDetails(detailsRequest)
    } catch (error) {
      console.error("Instrument details fetch failed", error)
    } finally {
      setDetailsLoadingId(null)
    }

    applySelection(details)
    closeDropdown()
  }

  const disabled =
    !inputValue.trim() ||
    isSearching ||
    !selectedInstrumentType ||
    !!detailsLoadingId

  return (
    <div ref={containerRef} className="space-y-1.5">
      <Label htmlFor={field}>{label}</Label>
      <div className="relative">
        <Input
          id={field}
          value={inputValue}
          onChange={event => {
            const rawValue = event.target.value
            const value =
              field === "ticker" || field === "isin"
                ? rawValue.toUpperCase()
                : rawValue
            updateField(field, value)
            clearError(field)
            // a ticker being typed is not looked up until it is complete
            if (field === "ticker" && form._ticker_settled) {
              updateField("_ticker_settled", "")
            }
            if (form._suggested_market_price) {
              updateField("_suggested_market_price", "")
            }
            if (form._tracker_candidate) {
              updateField("_tracker_candidate", "")
            }
            if (form._instrument_currency) {
              updateField("_instrument_currency", "")
            }
            if (form._instrument_price_value) {
              updateField("_instrument_price_value", "")
            }
            if (form._instrument_issuer) {
              updateField("_instrument_issuer", "")
            }
            if (form._initial_tracker_key) {
              updateField("_initial_tracker_key", "")
              updateField("_tracker_status", "off")
            }
          }}
          onBlur={() => {
            if (field === "ticker" && !form._ticker_settled) {
              updateField("_ticker_settled", "1")
            }
          }}
          onKeyDown={event => {
            if (event.key === "Enter") {
              event.preventDefault()
              handleSearch()
            }
          }}
          className={cn("pr-10", field === "isin" && "font-mono")}
        />
        <button
          type="button"
          className="absolute inset-y-0 right-2 flex items-center justify-center rounded-md p-1 text-muted-foreground transition hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
          onClick={handleSearch}
          disabled={disabled}
          title={t("common.search")}
        >
          {isSearching ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Search className="h-4 w-4" />
          )}
        </button>
        <AnimatedPopup
          open={hasSearched || Boolean(searchError)}
          onClose={closeDropdown}
          className="absolute left-0 right-0 top-full z-30 mt-2 overflow-hidden rounded-md border border-border bg-popover shadow-lg"
        >
          {searchError ? (
            <p className="px-3 py-2 text-xs text-red-600 dark:text-red-400">
              {searchError}
            </p>
          ) : results.length > 0 ? (
            <div className="max-h-60 overflow-y-auto py-1">
              {results.map((entry, index) => {
                const resultKey = buildInstrumentResultKey(entry, index)
                const waiting = detailsLoadingId === resultKey
                const priceLabel = formatInstrumentPriceLabel(entry, locale)
                const secondaryInfo = buildInstrumentSecondaryInfo(
                  entry,
                  dropdownLabels,
                )
                return (
                  <button
                    key={resultKey}
                    type="button"
                    className="flex w-full flex-col gap-1 px-3 py-2 text-left transition hover:bg-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                    onClick={() => handleSelect(entry, index)}
                    disabled={Boolean(detailsLoadingId)}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">
                        {buildInstrumentPrimaryLabel(entry, t)}
                      </span>
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        {entry.currency && (
                          <span>{entry.currency.toUpperCase()}</span>
                        )}
                        {priceLabel && <span>{priceLabel}</span>}
                        {waiting && (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        )}
                      </div>
                    </div>
                    {secondaryInfo && (
                      <p className="text-xs text-muted-foreground">
                        {secondaryInfo}
                      </p>
                    )}
                  </button>
                )
              })}
            </div>
          ) : (
            <p className="px-3 py-2 text-xs text-muted-foreground">
              {t("common.noOptionsFound")}
            </p>
          )}
        </AnimatedPopup>
      </div>
      {errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {errors[field]}
        </p>
      )}
    </div>
  )
}

const SLOW_CRYPTO_SEARCH_MS = 2000

interface CryptoSearchFieldProps {
  field: "symbol" | "name"
  label: string
  formProps: ManualFormFieldRenderProps<CryptoFormState>
  onAssetSelected: (details: CryptoAssetDetails, provider: string) => void
}

function CryptoSearchField({
  field,
  label,
  formProps,
  onAssetSelected,
}: CryptoSearchFieldProps) {
  const { form, updateField, clearError, errors, t } = formProps
  const [results, setResults] = useState<AvailableCryptoAsset[]>([])
  const [hasSearched, setHasSearched] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [isSlowSearch, setIsSlowSearch] = useState(false)
  const [isLoadingMore, setIsLoadingMore] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [detailsLoadingId, setDetailsLoadingId] = useState<string | null>(null)
  const [searchPage, setSearchPage] = useState(1)
  const [searchLimit] = useState(25)
  const [searchTotal, setSearchTotal] = useState(0)
  const [dropdownStyle, setDropdownStyle] = useState<React.CSSProperties>({})
  const inputRef = useRef<HTMLInputElement>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)
  const resultsContainerRef = useRef<HTMLDivElement>(null)
  const activeRequestId = useRef(0)

  const inputValue = (form[field] as string) ?? ""
  const isLocked = Boolean(form._selected_asset)
  const containerRef = useRef<HTMLDivElement>(null)

  const closeDropdown = useCallback(() => {
    setHasSearched(false)
    setSearchError(null)
    setResults([])
    setSearchPage(1)
    setSearchTotal(0)
  }, [])

  useEffect(() => {
    if ((hasSearched || searchError) && inputRef.current) {
      const rect = inputRef.current.getBoundingClientRect()
      setDropdownStyle({
        top: rect.bottom + 8,
        left: rect.left,
        width: rect.width,
      })
    }
  }, [hasSearched, searchError, results])

  useEffect(() => {
    const isOpen = hasSearched || Boolean(searchError)
    if (!isOpen) return

    const handlePointerDown = (event: MouseEvent | TouchEvent) => {
      const target = event.target as Node | null
      if (!target) return

      const isInsideContainer = containerRef.current?.contains(target)
      const isInsideDropdown = dropdownRef.current?.contains(target)

      if (!isInsideContainer && !isInsideDropdown) {
        closeDropdown()
      }
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeDropdown()
      }
    }

    document.addEventListener("mousedown", handlePointerDown)
    document.addEventListener("touchstart", handlePointerDown)
    document.addEventListener("keydown", handleKeyDown)

    return () => {
      document.removeEventListener("mousedown", handlePointerDown)
      document.removeEventListener("touchstart", handlePointerDown)
      document.removeEventListener("keydown", handleKeyDown)
    }
  }, [hasSearched, searchError, closeDropdown])

  useEffect(() => {
    setResults([])
    setHasSearched(false)
    setSearchError(null)
    setSearchPage(1)
    setSearchTotal(0)
  }, [inputValue])

  useEffect(() => {
    if (!isSearching) return
    const timer = setTimeout(() => setIsSlowSearch(true), SLOW_CRYPTO_SEARCH_MS)
    return () => {
      clearTimeout(timer)
      setIsSlowSearch(false)
    }
  }, [isSearching])

  const fetchPage = useCallback(
    async (page: number, mode: "replace" | "append") => {
      const trimmed = inputValue.trim()
      if (!trimmed) return

      const requestId = ++activeRequestId.current
      try {
        const queryBase =
          field === "symbol" ? { symbol: trimmed } : { name: trimmed }
        const response = await getCryptoAssets({
          ...queryBase,
          page,
          limit: searchLimit,
        })
        if (requestId !== activeRequestId.current) return

        updateField("_provider" as keyof CryptoFormState, response.provider)
        setSearchPage(response.page)
        setSearchTotal(response.total)
        setHasSearched(true)

        setResults(prev =>
          mode === "append" ? [...prev, ...response.assets] : response.assets,
        )
      } catch (err) {
        if (requestId !== activeRequestId.current) return
        console.error("Crypto asset search failed", err)
        setSearchError(
          t(
            (err as ApiErrorException)?.code === "CRYPTO_ASSETS_UNAVAILABLE"
              ? "management.manualPositions.crypto.helpers.listUnavailable"
              : "common.somethingWentWrong",
          ),
        )
        setResults([])
        setHasSearched(true)
        setSearchTotal(0)
      }
    },
    [field, inputValue, searchLimit, t, updateField],
  )

  const handleSearch = useCallback(async () => {
    const trimmed = inputValue.trim()
    if (!trimmed || isSearching) return

    setIsSearching(true)
    setSearchError(null)
    setHasSearched(false)

    activeRequestId.current += 1

    try {
      await fetchPage(1, "replace")
    } catch {
      // handled in fetchPage
    } finally {
      setIsSearching(false)
    }
  }, [fetchPage, inputValue, isSearching])

  const hasMore = searchTotal > 0 && searchPage * searchLimit < searchTotal

  const handleLoadMore = useCallback(async () => {
    if (isSearching || isLoadingMore || searchError) return
    if (!hasMore) return

    setIsLoadingMore(true)
    try {
      await fetchPage(searchPage + 1, "append")
    } finally {
      setIsLoadingMore(false)
    }
  }, [fetchPage, hasMore, isLoadingMore, isSearching, searchError, searchPage])

  const handleScroll = useCallback(() => {
    const el = resultsContainerRef.current
    if (!el) return

    const thresholdPx = 24
    const distanceToBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    if (distanceToBottom <= thresholdPx) {
      void handleLoadMore()
    }
  }, [handleLoadMore])

  const handleSelectAsset = useCallback(
    async (asset: AvailableCryptoAsset) => {
      const loadingId = `${asset.provider_id}::${asset.symbol}`
      setDetailsLoadingId(loadingId)

      try {
        // the one that listed it, which is not always the same
        const provider = asset.provider || form._provider || "COINGECKO"
        const details = await getCryptoAssetDetails(asset.provider_id, provider)
        onAssetSelected(details, provider)
        closeDropdown()
      } catch (err) {
        console.error("Failed to get crypto asset details", err)
        setSearchError(t("common.somethingWentWrong"))
      } finally {
        setDetailsLoadingId(null)
      }
    },
    [form._provider, onAssetSelected, closeDropdown, t],
  )

  const disabled = !inputValue.trim() || isSearching || !!detailsLoadingId

  return (
    <div ref={containerRef} className="space-y-1.5">
      <Label htmlFor={field}>{label}</Label>
      <div className="relative">
        <Input
          ref={inputRef}
          id={field}
          value={inputValue}
          disabled={isLocked}
          onChange={e => {
            const value =
              field === "symbol" ? e.target.value.toUpperCase() : e.target.value
            updateField(field, value)
            clearError(field)
          }}
          onKeyDown={e => {
            if (e.key === "Enter") {
              e.preventDefault()
              handleSearch()
            }
          }}
          className="pr-10"
        />
        {!isLocked && (
          <button
            type="button"
            className="absolute inset-y-0 right-2 flex items-center justify-center rounded-md p-1 text-muted-foreground transition hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
            onClick={handleSearch}
            disabled={disabled}
            title={t("common.search")}
          >
            {isSearching ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Search className="h-4 w-4" />
            )}
          </button>
        )}
        {createPortal(
          <AnimatedPopup
            ref={dropdownRef}
            open={hasSearched || Boolean(searchError)}
            onClose={closeDropdown}
            className="fixed z-[99999] overflow-hidden rounded-md border border-border bg-popover shadow-lg"
            style={dropdownStyle}
          >
            {searchError ? (
              <p className="px-3 py-2 text-xs text-red-600 dark:text-red-400">
                {searchError}
              </p>
            ) : results.length > 0 ? (
              <div
                ref={resultsContainerRef}
                className="max-h-60 overflow-y-auto py-1"
                onScroll={handleScroll}
              >
                {results.map((asset, index) => {
                  const key = `${asset.provider_id}::${asset.symbol}::${index}`
                  const isLoadingDetails =
                    detailsLoadingId === `${asset.provider_id}::${asset.symbol}`
                  return (
                    <button
                      key={key}
                      type="button"
                      className="flex w-full flex-col gap-1 px-3 py-2 text-left transition hover:bg-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                      onClick={() => handleSelectAsset(asset)}
                      disabled={Boolean(detailsLoadingId)}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium">{asset.name}</span>
                        <div className="flex items-center gap-2 text-xs text-muted-foreground">
                          <span>{asset.symbol.toUpperCase()}</span>
                          {asset.platforms.length > 0 && (
                            <span>• {asset.platforms.length} platform(s)</span>
                          )}
                          {isLoadingDetails && (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          )}
                        </div>
                      </div>
                    </button>
                  )
                })}
                {(isLoadingMore || hasMore) && (
                  <div className="flex items-center justify-center px-3 py-2 text-xs text-muted-foreground">
                    {isLoadingMore ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <span>{t("common.loading")}</span>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <p className="px-3 py-2 text-xs text-muted-foreground">
                {t("common.noOptionsFound")}
              </p>
            )}
          </AnimatedPopup>,
          document.body,
        )}
      </div>
      {isSlowSearch && (
        <p role="status" className="text-xs text-muted-foreground">
          {t("management.manualPositions.crypto.helpers.slowSearch")}
        </p>
      )}
      {errors[field] && (
        <p className="text-xs text-red-600 dark:text-red-400 mt-1">
          {errors[field]}
        </p>
      )}
    </div>
  )
}

interface CryptoAssetSearchFieldProps {
  formProps: ManualFormFieldRenderProps<CryptoFormState>
}

function CryptoAssetSearchField({ formProps }: CryptoAssetSearchFieldProps) {
  const {
    form,
    updateField,
    clearError,
    errors,
    t,
    locale,
    defaultCurrency,
    entityOptions,
    currencyOptions,
    mode,
    exchangeRates,
  } = formProps

  const assetDetails = form._asset_details as CryptoAssetDetails | null
  const selectedPlatform = form._selected_platform as CryptoAssetPlatform | null
  const isLocked = Boolean(form._selected_asset)
  const isEditing = mode === "edit"

  useEffect(() => {
    if (!isLocked) void preloadCryptoAssets()
  }, [isLocked])

  const platformEntitySignatureRef = useRef<string | null>(null)
  const entitySignature = useMemo(() => {
    if (form.entity_mode === "new") {
      return `new:${(form.new_entity_name ?? "").trim().toLowerCase()}`
    }
    return `select:${form.entity_id || ""}`
  }, [form.entity_id, form.entity_mode, form.new_entity_name])

  const investmentCurrencyCode = cryptoTradeCurrency(form, defaultCurrency)

  const investmentCurrencySymbol = investmentCurrencyCode
    ? getCurrencySymbol(investmentCurrencyCode)
    : ""

  const handleSelectPlatform = useCallback(
    (platform: CryptoAssetPlatform, providerOverride?: string) => {
      updateField(
        "_selected_platform" as keyof CryptoFormState,
        platform as any,
      )
      updateField("contract_address", platform.contract_address || "")

      if (platform.related_entity_id) {
        const existingEntity = entityOptions.find(
          e => e.id === platform.related_entity_id,
        )
        if (existingEntity) {
          platformEntitySignatureRef.current = `select:${existingEntity.id}`
          updateField("entity_mode", "select")
          updateField("entity_id", existingEntity.id)
          updateField("new_entity_name", "")
          updateField("_new_entity_icon_url", "")
          updateField(
            "_net_crypto_entity_details" as keyof CryptoFormState,
            null as any,
          )
          updateField(
            "_entity_type" as keyof CryptoFormState,
            existingEntity.type as any,
          )
          return
        }
      }

      const normalizedPlatformName = platform.name.trim().toLowerCase()
      const existingByName = entityOptions.find(
        e => e.name?.trim().toLowerCase() === normalizedPlatformName,
      )
      if (existingByName) {
        platformEntitySignatureRef.current = `select:${existingByName.id}`
        updateField("entity_mode", "select")
        updateField("entity_id", existingByName.id)
        updateField("new_entity_name", "")
        updateField("_new_entity_icon_url", "")
        updateField(
          "_net_crypto_entity_details" as keyof CryptoFormState,
          null as any,
        )
        updateField(
          "_entity_type" as keyof CryptoFormState,
          existingByName.type as any,
        )
        return
      }

      platformEntitySignatureRef.current = `new:${platform.name.trim().toLowerCase()}`
      updateField("entity_mode", "new")
      updateField("entity_id", "")
      updateField("new_entity_name", platform.name)
      updateField("_new_entity_icon_url", platform.icon_url || "")
      const provider = providerOverride || form._provider || "COINGECKO"
      updateField(
        "_net_crypto_entity_details" as keyof CryptoFormState,
        {
          provider_asset_id: platform.provider_id,
          provider,
        } as any,
      )
      updateField(
        "_entity_type" as keyof CryptoFormState,
        EntityType.CRYPTO_EXCHANGE as any,
      )
      clearError("entity_id")
      clearError("new_entity_name" as keyof CryptoFormState)
    },
    [entityOptions, form._provider, updateField, clearError],
  )

  useEffect(() => {
    if (!selectedPlatform) {
      platformEntitySignatureRef.current = null
      return
    }

    const expectedSignature = platformEntitySignatureRef.current
    if (!expectedSignature) {
      platformEntitySignatureRef.current = entitySignature
      return
    }

    if (entitySignature === expectedSignature) {
      return
    }

    updateField("_selected_platform" as keyof CryptoFormState, null as any)
    updateField("contract_address", "")
    updateField(
      "_net_crypto_entity_details" as keyof CryptoFormState,
      null as any,
    )
    platformEntitySignatureRef.current = null
  }, [entitySignature, selectedPlatform, updateField])

  const handleAssetSelected = useCallback(
    (details: CryptoAssetDetails, provider: string) => {
      updateField(
        "_selected_asset" as keyof CryptoFormState,
        {
          provider_id: details.provider_id,
          symbol: details.symbol,
          name: details.name,
          platforms: details.platforms,
        } as any,
      )
      updateField("_asset_details" as keyof CryptoFormState, details as any)
      updateField("_provider" as keyof CryptoFormState, provider)
      updateField("name", details.name)
      updateField("symbol", details.symbol.toUpperCase())

      if (details.platforms.length === 1) {
        const platform = details.platforms[0]
        const hasEntityAlreadySelected = Boolean(
          form.entity_id || form.new_entity_name,
        )

        if (!isEditing && !hasEntityAlreadySelected) {
          handleSelectPlatform(platform, provider)
        } else {
          updateField("contract_address", platform.contract_address || "")
          updateField(
            "_selected_platform" as keyof CryptoFormState,
            platform as any,
          )
        }
      } else {
        updateField("contract_address", "")
        updateField("_selected_platform" as keyof CryptoFormState, null as any)
      }

      clearError("name")
      clearError("symbol")
    },
    [
      updateField,
      clearError,
      form.entity_id,
      form.new_entity_name,
      handleSelectPlatform,
      isEditing,
    ],
  )

  const handleClearSelection = useCallback(() => {
    updateField("_selected_asset" as keyof CryptoFormState, null as any)
    updateField("_asset_details" as keyof CryptoFormState, null as any)
    updateField("_selected_platform" as keyof CryptoFormState, null as any)
    updateField("name", "")
    updateField("symbol", "")
    updateField("contract_address", "")
    updateField("_new_entity_icon_url", "")
    updateField(
      "_net_crypto_entity_details" as keyof CryptoFormState,
      null as any,
    )
    platformEntitySignatureRef.current = null
  }, [updateField])

  const quote = useMemo(
    () => cryptoUnitPrice(assetDetails?.price, defaultCurrency),
    [assetDetails, defaultCurrency],
  )
  const unitPrice = quote?.price ?? null

  const marketValue = useMemo(() => {
    if (unitPrice == null || !form.amount) return null
    const amount = parseNumberInput(form.amount)
    if (amount === null || amount <= 0) return null
    return amount * unitPrice
  }, [unitPrice, form.amount])

  const cost = cryptoCost(form)
  const fromLots = lotsDriveTotals(form as unknown as HoldingTransactionFields)
  const holdingForm = asHoldingForm(form, defaultCurrency)

  // totals typed by hand are no longer the ones of the purchases
  const ownTotals = () => {
    if (form._purchase_lots) updateField("_lots_drive_totals", "0")
  }
  const typeAmount = (value: string) => {
    updateField("amount", value)
    // what was paid stays when only the amount is put right
    if (!form._last_investment_field) {
      if (form.initial_investment.trim()) {
        updateField("_last_investment_field", "initial")
      } else if (form.average_buy_price.trim()) {
        updateField("_last_investment_field", "average")
      }
    }
    ownTotals()
    clearError("amount")
  }
  const typeCost = (
    field: "initial_investment" | "average_buy_price",
    last: "initial" | "average",
    other: "initial_investment" | "average_buy_price",
    value: string,
  ) => {
    updateField(field, value)
    updateField("_last_investment_field", value.trim() ? last : "")
    if (!value.trim()) updateField(other, "")
    ownTotals()
    clearError("initial_investment")
    clearError("average_buy_price")
    clearError("investment_currency")
  }
  const updateHoldingField = (
    field: keyof typeof holdingForm,
    value: string,
  ) => {
    if (field === "shares") updateField("amount", value)
    // its value follows its quote and its trades follow its cost currency
    else if (field !== "market_value" && field !== "currency")
      updateField(field as keyof CryptoFormState, value)
  }

  const instrument: PriceInstrument | null = assetDetails
    ? {
        productType: ProductType.CRYPTO,
        currency: investmentCurrencyCode,
        name: assetDetails.name,
        provider: form._provider || assetDetails.provider,
        providerId: assetDetails.provider_id,
        currentPrice: quote
          ? tryConvertCurrency(
              quote.price,
              quote.currency,
              investmentCurrencyCode,
              exchangeRates,
            )
          : null,
      }
    : null

  return (
    <div className="space-y-4">
      {!isLocked && (
        <div className="grid gap-4 sm:grid-cols-2">
          <CryptoSearchField
            field="symbol"
            label={t("management.manualPositions.crypto.fields.symbol")}
            formProps={formProps}
            onAssetSelected={handleAssetSelected}
          />
          <CryptoSearchField
            field="name"
            label={t("management.manualPositions.crypto.fields.name")}
            formProps={formProps}
            onAssetSelected={handleAssetSelected}
          />
        </div>
      )}

      {isLocked && assetDetails && (
        <div className="rounded-lg border bg-muted/50 p-4 space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              {assetDetails.icon_url && (
                <img
                  src={assetDetails.icon_url}
                  alt={assetDetails.name}
                  className="h-10 w-10 rounded-full"
                  onError={e => {
                    ;(e.target as HTMLImageElement).style.display = "none"
                  }}
                />
              )}
              <div>
                <p className="font-semibold">{assetDetails.name}</p>
                <p className="text-sm text-muted-foreground">
                  {assetDetails.symbol.toUpperCase()}
                </p>
                {form.contract_address && (
                  <p className="max-w-[14rem] truncate font-mono text-xs text-muted-foreground">
                    {form.contract_address}
                  </p>
                )}
              </div>
            </div>
            {!isEditing && (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                onClick={handleClearSelection}
                title={t("common.clear")}
              >
                <X className="h-4 w-4" />
              </Button>
            )}
          </div>

          {!isEditing && assetDetails.platforms.length > 0 && (
            <div className="space-y-2">
              <Label className="text-xs text-muted-foreground">
                {t("management.manualPositions.crypto.helpers.selectPlatform")}
              </Label>
              <div className="flex flex-wrap gap-2">
                {assetDetails.platforms.map((platform, idx) => {
                  const isSelected =
                    selectedPlatform?.provider_id === platform.provider_id
                  const existingEntity = platform.related_entity_id
                    ? entityOptions.find(
                        e => e.id === platform.related_entity_id,
                      )
                    : null
                  return (
                    <button
                      key={`${platform.provider_id}-${idx}`}
                      type="button"
                      aria-pressed={isSelected}
                      className={`flex items-center gap-2 px-3 py-1.5 rounded-full border text-sm transition-colors ${
                        isSelected
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border hover:border-primary/50"
                      }`}
                      onClick={() => handleSelectPlatform(platform)}
                    >
                      {platform.icon_url && (
                        <img
                          src={platform.icon_url}
                          alt={platform.name}
                          className="h-4 w-4 rounded-full"
                          onError={e => {
                            ;(e.target as HTMLImageElement).style.display =
                              "none"
                          }}
                        />
                      )}
                      <span>{platform.name}</span>
                      {existingEntity && (
                        <Badge
                          variant="secondary"
                          className="text-[0.6rem] px-1"
                        >
                          {t(
                            "management.manualPositions.crypto.helpers.existing",
                          )}
                        </Badge>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {isLocked && (
        <div className="grid gap-4 sm:grid-cols-2">
          {renderEntityField(
            isEditing
              ? ({ ...formProps, canEditEntity: false } as any)
              : formProps,
          )}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="amount">
            {t("management.manualPositions.crypto.fields.amount")}
          </Label>
          <DecimalInput
            id="amount"
            className={cn(fromLots && DERIVED_INPUT_CLASS)}
            readOnly={fromLots}
            value={form.amount}
            onStringChange={typeAmount}
          />
          {fromLots && (
            <p className="text-xs text-muted-foreground">
              {t("management.manualPositions.holdings.purchases.fromPurchases")}
            </p>
          )}
          {errors.amount && (
            <p className="text-xs text-red-600 dark:text-red-400">
              {errors.amount}
            </p>
          )}
        </div>

        {renderSelectInput<CryptoFormState>(
          "investment_currency",
          t("management.manualPositions.crypto.fields.investmentCurrency"),
          formProps,
          currencyOptions.map(value => ({ value, label: value })),
        )}

        <div className="space-y-1.5">
          <Label htmlFor="initial_investment">
            {t("management.manualPositions.crypto.fields.initialInvestment")}
            <span className="text-muted-foreground ml-1 text-xs">
              ({t("common.optional")})
            </span>
          </Label>
          <div className="relative">
            <DecimalInput
              id="initial_investment"
              className={cn(
                investmentCurrencySymbol && "pr-10",
                fromLots && DERIVED_INPUT_CLASS,
              )}
              readOnly={fromLots}
              value={cost.initial}
              onStringChange={value =>
                typeCost(
                  "initial_investment",
                  "initial",
                  "average_buy_price",
                  value,
                )
              }
            />
            {investmentCurrencySymbol && (
              <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                {investmentCurrencySymbol}
              </span>
            )}
          </div>
          {errors.initial_investment && (
            <p className="text-xs text-red-600 dark:text-red-400">
              {errors.initial_investment}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="average_buy_price">
            {t("management.manualPositions.crypto.fields.averageBuyPrice")}
            <span className="text-muted-foreground ml-1 text-xs">
              ({t("common.optional")})
            </span>
          </Label>
          <div className="relative">
            <DecimalInput
              id="average_buy_price"
              className={cn(
                investmentCurrencySymbol && "pr-10",
                fromLots && DERIVED_INPUT_CLASS,
              )}
              readOnly={fromLots}
              value={
                form._last_investment_field
                  ? cost.average
                  : averageInput(parseNumberInput(cost.average))
              }
              onStringChange={value =>
                typeCost(
                  "average_buy_price",
                  "average",
                  "initial_investment",
                  value,
                )
              }
            />
            {investmentCurrencySymbol && (
              <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                {investmentCurrencySymbol}
              </span>
            )}
          </div>
          {errors.average_buy_price && (
            <p className="text-xs text-red-600 dark:text-red-400">
              {errors.average_buy_price}
            </p>
          )}
        </div>
      </div>

      {/* a coin picked from the list brings its own contract */}
      {!isLocked && (
        <div className="space-y-1.5">
          <Label htmlFor="contract_address">
            {t("management.manualPositions.crypto.fields.contractAddress")}
            <span className="text-muted-foreground ml-1 text-xs">
              ({t("common.optional")})
            </span>
          </Label>
          <Input
            id="contract_address"
            value={form.contract_address}
            onChange={e => {
              updateField("contract_address", e.target.value)
            }}
          />
        </div>
      )}

      <HoldingFormTransactions
        form={holdingForm}
        updateField={updateHoldingField}
        errors={{ ...errors, shares: errors.amount }}
        productType={ProductType.CRYPTO}
        trackingActive
        symbol={form.symbol}
        instrument={instrument}
      />

      {unitPrice != null && (
        <div className="rounded-md border bg-muted/30 px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <div>
              <span className="text-muted-foreground">
                {t("management.manualPositions.crypto.helpers.unitPrice")}:{" "}
              </span>
              <span className="font-semibold">
                {formatUnitPrice(
                  unitPrice,
                  locale,
                  quote?.currency ?? defaultCurrency,
                )}
              </span>
            </div>
            {marketValue != null && (
              <div>
                <span className="text-muted-foreground">
                  {t("management.manualPositions.crypto.helpers.marketValue")}
                  :{" "}
                </span>
                <span className="font-semibold text-primary">
                  {formatNumber(marketValue, locale, {
                    style: "currency",
                    currency: quote?.currency ?? defaultCurrency,
                  })}
                </span>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

const manualPositionConfigs: ManualPositionConfigMap = {
  bankAccounts: {
    assetKey: "bankAccounts",
    productType: ProductType.ACCOUNT,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<Account>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.ACCOUNT] as
            { entries?: Account[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(account => {
            if (!isManualSource(account)) return
            result.push({
              ...account,
              localId: account.id || `${entity.id}-account-${account.name}`,
              originalId: account.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      type: AccountType.CHECKING,
      currency: defaultCurrency,
      total: "",
      iban: "",
      interest: "",
      retained: "",
      pending_transfers: "",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      total: formatNumberInput(draft.total ?? 0),
      iban: draft.iban ?? "",
      interest:
        draft.interest != null ? formatNumberInput(draft.interest * 100) : "",
      retained: draft.retained != null ? formatNumberInput(draft.retained) : "",
      pending_transfers:
        draft.pending_transfers != null
          ? formatNumberInput(draft.pending_transfers)
          : "",
    }),
    buildEntryFromForm: (form, { previous }) => {
      const total = parseNumberInput(form.total)
      if (total === null) return null
      const interestPercent = parseNumberInput(form.interest)
      const retained = parseNumberInput(form.retained)
      const pending = parseNumberInput(form.pending_transfers)
      const entry: Account = {
        id: previous?.id || previous?.originalId || "",
        total,
        currency: form.currency,
        type: form.type as AccountType,
        name: form.name.trim() || null,
        iban: form.iban.trim() || null,
        interest: interestPercent !== null ? interestPercent / 100 : null,
        retained: retained,
        pending_transfers: pending,
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.type) errors.type = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      const total = parseNumberInput(form.total)
      if (total === null || total < 0) errors.total = numberFieldError(t)
      const interest = form.interest.trim()
      if (interest && parseNumberInput(interest) === null)
        errors.interest = numberFieldError(t)
      const retained = form.retained.trim()
      if (retained && parseNumberInput(retained) === null)
        errors.retained = numberFieldError(t)
      const pending = form.pending_transfers.trim()
      if (pending && parseNumberInput(pending) === null)
        errors.pending_transfers = numberFieldError(t)
      return errors
    },
    renderFormFields: props => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderSelectInput(
          "type",
          props.t("management.manualPositions.bankAccounts.fields.type"),
          props,
          Object.values(AccountType).map(value => ({
            value,
            label:
              props.t(`enums.accountType.${value}`) ||
              value.charAt(0) + value.slice(1).toLowerCase(),
          })),
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderTextInput(
          "total",
          props.t("management.manualPositions.bankAccounts.fields.total"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "interest",
          props.t("management.manualPositions.bankAccounts.fields.interest"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 5, step: 0.05 },
          },
        )}
        {renderTextInput(
          "retained",
          props.t("management.manualPositions.bankAccounts.fields.retained"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "pending_transfers",
          props.t(
            "management.manualPositions.bankAccounts.fields.pendingTransfers",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "iban",
          props.t("management.manualPositions.bankAccounts.fields.iban"),
          props,
          {
            helperText: props.t(
              "management.manualPositions.bankAccounts.helpers.ibanRecommendation",
            ),
            inputClassName: "font-mono",
            autoUpperCase: true,
          },
        )}
      </div>
    ),
    getDisplayName: draft => draft.name ?? draft.iban ?? draft.entityName,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name || "—"}</span>
          <Badge variant="secondary">
            {helpers.t(`enums.accountType.${draft.type}`) || draft.type}
          </Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.total, draft.currency)}
        </div>
        {draft.iban && (
          <div className="text-xs text-muted-foreground">{draft.iban}</div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      total: draft.total,
      iban: draft.iban ?? "",
      interest: draft.interest ?? null,
      retained: draft.retained ?? null,
      pending_transfers: draft.pending_transfers ?? null,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name ?? null,
      type: draft.type,
      currency: draft.currency,
      total: draft.total,
      iban: draft.iban ?? null,
      interest: draft.interest ?? null,
      retained: draft.retained ?? null,
      pending_transfers: draft.pending_transfers ?? null,
    }),
  },
  bankCards: {
    assetKey: "bankCards",
    productType: ProductType.CARD,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<Card>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.CARD] as
            { entries?: Card[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(card => {
            if (!isManualSource(card)) return
            result.push({
              ...card,
              localId: card.id || `${entity.id}-card-${card.name}`,
              originalId: card.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      type: CardType.DEBIT,
      currency: defaultCurrency,
      used: "",
      limit: "",
      ending: "",
      related_account: "",
      active: "true",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      used: formatNumberInput(draft.used ?? 0),
      limit: draft.limit != null ? formatNumberInput(draft.limit) : "",
      ending: draft.ending ?? "",
      related_account: draft.related_account ?? "",
      active: draft.active ? "true" : "false",
    }),
    buildEntryFromForm: (form, { previous }) => {
      const used = parseNumberInput(form.used)
      if (used === null) return null
      const limit = parseNumberInput(form.limit)
      const entry: Card = {
        id: previous?.id || previous?.originalId || "",
        currency: form.currency,
        type: form.type as CardType,
        used,
        active: form.active !== "false",
        limit: limit,
        name: form.name.trim() || null,
        ending: form.ending.trim() || null,
        related_account: form.related_account.trim() || null,
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.type) errors.type = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      const used = parseNumberInput(form.used)
      if (used === null || used < 0) errors.used = numberFieldError(t)
      const limit = form.limit.trim()
      if (limit && parseNumberInput(limit) === null)
        errors.limit = numberFieldError(t)
      return errors
    },
    renderFormFields: props => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderBadgeSelector(
          "type",
          props.t("management.manualPositions.bankCards.fields.type"),
          props,
          Object.values(CardType).map(value => ({
            value,
            label: props.t(`enums.cardType.${value}`) || value,
          })),
        )}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "used",
          props.t("management.manualPositions.bankCards.fields.used"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "limit",
          props.t("management.manualPositions.bankCards.fields.limit"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "ending",
          props.t("management.manualPositions.bankCards.fields.ending"),
          props,
          { inputClassName: "font-mono" },
        )}
        {(() => {
          const entitySelected = !!props.form.entity_id
          const options = props.accountOptions?.(props.form.entity_id) ?? []
          return options.length > 0
            ? renderSelectInput(
                "related_account",
                props.t(
                  "management.manualPositions.bankCards.fields.relatedAccount",
                ),
                props,
                options,
                { disabled: !entitySelected, selectClassName: "font-mono" },
              )
            : renderTextInput(
                "related_account",
                props.t(
                  "management.manualPositions.bankCards.fields.relatedAccount",
                ),
                props,
                { disabled: !entitySelected, inputClassName: "font-mono" },
              )
        })()}
        <div className="space-y-1.5">
          <Label htmlFor="active">
            {props.t("management.manualPositions.bankCards.fields.active")}
          </Label>
          <div className="flex items-center gap-2 min-h-[2.5rem] py-1">
            <Switch
              id="active"
              checked={props.form.active !== "false"}
              onCheckedChange={checked => {
                props.updateField("active" as any, checked ? "true" : "false")
              }}
            />
            <span className="text-sm text-muted-foreground">
              {props.form.active !== "false"
                ? props.t("common.enabled")
                : props.t("common.disabled")}
            </span>
          </div>
        </div>
      </div>
    ),
    getDisplayName: draft => draft.name ?? draft.ending ?? draft.entityName,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name || "—"}</span>
          <Badge variant="secondary">
            {helpers.t(`enums.cardType.${draft.type}`) || draft.type}
          </Badge>
          <Badge variant="outline">
            {helpers.t(
              draft.active
                ? "management.manualPositions.bankCards.summary.active"
                : "management.manualPositions.bankCards.summary.inactive",
            )}
          </Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.used, draft.currency)}
        </div>
        {draft.limit != null && (
          <div className="text-xs text-muted-foreground">
            {helpers.formatCurrency(draft.limit, draft.currency)}
          </div>
        )}
        {draft.ending && (
          <div className="text-xs text-muted-foreground">
            •••• {draft.ending}
          </div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      used: draft.used,
      limit: draft.limit ?? null,
      ending: draft.ending ?? "",
      related_account: draft.related_account ?? "",
      active: draft.active,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name ?? null,
      type: draft.type,
      currency: draft.currency,
      used: draft.used,
      limit: draft.limit ?? null,
      ending: draft.ending ?? null,
      related_account: draft.related_account ?? null,
      active: draft.active,
    }),
  },
  bankLoans: {
    assetKey: "bankLoans",
    productType: ProductType.LOAN,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<Loan>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.LOAN] as
            { entries?: Loan[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(loan => {
            if (!isManualSource(loan)) return
            result.push({
              ...loan,
              localId: loan.id || `${entity.id}-loan-${loan.name}`,
              originalId: loan.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      type: LoanType.STANDARD,
      currency: defaultCurrency,
      loan_amount: "",
      interest_rate: "",
      current_installment: "",
      principal_outstanding: "",
      interest_type: InterestType.FIXED,
      installment_frequency: "MONTHLY",
      fixed_interest_rate: "",
      euribor_rate: "",
      fixed_years: "",
      creation: "",
      maturity: "",
      track_loan: "true",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      loan_amount: formatNumberInput(draft.loan_amount ?? 0),
      interest_rate:
        draft.interest_rate != null
          ? formatNumberInput(
              Math.round(draft.interest_rate * 100 * 10000) / 10000,
            )
          : "",
      current_installment: formatNumberInput(draft.current_installment ?? 0),
      principal_outstanding: formatNumberInput(
        draft.principal_outstanding ?? 0,
      ),
      interest_type: draft.interest_type,
      installment_frequency: draft.installment_frequency ?? "MONTHLY",
      fixed_interest_rate:
        draft.fixed_interest_rate != null
          ? formatNumberInput(
              Math.round(draft.fixed_interest_rate * 100 * 10000) / 10000,
            )
          : "",
      euribor_rate:
        draft.euribor_rate != null
          ? formatNumberInput(
              Math.round(draft.euribor_rate * 100 * 10000) / 10000,
            )
          : "",
      fixed_years:
        draft.fixed_years != null
          ? formatNumberInput(draft.fixed_years, {
              maximumFractionDigits: 0,
            })
          : "",
      creation: draft.creation ?? "",
      maturity: draft.maturity ?? "",
      track_loan: (draft as any).manual_data?.track ? "true" : "",
    }),
    buildEntryFromForm: (form, { previous }) => {
      const loanAmount = parseNumberInput(form.loan_amount)
      const interestRatePercent = parseNumberInput(form.interest_rate)
      const currentInstallment = parseNumberInput(form.current_installment)
      const principalOutstanding = parseNumberInput(form.principal_outstanding)
      const interestType = form.interest_type as InterestType

      if (
        loanAmount === null ||
        interestRatePercent === null ||
        currentInstallment === null ||
        principalOutstanding === null
      ) {
        return null
      }

      const requiresEuribor =
        interestType === InterestType.VARIABLE ||
        interestType === InterestType.MIXED
      const euriborPercent = requiresEuribor
        ? parseNumberInput(form.euribor_rate)
        : null
      if (requiresEuribor && euriborPercent === null) {
        return null
      }

      const requiresFixedYears = interestType === InterestType.MIXED
      const fixedYearsValue = requiresFixedYears
        ? parseNumberInput(form.fixed_years)
        : null
      if (requiresFixedYears && fixedYearsValue === null) {
        return null
      }

      const fixedInterestRatePercent =
        interestType === InterestType.MIXED
          ? parseNumberInput(form.fixed_interest_rate)
          : null

      const creationDate = normalizeDateInput(form.creation)
      const maturityDate = normalizeDateInput(form.maturity)
      if (!creationDate || !maturityDate) {
        return null
      }

      const entry: Loan = {
        id: previous?.id || previous?.originalId || "",
        type: form.type as LoanType,
        currency: form.currency,
        current_installment: currentInstallment,
        interest_rate: interestRatePercent / 100,
        loan_amount: loanAmount,
        next_payment_date: previous?.next_payment_date ?? null,
        principal_outstanding: principalOutstanding,
        principal_paid: null,
        interest_type: interestType,
        installment_frequency:
          (form.installment_frequency as InstallmentFrequency) ||
          InstallmentFrequency.MONTHLY,
        fixed_interest_rate:
          fixedInterestRatePercent != null
            ? fixedInterestRatePercent / 100
            : null,
        euribor_rate: requiresEuribor ? (euriborPercent ?? 0) / 100 : null,
        fixed_years: requiresFixedYears
          ? (fixedYearsValue ?? previous?.fixed_years ?? null)
          : null,
        name: form.name.trim() || null,
        creation: creationDate,
        maturity: maturityDate,
        unpaid: previous?.unpaid ?? null,
        manual_data:
          form.track_loan && form.interest_type === InterestType.FIXED
            ? { track: true }
            : null,
        source: DataSource.MANUAL,
      }

      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.type) errors.type = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.interest_type) errors.interest_type = requiredField(t)
      const loanAmount = parseNumberInput(form.loan_amount)
      if (loanAmount === null || loanAmount <= 0)
        errors.loan_amount = numberFieldError(t)
      const interestRate = parseNumberInput(form.interest_rate)
      if (interestRate === null) errors.interest_rate = numberFieldError(t)
      const currentInstallment = parseNumberInput(form.current_installment)
      if (currentInstallment === null)
        errors.current_installment = numberFieldError(t)
      const outstanding = parseNumberInput(form.principal_outstanding)
      if (outstanding === null)
        errors.principal_outstanding = numberFieldError(t)
      const interestType = form.interest_type as InterestType
      if (
        (interestType === InterestType.VARIABLE ||
          interestType === InterestType.MIXED) &&
        parseNumberInput(form.euribor_rate) === null
      ) {
        errors.euribor_rate = numberFieldError(t)
      }
      if (
        interestType === InterestType.MIXED &&
        parseNumberInput(form.fixed_years) === null
      ) {
        errors.fixed_years = numberFieldError(t)
      }
      if (interestType === InterestType.MIXED) {
        const fixedRate = parseNumberInput(form.fixed_interest_rate)
        if (fixedRate === null || fixedRate <= 0) {
          errors.fixed_interest_rate = numberFieldError(t)
        }
      }
      if (!normalizeDateInput(form.creation)) {
        errors.creation = requiredField(t)
      }
      if (!normalizeDateInput(form.maturity)) {
        errors.maturity = requiredField(t)
      }
      return errors
    },
    renderFormFields: props => {
      const loanProps = props as ManualFormFieldRenderProps<BankLoanFormState>
      const showEuriborField =
        props.form.interest_type === InterestType.VARIABLE ||
        props.form.interest_type === InterestType.MIXED
      const showFixedYearsField =
        props.form.interest_type === InterestType.MIXED
      const showFixedInterestRateField =
        props.form.interest_type === InterestType.MIXED

      return (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {renderEntityField(props)}
          {renderBadgeSelector(
            "type",
            props.t("management.manualPositions.bankLoans.fields.type"),
            props,
            Object.values(LoanType).map(value => ({
              value,
              label: props.t(`enums.loanType.${value}`) || value,
              icon:
                value === LoanType.MORTGAGE ? (
                  <Home className="h-3 w-3" />
                ) : (
                  <User className="h-3 w-3" />
                ),
            })),
          )}
          {renderTextInput(
            "name",
            props.t("management.manualPositions.shared.name"),
            props,
          )}
          {renderSelectInput(
            "currency",
            props.t("management.manualPositions.shared.currency"),
            props,
            props.currencyOptions.map(value => ({ value, label: value })),
          )}
          {renderTextInput(
            "loan_amount",
            props.t("management.manualPositions.bankLoans.fields.loanAmount"),
            props,
            {
              type: "number",
              step: "0.01",
              inputMode: "decimal",
              suffix: props.form.currency
                ? getCurrencySymbol(props.form.currency)
                : undefined,
            },
          )}
          {renderTextInput(
            "interest_rate",
            props.t("management.manualPositions.bankLoans.fields.interestRate"),
            props,
            {
              type: "number",
              step: "0.01",
              inputMode: "decimal",
              suffix: "%",
              slider: { min: 0, max: 10, step: 0.05 },
            },
          )}
          {renderBadgeSelector(
            "interest_type",
            props.t("management.manualPositions.bankLoans.fields.interestType"),
            props,
            Object.values(InterestType).map(value => ({
              value,
              label: props.t(`enums.interestType.${value}`) || value,
            })),
          )}
          {renderBadgeSelector(
            "installment_frequency",
            props.t(
              "management.manualPositions.bankLoans.fields.installmentFrequency",
            ),
            props,
            [
              {
                value: InstallmentFrequency.WEEKLY,
                label: props.t("enums.installmentFrequency.WEEKLY"),
              },
              ...(props.form.installment_frequency ===
              InstallmentFrequency.BIWEEKLY
                ? [
                    {
                      value: InstallmentFrequency.BIWEEKLY,
                      label: props.t("enums.installmentFrequency.BIWEEKLY"),
                    },
                  ]
                : []),
              ...(props.form.installment_frequency ===
              InstallmentFrequency.SEMIMONTHLY
                ? [
                    {
                      value: InstallmentFrequency.SEMIMONTHLY,
                      label: props.t("enums.installmentFrequency.SEMIMONTHLY"),
                    },
                  ]
                : []),
              {
                value: InstallmentFrequency.MONTHLY,
                label: props.t("enums.installmentFrequency.MONTHLY"),
              },
              {
                value: InstallmentFrequency.BIMONTHLY,
                label: props.t("enums.installmentFrequency.BIMONTHLY"),
              },
              {
                value: InstallmentFrequency.QUARTERLY,
                label: props.t("enums.installmentFrequency.QUARTERLY"),
              },
              {
                value: InstallmentFrequency.SEMIANNUAL,
                label: props.t("enums.installmentFrequency.SEMIANNUAL"),
              },
              {
                value: InstallmentFrequency.YEARLY,
                label: props.t("enums.installmentFrequency.YEARLY"),
              },
            ],
          )}
          {showEuriborField && <EuriborSuggestField {...loanProps} />}
          {showFixedYearsField &&
            renderTextInput(
              "fixed_years",
              props.t("management.manualPositions.bankLoans.fields.fixedYears"),
              props,
              {
                type: "number",
                step: "1",
                inputMode: "numeric",
                slider: { min: 1, max: 30 },
              },
            )}
          {showFixedInterestRateField &&
            renderTextInput(
              "fixed_interest_rate",
              props.t(
                "management.manualPositions.bankLoans.fields.fixedInterestRate",
              ),
              props,
              {
                type: "number",
                step: "0.01",
                inputMode: "decimal",
                suffix: "%",
                slider: { min: 0, max: 10, step: 0.05 },
              },
            )}
          {renderDateInput(
            "creation",
            props.t("management.manualPositions.bankLoans.fields.creation"),
            props,
          )}
          {renderDateInput(
            "maturity",
            props.t("management.manualPositions.bankLoans.fields.maturity"),
            props,
            { yearShortcutsFrom: "creation" },
          )}
          {renderTextInput(
            "current_installment",
            props.t(
              "management.manualPositions.bankLoans.fields.currentInstallment",
            ),
            props,
            {
              type: "number",
              step: "0.01",
              inputMode: "decimal",
              suffix: props.form.currency
                ? getCurrencySymbol(props.form.currency)
                : undefined,
            },
          )}
          {renderTextInput(
            "principal_outstanding",
            props.t(
              "management.manualPositions.bankLoans.fields.principalOutstanding",
            ),
            props,
            {
              type: "number",
              step: "0.01",
              inputMode: "decimal",
              suffix: props.form.currency
                ? getCurrencySymbol(props.form.currency)
                : undefined,
            },
          )}
          <LoanCalculationHelper {...loanProps} />
        </div>
      )
    },
    getDisplayName: draft => draft.name ?? draft.entityName,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name || "—"}</span>
          <Badge variant="secondary">
            {helpers.t(`enums.loanType.${draft.type}`) || draft.type}
          </Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.loan_amount, draft.currency)}
        </div>
        <div className="text-xs text-muted-foreground">
          {draft.interest_rate != null
            ? helpers.t(
                "management.manualPositions.bankLoans.summary.interest",
                { rate: (draft.interest_rate * 100).toFixed(2) },
              )
            : ""}
        </div>
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name ?? "",
      type: draft.type,
      currency: draft.currency,
      loan_amount: draft.loan_amount,
      interest_rate: draft.interest_rate,
      current_installment: draft.current_installment,
      principal_outstanding: draft.principal_outstanding,
      interest_type: draft.interest_type,
      installment_frequency: draft.installment_frequency ?? null,
      fixed_interest_rate: draft.fixed_interest_rate ?? null,
      euribor_rate: draft.euribor_rate ?? null,
      fixed_years: draft.fixed_years ?? null,
      creation: draft.creation ?? "",
      maturity: draft.maturity ?? "",
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      type: draft.type,
      currency: draft.currency,
      loan_amount: draft.loan_amount,
      interest_rate: draft.interest_rate,
      current_installment: draft.current_installment,
      principal_outstanding: draft.principal_outstanding,
      principal_paid: draft.principal_paid,
      interest_type: draft.interest_type,
      installment_frequency: draft.installment_frequency ?? null,
      fixed_interest_rate: draft.fixed_interest_rate ?? null,
      next_payment_date: draft.next_payment_date ?? null,
      creation: draft.creation ?? null,
      maturity: draft.maturity ?? null,
      name: draft.name ?? null,
      euribor_rate: draft.euribor_rate ?? null,
      fixed_years: draft.fixed_years ?? null,
      unpaid: draft.unpaid ?? null,
      manual_data:
        draft.manual_data?.track && draft.interest_type === InterestType.FIXED
          ? { track: true }
          : null,
    }),
  },
  bankCredits: {
    assetKey: "bankCredits",
    productType: ProductType.CREDIT,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<CreditDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.CREDIT] as
            { entries?: CreditDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(credit => {
            if (!isManualSource(credit)) return
            result.push({
              ...credit,
              localId: credit.id || `${entity.id}-credit-${credit.name}`,
              originalId: credit.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }): CreditFormState => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      currency: defaultCurrency,
      credit_limit: "",
      drawn_amount: "",
      interest_rate: "",
      name: "",
      pledged_amount: "",
      creation: "",
    }),
    draftToForm: (
      draft: ManualPositionDraft<CreditDetail>,
    ): CreditFormState => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      currency: draft.currency,
      credit_limit: formatNumberInput(draft.credit_limit ?? 0),
      drawn_amount: formatNumberInput(draft.drawn_amount ?? 0),
      interest_rate:
        draft.interest_rate != null
          ? formatNumberInput(
              Math.round(draft.interest_rate * 100 * 10000) / 10000,
            )
          : "",
      name: draft.name ?? "",
      pledged_amount:
        draft.pledged_amount != null
          ? formatNumberInput(draft.pledged_amount)
          : "",
      creation: draft.creation ?? "",
    }),
    buildEntryFromForm: (
      form: CreditFormState,
      { previous }: { previous?: ManualPositionDraft<CreditDetail> },
    ) => {
      const creditLimit = parseNumberInput(form.credit_limit)
      const drawnAmount = parseNumberInput(form.drawn_amount)
      const interestRatePercent = parseNumberInput(form.interest_rate)

      if (
        creditLimit === null ||
        drawnAmount === null ||
        interestRatePercent === null
      ) {
        return null
      }

      const pledgedAmount = form.pledged_amount.trim()
        ? parseNumberInput(form.pledged_amount)
        : null
      const creationDate = form.creation.trim()
        ? normalizeDateInput(form.creation)
        : null

      const entry: CreditDetail = {
        id: previous?.id || previous?.originalId || "",
        currency: form.currency,
        credit_limit: creditLimit,
        drawn_amount: drawnAmount,
        interest_rate: interestRatePercent / 100,
        name: form.name.trim() || null,
        pledged_amount: pledgedAmount,
        creation: creationDate,
        source: DataSource.MANUAL,
      }

      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form: CreditFormState, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.currency) errors.currency = requiredField(t)
      const creditLimit = parseNumberInput(form.credit_limit)
      if (creditLimit === null || creditLimit <= 0)
        errors.credit_limit = numberFieldError(t)
      const drawnAmount = parseNumberInput(form.drawn_amount)
      if (drawnAmount === null) errors.drawn_amount = numberFieldError(t)
      const interestRate = parseNumberInput(form.interest_rate)
      if (interestRate === null) errors.interest_rate = numberFieldError(t)
      if (form.pledged_amount.trim()) {
        const pledged = parseNumberInput(form.pledged_amount)
        if (pledged === null) errors.pledged_amount = numberFieldError(t)
      }
      if (form.creation.trim() && !normalizeDateInput(form.creation)) {
        errors.creation = invalidDateError(t)
      }
      return errors
    },
    renderFormFields: (props: ManualFormFieldRenderProps<CreditFormState>) => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "credit_limit",
          props.t("management.manualPositions.bankCredits.fields.creditLimit"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "drawn_amount",
          props.t("management.manualPositions.bankCredits.fields.drawnAmount"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "interest_rate",
          props.t("management.manualPositions.bankCredits.fields.interestRate"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 25, step: 0.1 },
          },
        )}
        {renderTextInput(
          "pledged_amount",
          props.t(
            "management.manualPositions.bankCredits.fields.pledgedAmount",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderDateInput(
          "creation",
          props.t("management.manualPositions.bankCredits.fields.creation"),
          props,
        )}
      </div>
    ),
    getDisplayName: (draft: ManualPositionDraft<CreditDetail>) =>
      draft.name ?? draft.entityName,
    renderDraftSummary: (
      draft: ManualPositionDraft<CreditDetail>,
      helpers: RenderSummaryHelpers,
    ) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name || "—"}</span>
          <Badge
            variant="secondary"
            className="bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-400"
          >
            {helpers.t("enums.productType.CREDIT")}
          </Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.drawn_amount, draft.currency)} /{" "}
          {helpers.formatCurrency(draft.credit_limit, draft.currency)}
        </div>
        <div className="text-xs text-muted-foreground">
          {draft.interest_rate != null
            ? helpers.t(
                "management.manualPositions.bankCredits.summary.interest",
                { rate: (draft.interest_rate * 100).toFixed(2) },
              )
            : ""}
        </div>
      </div>
    ),
    normalizeDraftForCompare: (draft: ManualPositionDraft<CreditDetail>) => ({
      entityId: draft.entityId,
      currency: draft.currency,
      credit_limit: draft.credit_limit,
      drawn_amount: draft.drawn_amount,
      interest_rate: draft.interest_rate,
      name: draft.name ?? "",
      pledged_amount: draft.pledged_amount ?? null,
      creation: draft.creation ?? "",
    }),
    toPayloadEntry: (draft: ManualPositionDraft<CreditDetail>) => ({
      id: draft.id || draft.originalId,
      currency: draft.currency,
      credit_limit: draft.credit_limit,
      drawn_amount: draft.drawn_amount,
      interest_rate: draft.interest_rate,
      name: draft.name ?? null,
      pledged_amount: draft.pledged_amount ?? null,
      creation: draft.creation ?? null,
    }),
  },
  fundPortfolios: {
    assetKey: "fundPortfolios",
    productType: ProductType.FUND_PORTFOLIO,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<FundPortfolio>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []

        // Collect account entries across ALL positions for this entity
        // (the linked account may be in a REAL position while the portfolio is MANUAL)
        const accountEntries: Account[] = []
        entityPositions.forEach(ep => {
          const ap = ep.products[ProductType.ACCOUNT] as
            { entries?: Account[] } | undefined
          if (ap?.entries) accountEntries.push(...ap.entries)
        })

        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[
            ProductType.FUND_PORTFOLIO
          ] as { entries?: FundPortfolio[] } | undefined

          const entries = product?.entries ?? []
          entries.forEach(portfolio => {
            if (!isManualSource(portfolio)) return
            let resolvedAccountId = portfolio.account_id ?? null

            if (portfolio.account && accountEntries.length > 0) {
              const targetIban = portfolio.account.iban?.trim().toUpperCase()
              const targetName = portfolio.account.name?.trim().toLowerCase()

              const matchedAccount = accountEntries.find(account => {
                if (account.type !== AccountType.FUND_PORTFOLIO) return false
                if (!account.id) return false

                const accountIban = account.iban?.trim().toUpperCase()
                if (!targetIban || !accountIban || accountIban !== targetIban) {
                  return false
                }

                const accountName = account.name?.trim().toLowerCase()
                if (targetName && accountName) {
                  return accountName === targetName
                }

                return true
              })

              if (matchedAccount?.id) {
                resolvedAccountId = matchedAccount.id
              }
            }

            result.push({
              ...portfolio,
              account_id: resolvedAccountId,
              localId:
                portfolio.id || `${entity.id}-portfolio-${portfolio.name}`,
              originalId: portfolio.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency, entityId }) => ({
      entity_id: entityId ?? "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      currency: defaultCurrency,
      related_account: "",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      currency: draft.currency ?? "",
      related_account: draft.account_id ?? "",
    }),
    buildEntryFromForm: (form, { previous }) => {
      if (!form.name.trim()) return null
      const entry: FundPortfolio = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        currency: form.currency,
        initial_investment: previous?.initial_investment ?? null,
        market_value: previous?.market_value ?? null,
        account_id: form.related_account?.trim() || null,
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      return errors
    },
    renderFormFields: props => {
      const accountOptions = props.accountOptions?.(props.form.entity_id)

      return (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {renderEntityField(props)}
          {renderTextInput(
            "name",
            props.t("management.manualPositions.fundPortfolios.fields.name"),
            props,
          )}
          {renderSelectInput(
            "currency",
            props.t("management.manualPositions.shared.currency"),
            props,
            props.currencyOptions.map(value => ({ value, label: value })),
          )}
          <div className="space-y-1.5">
            <Label htmlFor="related_account">
              {props.t(
                "management.manualPositions.fundPortfolios.fields.relatedAccount",
              )}
            </Label>
            {accountOptions && accountOptions.length > 0 ? (
              <select
                id="related_account"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={props.form.related_account ?? ""}
                onChange={event => {
                  props.updateField("related_account", event.target.value)
                  props.clearError("related_account")
                }}
              >
                <option value="">{props.t("common.selectOptions")}</option>
                {accountOptions.map(option => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-xs text-muted-foreground">
                {props.t(
                  "management.manualPositions.fundPortfolios.helpers.accountRecommendation",
                )}
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              {props.t(
                "management.manualPositions.fundPortfolios.helpers.accountHint",
              )}
            </p>
          </div>
        </div>
      )
    },
    getDisplayName: draft => draft.name ?? draft.entityName,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name || "—"}</span>
          {draft.currency && (
            <Badge variant="secondary" className="text-xs">
              {draft.currency}
            </Badge>
          )}
        </div>
        {draft.related_account && (
          <span className="text-xs text-muted-foreground">
            {helpers.t(
              "management.manualPositions.fundPortfolios.summary.relatedAccount",
            )}
            : {draft.related_account}
          </span>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      ...draft,
      related_account: draft.related_account ?? null,
    }),
    toPayloadEntry: draft => {
      const resolvedId = (() => {
        const rawId = typeof draft.id === "string" ? draft.id.trim() : ""
        if (rawId) return rawId
        const rawOriginalId =
          typeof draft.originalId === "string" ? draft.originalId.trim() : ""
        if (rawOriginalId) return rawOriginalId
        return draft.localId
      })()

      return {
        id: resolvedId,
        name: draft.name ?? null,
        currency: draft.currency ?? null,
        initial_investment: draft.initial_investment ?? null,
        market_value: draft.market_value ?? null,
        account_id: draft.account_id ?? null,
        source: draft.source ?? DataSource.MANUAL,
      }
    },
  },
  funds: {
    assetKey: "funds",
    productType: ProductType.FUND,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<FundDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.FUND] as
            { entries?: FundDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(fund => {
            if (!isManualSource(fund)) return
            result.push({
              ...fund,
              localId: fund.id || `${entity.id}-fund-${fund.isin || fund.name}`,
              originalId: fund.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => {
      const form: FundFormState = {
        entity_id: "",
        entity_mode: "select",
        new_entity_name: "",
        name: "",
        isin: "",
        shares: "",
        average_buy_price: "",
        initial_investment: "",
        market_value: "",
        currency: defaultCurrency,
        type: FundType.MUTUAL_FUND,
        asset_type: "",
        portfolio_id: "",
        _portfolio_label: "",
        _portfolio_source: "",
        _portfolio_name: "",
        _portfolio_currency: "",
        _last_investment_field: "",
        _suggested_market_price: "",
        _instrument_ticker: "",
        _instrument_currency: "",
        _instrument_price_value: "",
        _instrument_issuer: "",
        _tracker_candidate: "",
        _tracker_status: "auto",
        _initial_tracker_key: "",
        ...holdingFormDefaults(),
      }
      return form
    },
    draftToForm: draft => {
      const form: FundFormState = {
        entity_id: draft.isNewEntity ? "" : draft.entityId,
        entity_mode: draft.isNewEntity ? "new" : "select",
        new_entity_name: draft.isNewEntity
          ? (draft.newEntityName ?? draft.entityName ?? "")
          : "",
        name: draft.name ?? "",
        isin: draft.isin ?? "",
        shares: formatNumberInput(draft.shares ?? 0),
        average_buy_price:
          draft.average_buy_price != null
            ? formatNumberInput(draft.average_buy_price, {
                maximumFractionDigits: 4,
              })
            : "",
        initial_investment:
          draft.initial_investment != null
            ? formatNumberInput(draft.initial_investment, {
                maximumFractionDigits: 4,
              })
            : "",
        market_value:
          draft.market_value != null
            ? formatNumberInput(draft.market_value, {
                maximumFractionDigits: 4,
              })
            : "",
        currency: draft.currency,
        type: draft.type ?? FundType.MUTUAL_FUND,
        asset_type: draft.asset_type ?? "",
        portfolio_id: draft.portfolio?.id ?? "",
        _portfolio_label: buildPortfolioLabel(draft.portfolio ?? null),
        _portfolio_source: draft.portfolio?.source ?? "",
        _portfolio_name: draft.portfolio?.name?.trim() ?? "",
        _portfolio_currency: draft.portfolio?.currency?.toUpperCase() ?? "",
        _last_investment_field: "average",
        _suggested_market_price: "",
        _instrument_ticker: draft.manual_data?.tracker_key ?? "",
        _instrument_currency: "",
        _instrument_price_value: "",
        _instrument_issuer: draft.issuer?.trim() ?? "",
        _tracker_candidate: draft.manual_data?.tracker_key ?? "",
        _tracker_status: draft.manual_data?.tracker_key ? "on" : "off",
        _initial_tracker_key: draft.manual_data?.tracker_key ?? "",
        ...holdingFormFromDraft(draft),
      }
      return form
    },
    buildEntryFromForm: (form, { previous }) => {
      const shares = parseNumberInput(form.shares)
      if (shares === null || shares <= 0) return null

      let averageBuy = parseNumberInput(form.average_buy_price)
      let initialInvestment = parseNumberInput(form.initial_investment)
      const marketValueInput = parseNumberInput(form.market_value)
      const lastField = form._last_investment_field

      if (lastField === "initial" && initialInvestment != null) {
        averageBuy = Math.round((initialInvestment / shares) * 10000) / 10000
      } else if (averageBuy != null) {
        initialInvestment = roundMoney(averageBuy * shares, form.currency)
      } else if (initialInvestment != null) {
        averageBuy = Math.round((initialInvestment / shares) * 10000) / 10000
      }

      const resolvedInitialInvestment =
        initialInvestment ??
        (averageBuy != null
          ? roundMoney(averageBuy * shares, form.currency)
          : 0)
      const resolvedAverageBuy =
        averageBuy ??
        (shares > 0
          ? Math.round((resolvedInitialInvestment / shares) * 10000) / 10000
          : 0)
      const resolvedMarketValue = marketValueInput ?? resolvedInitialInvestment

      const trimmedPortfolioId = form.portfolio_id?.trim() ?? ""
      const normalizedSource = (() => {
        const sourceCandidate = form._portfolio_source?.trim()
        if (sourceCandidate) {
          const values = Object.values(DataSource)
          if (values.includes(sourceCandidate as DataSource)) {
            return sourceCandidate as DataSource
          }
        }
        return previous?.portfolio?.source ?? DataSource.MANUAL
      })()
      const isSamePortfolio =
        trimmedPortfolioId && previous?.portfolio?.id === trimmedPortfolioId

      const portfolio: FundPortfolio | null = trimmedPortfolioId
        ? {
            id: trimmedPortfolioId,
            name:
              form._portfolio_name?.trim() ||
              (isSamePortfolio ? (previous?.portfolio?.name ?? null) : null),
            currency:
              form._portfolio_currency?.trim().toUpperCase() ||
              (isSamePortfolio
                ? (previous?.portfolio?.currency ?? null)
                : null),
            initial_investment: isSamePortfolio
              ? (previous?.portfolio?.initial_investment ?? null)
              : null,
            market_value: isSamePortfolio
              ? (previous?.portfolio?.market_value ?? null)
              : null,
            account_id: isSamePortfolio
              ? (previous?.portfolio?.account_id ?? null)
              : null,
            source: normalizedSource,
          }
        : null

      const entry: FundDetail = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        isin: form.isin.trim().toUpperCase(),
        market: previous?.market || "",
        shares,
        average_buy_price: resolvedAverageBuy,
        market_value: resolvedMarketValue,
        initial_investment: resolvedInitialInvestment,
        type: (form.type as FundType) || FundType.MUTUAL_FUND,
        asset_type: (form.asset_type as AssetType) || null,
        currency: form.currency,
        portfolio,
        source: DataSource.MANUAL,
        manual_data: {
          tracker_key: null,
        },
      }

      const trackerCandidate = getFundTrackerCandidate(form)
      const trackerStatus = form._tracker_status ?? "auto"
      const wantsTracking =
        trackerCandidate !== null &&
        (trackerStatus === "on" || trackerStatus === "auto")

      entry.manual_data = {
        tracker_key: wantsTracking ? trackerCandidate : null,
      }

      const txOptions = holdingTxOptions(form, entry)
      if (txOptions) {
        ;(entry as any)._tx_options = txOptions
      }
      if (form._original_entry_id) {
        ;(entry as any)._original_shares = parseNumberInput(
          form._original_shares,
        )
        ;(entry as any)._original_market_value = parseNumberInput(
          form._original_market_value,
        )
        ;(entry as any)._before_trade = form._before_trade
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.isin.trim()) errors.isin = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.type) errors.type = requiredField(t)
      const shares = parseNumberInput(form.shares)
      if (shares === null || shares <= 0) errors.shares = numberFieldError(t)
      const avg = parseNumberInput(form.average_buy_price)
      const init = parseNumberInput(form.initial_investment)
      if (
        (avg === null || Number.isNaN(avg)) &&
        (init === null || Number.isNaN(init))
      ) {
        errors.average_buy_price = t(
          "management.manualPositions.funds.validation.investment",
        )
        errors.initial_investment = t(
          "management.manualPositions.funds.validation.investment",
        )
      }
      const market = form.market_value.trim()
      if (market && parseNumberInput(market) === null)
        errors.market_value = numberFieldError(t)
      Object.assign(
        errors,
        validateHoldingTransactions(form, t, ProductType.FUND),
      )
      return errors
    },
    renderFormFields: (props: ManualFormFieldRenderProps<FundFormState>) => {
      const rawOptions = props.portfolioOptions?.(props.form.entity_id) ?? []
      const resolveSource = (source?: string) => {
        if (!source) return DataSource.MANUAL
        const values = Object.values(DataSource)
        return values.includes(source as DataSource)
          ? (source as DataSource)
          : DataSource.MANUAL
      }

      const trackerCandidate = getFundTrackerCandidate(props.form)
      const trackerStatus = props.form._tracker_status ?? "auto"
      const isTrackingActive =
        trackerCandidate !== null &&
        (trackerStatus === "auto" || trackerStatus === "on")

      const instrumentCurrency =
        props.form._instrument_currency?.trim().toUpperCase() ?? ""
      const selectedCurrency = props.form.currency?.trim().toUpperCase() ?? ""
      const shouldShowCurrencyWarning =
        isTrackingActive &&
        instrumentCurrency &&
        selectedCurrency &&
        instrumentCurrency !== selectedCurrency

      const updateTrackedMarketValue = (
        helpers: ManualFormFieldRenderProps<FundFormState>,
        options?: {
          targetCurrency?: string
          sharesOverride?: string
        },
      ) => {
        const trackerKey =
          helpers.form._initial_tracker_key?.trim() ||
          helpers.form._tracker_candidate?.trim()
        if (!trackerKey) {
          return
        }

        const instrumentPriceString =
          helpers.form._instrument_price_value?.trim() ?? ""
        const instrumentPrice = parseNumberInput(instrumentPriceString)

        if (instrumentPrice === null) {
          return
        }

        const instrumentCurrencyValue =
          helpers.form._instrument_currency?.trim().toUpperCase() ?? ""

        if (!instrumentCurrencyValue) {
          return
        }

        const normalizedTargetCurrency =
          options?.targetCurrency?.trim().toUpperCase() ??
          helpers.form.currency?.trim().toUpperCase() ??
          ""

        if (!normalizedTargetCurrency) {
          return
        }

        const priceInTarget = convertPriceToCurrency(
          instrumentPrice,
          instrumentCurrencyValue,
          normalizedTargetCurrency,
          helpers.exchangeRates ?? null,
        )

        if (!Number.isFinite(priceInTarget)) {
          return
        }

        const formattedPrice = formatNumberInput(priceInTarget, {
          maximumFractionDigits: 6,
        })

        helpers.updateField("_suggested_market_price", formattedPrice)

        const sharesSource =
          options?.sharesOverride !== undefined
            ? options.sharesOverride
            : helpers.form.shares
        const sharesValue = parseNumberInput(sharesSource)

        if (sharesValue != null && sharesValue > 0) {
          const total = priceInTarget * sharesValue
          const formattedTotal = formatNumberInput(total, {
            maximumFractionDigits: 4,
          })
          if (formattedTotal) {
            helpers.updateField("market_value", formattedTotal)
          } else if (formattedPrice) {
            helpers.updateField("market_value", formattedPrice)
          }
        } else if (formattedPrice) {
          helpers.updateField("market_value", formattedPrice)
        }

        helpers.clearError("market_value")
      }

      const handleCurrencyChange = (event: ChangeEvent<HTMLSelectElement>) => {
        const rawValue = event.target.value
        const nextCurrency = rawValue ? rawValue.toUpperCase() : ""
        props.updateField("currency", nextCurrency)
        props.clearError("currency")

        const trackerStatus = props.form._tracker_status ?? "auto"
        const isTrackingActive =
          trackerStatus === "on" || trackerStatus === "auto"
        const hasTrackerKey =
          Boolean(props.form._initial_tracker_key?.trim()) ||
          Boolean(props.form._tracker_candidate?.trim())

        if (!isTrackingActive || !hasTrackerKey || !nextCurrency) {
          return
        }

        updateTrackedMarketValue(props, { targetCurrency: nextCurrency })
      }

      const selectedId = props.form.portfolio_id ?? ""
      const hasSelectedPortfolio = Boolean(selectedId)
      const preparedOptions = (() => {
        if (!hasSelectedPortfolio) {
          return rawOptions
        }
        const exists = rawOptions.some(option => option.value === selectedId)
        if (exists) return rawOptions
        return [
          ...rawOptions,
          {
            value: selectedId,
            label:
              props.form._portfolio_label ||
              props.t(
                "management.manualPositions.funds.helpers.unknownLinkedPortfolio",
              ),
            source: resolveSource(props.form._portfolio_source),
            name: props.form._portfolio_name || null,
            currency: props.form._portfolio_currency || null,
          },
        ]
      })()

      const shouldRenderSelect =
        preparedOptions.length > 0 || hasSelectedPortfolio

      const availableCurrencyOptions = isTrackingActive
        ? getTrackingCurrencyOptions(props.currencyOptions)
        : props.currencyOptions

      return (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {renderEntityField(props)}
          <FundInstrumentSearchField
            field="name"
            label={props.t("management.manualPositions.shared.name")}
            formProps={props}
          />
          <FundInstrumentSearchField
            field="isin"
            label={props.t("management.manualPositions.funds.fields.isin")}
            formProps={props}
          />
          <InstrumentIssuerPreview
            issuer={props.form._instrument_issuer}
            label={props.t("investments.issuer")}
          />
          {renderBadgeSelector(
            "type",
            props.t("management.manualPositions.funds.fields.type"),
            props,
            Object.values(FundType).map(value => ({
              value,
              label: props.t(`enums.fundType.${value}`) || value,
            })),
          )}
          <div className="space-y-1.5">
            <Label htmlFor="funds-currency">
              {props.t("management.manualPositions.shared.currency")}
            </Label>
            <div className="flex items-center gap-2">
              <select
                id="funds-currency"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={props.form.currency ?? ""}
                onChange={handleCurrencyChange}
              >
                <option value="">{props.t("common.selectOptions")}</option>
                {availableCurrencyOptions.map(option => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
              {shouldShowCurrencyWarning && (
                <Popover>
                  <PopoverTrigger asChild>
                    <button
                      type="button"
                      className="inline-flex h-8 w-8 items-center justify-center text-yellow-600 dark:text-yellow-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      aria-label={props.t(
                        "management.manualPositions.shared.currencyConversionWarning",
                      )}
                    >
                      <AlertTriangle className="h-4 w-4" />
                    </button>
                  </PopoverTrigger>
                  <PopoverContent className="w-64 text-sm">
                    {props.t(
                      "management.manualPositions.shared.currencyConversionWarning",
                    )}
                  </PopoverContent>
                </Popover>
              )}
            </div>
            {props.errors.currency && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.currency}
              </p>
            )}
          </div>
          {renderTextInput(
            "shares",
            props.t("management.manualPositions.funds.fields.shares"),
            props,
            {
              type: "number",
              step: "0.0001",
              inputMode: "decimal",
              readOnly: lotsDriveTotals(props.form),
              helperText: lotsDriveTotals(props.form)
                ? props.t(
                    "management.manualPositions.holdings.purchases.fromPurchases",
                  )
                : undefined,
              onValueChange: (value, helpers) => {
                if (helpers.form._purchase_lots) {
                  helpers.updateField("_lots_drive_totals", "0")
                }
                const trackerStatus = helpers.form._tracker_status ?? "auto"
                const isTrackingActive =
                  trackerStatus === "on" || trackerStatus === "auto"
                const hasTrackerKey =
                  Boolean(helpers.form._initial_tracker_key?.trim()) ||
                  Boolean(helpers.form._tracker_candidate?.trim())
                const trackedPriceString =
                  helpers.form._instrument_price_value?.trim() ?? ""

                if (isTrackingActive && hasTrackerKey && trackedPriceString) {
                  updateTrackedMarketValue(helpers, {
                    sharesOverride: value,
                  })
                  return
                }

                // Never recalculate market value if tracking is or was enabled - user must set it manually
                if (hasTrackerKey) return

                const suggestedPriceString =
                  helpers.form._suggested_market_price?.trim() ?? ""
                if (!suggestedPriceString) return

                const price = parseNumberInput(suggestedPriceString)
                const sharesValue = parseNumberInput(value)

                if (price === null || sharesValue === null || sharesValue <= 0)
                  return

                const total = price * sharesValue
                const formattedTotal = formatNumberInput(total, {
                  maximumFractionDigits: 4,
                })
                if (formattedTotal) {
                  helpers.updateField("market_value", formattedTotal)
                  helpers.clearError("market_value")
                }
              },
            },
          )}
          <div className="space-y-1.5">
            <Label>
              {props.t(
                "management.manualPositions.funds.fields.initialInvestment",
              )}
            </Label>
            <div className="relative">
              <DecimalInput
                value={props.form.initial_investment}
                readOnly={lotsDriveTotals(props.form)}
                className={cn(
                  props.form.currency ? "pr-10" : undefined,
                  lotsDriveTotals(props.form) && DERIVED_INPUT_CLASS,
                )}
                onStringChange={value => {
                  props.updateField("initial_investment", value)
                  props.updateField("_last_investment_field", "initial" as any)
                  if (props.form._purchase_lots) {
                    props.updateField("_lots_drive_totals", "0")
                  }
                  props.clearError("initial_investment")
                  props.clearError("average_buy_price")
                }}
              />
              {props.form.currency && (
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                  {getCurrencySymbol(props.form.currency)}
                </span>
              )}
            </div>
            {props.errors.initial_investment && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.initial_investment}
              </p>
            )}
            {lotsDriveTotals(props.form) && (
              <p className="text-xs text-muted-foreground">
                {props.t(
                  "management.manualPositions.holdings.purchases.fromPurchases",
                )}
              </p>
            )}
          </div>
          <div className="space-y-1.5">
            <Label>
              {props.t(
                "management.manualPositions.funds.fields.averageBuyPrice",
              )}
            </Label>
            <div className="relative">
              <DecimalInput
                value={props.form.average_buy_price}
                readOnly={lotsDriveTotals(props.form)}
                className={cn(
                  props.form.currency ? "pr-10" : undefined,
                  lotsDriveTotals(props.form) && DERIVED_INPUT_CLASS,
                )}
                onStringChange={value => {
                  props.updateField("average_buy_price", value)
                  props.updateField("_last_investment_field", "average" as any)
                  if (props.form._purchase_lots) {
                    props.updateField("_lots_drive_totals", "0")
                  }
                  props.clearError("average_buy_price")
                  props.clearError("initial_investment")
                }}
              />
              {props.form.currency && (
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                  {getCurrencySymbol(props.form.currency)}
                </span>
              )}
            </div>
            {props.errors.average_buy_price && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.average_buy_price}
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              {props.t(
                lotsDriveTotals(props.form)
                  ? "management.manualPositions.holdings.purchases.fromPurchases"
                  : "management.manualPositions.funds.helpers.investmentExclusive",
              )}
            </p>
          </div>
          {(() => {
            const marketValue = parseNumberInput(props.form.market_value)
            const shares = parseNumberInput(props.form.shares)
            const perSharePrice =
              marketValue != null && shares != null && shares > 0
                ? Math.round((marketValue / shares) * 10000) / 10000
                : null
            return (
              <div className="space-y-1.5">
                <Label htmlFor="market_value">
                  {props.t(
                    "management.manualPositions.funds.fields.marketValue",
                  )}
                </Label>
                <div className="relative">
                  <DecimalInput
                    id="market_value"
                    className={props.form.currency ? "pr-10" : undefined}
                    value={props.form.market_value ?? ""}
                    disabled={isTrackingActive}
                    onStringChange={value => {
                      props.updateField("market_value", value)
                      props.clearError("market_value")
                      if (props.form._suggested_market_price) {
                        props.updateField("_suggested_market_price", "")
                      }
                    }}
                  />
                  {props.form.currency && (
                    <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                      {getCurrencySymbol(props.form.currency)}
                    </span>
                  )}
                </div>
                {props.errors.market_value && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                    {props.errors.market_value}
                  </p>
                )}
                {perSharePrice != null && (
                  <p className="text-xs text-muted-foreground mt-1">
                    {formatNumberInput(perSharePrice, {
                      maximumFractionDigits: 4,
                    })}{" "}
                    {props.form.currency || ""}{" "}
                    {props.t("investments.perSharePrice")}
                  </p>
                )}
              </div>
            )
          })()}
          <div className="md:col-span-2">
            <HoldingFormTransactions
              form={props.form}
              updateField={props.updateField}
              errors={props.errors}
              productType={ProductType.FUND}
              trackingActive={isTrackingActive}
              instrument={{
                productType: ProductType.FUND,
                currency: props.form.currency,
                isin: props.form.isin,
                name: props.form.name,
                currentPrice: parseNumberInput(
                  props.form._suggested_market_price,
                ),
              }}
            />
          </div>
          {renderBadgeSelector(
            "asset_type",
            props.t("management.manualPositions.funds.fields.assetType"),
            props,
            Object.values(AssetType).map(value => ({
              value,
              label: props.t(`enums.assetType.${value}`) || value,
            })),
            true,
          )}
          <div className="space-y-1.5">
            <Label htmlFor="portfolio_id">
              {props.t("management.manualPositions.funds.fields.portfolio")}
            </Label>
            {shouldRenderSelect ? (
              <select
                id="portfolio_id"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={selectedId}
                onChange={event => {
                  const value = event.target.value
                  props.updateField("portfolio_id", value)
                  if (!value) {
                    props.updateField("_portfolio_label", "")
                    props.updateField("_portfolio_source", "")
                    props.updateField("_portfolio_name", "")
                    props.updateField("_portfolio_currency", "")
                  } else {
                    const option = preparedOptions.find(
                      candidate => candidate.value === value,
                    )
                    props.updateField("_portfolio_label", option?.label ?? "")
                    props.updateField(
                      "_portfolio_source",
                      (option?.source ?? DataSource.MANUAL) as string,
                    )
                    props.updateField(
                      "_portfolio_name",
                      option?.name?.trim() ?? "",
                    )
                    props.updateField(
                      "_portfolio_currency",
                      option?.currency?.toUpperCase() ?? "",
                    )
                  }
                  props.clearError("portfolio_id")
                }}
              >
                <option value="">{props.t("common.selectOptions")}</option>
                {preparedOptions.map(option => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-xs text-muted-foreground">
                {props.t(
                  "management.manualPositions.funds.helpers.portfolioRecommendation",
                )}
              </p>
            )}
            {props.errors.portfolio_id && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.portfolio_id}
              </p>
            )}
            {hasSelectedPortfolio && rawOptions.length === 0 && (
              <p className="text-xs text-muted-foreground">
                {props.t(
                  "management.manualPositions.funds.helpers.keepingLinkedPortfolio",
                )}
              </p>
            )}
          </div>
        </div>
      )
    },
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name}</span>
          {draft.asset_type && (
            <Badge variant="secondary">
              {helpers.t(`enums.assetType.${draft.asset_type}`) ||
                draft.asset_type}
            </Badge>
          )}
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.market_value, draft.currency)}
        </div>
        <div className="text-xs text-muted-foreground">
          {helpers.t("management.manualPositions.shared.summary.shares")}:{" "}
          {draft.shares}
        </div>
        {draft.portfolio?.id && (
          <div className="text-xs text-muted-foreground">
            {helpers.t("management.manualPositions.funds.summary.portfolio")}:{" "}
            {buildPortfolioLabel(draft.portfolio)}
          </div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      isin: draft.isin,
      shares: draft.shares,
      average_buy_price: draft.average_buy_price ?? null,
      initial_investment: draft.initial_investment ?? null,
      market_value: draft.market_value ?? null,
      currency: draft.currency,
      type: draft.type,
      asset_type: draft.asset_type ?? null,
      portfolio_id: draft.portfolio?.id ?? null,
      tracker_key: draft.manual_data?.tracker_key ?? null,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      isin: draft.isin,
      shares: draft.shares,
      average_buy_price: draft.average_buy_price ?? null,
      initial_investment: draft.initial_investment ?? null,
      market_value: draft.market_value ?? null,
      currency: draft.currency,
      type: draft.type,
      asset_type: draft.asset_type ?? null,
      market: draft.market ?? "",
      portfolio: draft.portfolio
        ? {
            id: draft.portfolio.id,
            name: draft.portfolio.name ?? null,
            currency: draft.portfolio.currency ?? null,
            initial_investment: draft.portfolio.initial_investment ?? null,
            market_value: draft.portfolio.market_value ?? null,
            account_id: draft.portfolio.account_id ?? null,
            source: draft.portfolio.source ?? DataSource.MANUAL,
          }
        : null,
      manual_data: {
        tracker_key: draft.manual_data?.tracker_key ?? null,
      },
      ...((draft as any)._tx_options
        ? { tx_options: (draft as any)._tx_options }
        : {}),
    }),
  },
  stocks: {
    assetKey: "stocks",
    productType: ProductType.STOCK_ETF,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<StockDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.STOCK_ETF] as
            { entries?: StockDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(stock => {
            if (!isManualSource(stock)) return
            result.push({
              ...stock,
              localId:
                stock.id || `${entity.id}-stock-${stock.isin || stock.ticker}`,
              originalId: stock.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      ticker: "",
      isin: "",
      shares: "",
      average_buy_price: "",
      initial_investment: "",
      market_value: "",
      currency: defaultCurrency,
      type: EquityType.STOCK,
      _last_investment_field: "",
      _ticker_settled: "",
      _suggested_market_price: "",
      _instrument_currency: "",
      _instrument_price_value: "",
      _instrument_issuer: "",
      _tracker_candidate: "",
      _tracker_status: "auto",
      _initial_tracker_key: "",
      ...holdingFormDefaults(),
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      ticker: draft.ticker ?? "",
      _ticker_settled: "1",
      isin: draft.isin ?? "",
      shares: formatNumberInput(draft.shares ?? 0),
      average_buy_price:
        draft.average_buy_price != null
          ? formatNumberInput(draft.average_buy_price, {
              maximumFractionDigits: 4,
            })
          : "",
      initial_investment:
        draft.initial_investment != null
          ? formatNumberInput(draft.initial_investment, {
              maximumFractionDigits: 4,
            })
          : "",
      market_value:
        draft.market_value != null
          ? formatNumberInput(draft.market_value, { maximumFractionDigits: 4 })
          : "",
      currency: draft.currency,
      type: draft.type ?? "",
      _last_investment_field: "average",
      _suggested_market_price: "",
      _instrument_currency: "",
      _instrument_price_value: "",
      _instrument_issuer: draft.issuer?.trim() ?? "",
      _tracker_candidate: draft.manual_data?.tracker_key ?? "",
      _tracker_status: draft.manual_data?.tracker_key ? "on" : "off",
      _initial_tracker_key: draft.manual_data?.tracker_key ?? "",
      ...holdingFormFromDraft(draft),
    }),
    buildEntryFromForm: (form, { previous }) => {
      const shares = parseNumberInput(form.shares)
      if (shares === null || shares <= 0) return null
      let averageBuy = parseNumberInput(form.average_buy_price)
      let initialInvestment = parseNumberInput(form.initial_investment)
      const marketValueInput = parseNumberInput(form.market_value)
      const lastField = form._last_investment_field
      if (lastField === "initial" && initialInvestment != null) {
        averageBuy = Math.round((initialInvestment / shares) * 10000) / 10000
      } else if (averageBuy != null) {
        initialInvestment = roundMoney(averageBuy * shares, form.currency)
      } else if (initialInvestment != null) {
        averageBuy = Math.round((initialInvestment / shares) * 10000) / 10000
      }

      const resolvedInitialInvestment =
        initialInvestment ??
        (averageBuy != null
          ? roundMoney(averageBuy * shares, form.currency)
          : 0)
      const resolvedAverageBuy =
        averageBuy ??
        (shares > 0
          ? Math.round((resolvedInitialInvestment / shares) * 10000) / 10000
          : 0)
      const resolvedMarketValue = marketValueInput ?? resolvedInitialInvestment
      const entry: StockDetail = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        ticker: form.ticker.trim().toUpperCase(),
        isin: form.isin.trim().toUpperCase(),
        market: previous?.market || "",
        shares,
        average_buy_price: resolvedAverageBuy,
        market_value: resolvedMarketValue,
        initial_investment: resolvedInitialInvestment,
        currency: form.currency,
        type: (form.type as EquityType) || EquityType.STOCK,
        subtype: previous?.subtype ?? null,
        source: DataSource.MANUAL,
        manual_data: {
          tracker_key: null,
        },
      }

      const trackerCandidate = getStockTrackerCandidate(form)
      const trackerStatus = form._tracker_status ?? "auto"
      const wantsTracking =
        trackerCandidate !== null &&
        (trackerStatus === "on" || trackerStatus === "auto")

      entry.manual_data = {
        tracker_key: wantsTracking ? trackerCandidate : null,
      }
      const txOptions = holdingTxOptions(form, entry)
      if (txOptions) {
        ;(entry as any)._tx_options = txOptions
      }
      if (form._original_entry_id) {
        ;(entry as any)._original_shares = parseNumberInput(
          form._original_shares,
        )
        ;(entry as any)._original_market_value = parseNumberInput(
          form._original_market_value,
        )
        ;(entry as any)._before_trade = form._before_trade
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.type) errors.type = requiredField(t)
      if (!form.ticker.trim() && !form.isin.trim()) {
        errors.ticker = t("management.manualPositions.stocks.validation.ticker")
        errors.isin = t("management.manualPositions.stocks.validation.isin")
      }
      const shares = parseNumberInput(form.shares)
      if (shares === null || shares <= 0) errors.shares = numberFieldError(t)
      const avg = parseNumberInput(form.average_buy_price)
      const init = parseNumberInput(form.initial_investment)
      if (
        (avg === null || Number.isNaN(avg)) &&
        (init === null || Number.isNaN(init))
      ) {
        errors.average_buy_price = t(
          "management.manualPositions.stocks.validation.investment",
        )
        errors.initial_investment = t(
          "management.manualPositions.stocks.validation.investment",
        )
      }
      const market = form.market_value.trim()
      if (market && parseNumberInput(market) === null)
        errors.market_value = numberFieldError(t)
      Object.assign(
        errors,
        validateHoldingTransactions(form, t, ProductType.STOCK_ETF),
      )
      return errors
    },
    renderFormFields: (props: ManualFormFieldRenderProps<StockFormState>) => {
      const trackerCandidate = getStockTrackerCandidate(props.form)
      const trackerStatus = props.form._tracker_status ?? "auto"
      const isTrackingActive =
        trackerCandidate !== null &&
        (trackerStatus === "auto" || trackerStatus === "on")

      const instrumentCurrency =
        props.form._instrument_currency?.trim().toUpperCase() ?? ""
      const selectedCurrency = props.form.currency?.trim().toUpperCase() ?? ""
      const shouldShowCurrencyWarning =
        isTrackingActive &&
        instrumentCurrency &&
        selectedCurrency &&
        instrumentCurrency !== selectedCurrency

      const updateTrackedMarketValue = (
        helpers: ManualFormFieldRenderProps<StockFormState>,
        options?: {
          targetCurrency?: string
          sharesOverride?: string
        },
      ) => {
        const trackerKey =
          helpers.form._initial_tracker_key?.trim() ||
          helpers.form._tracker_candidate?.trim()
        if (!trackerKey) {
          return
        }

        const instrumentPriceString =
          helpers.form._instrument_price_value?.trim() ?? ""
        const instrumentPrice = parseNumberInput(instrumentPriceString)

        if (instrumentPrice === null) {
          return
        }

        const instrumentCurrencyValue =
          helpers.form._instrument_currency?.trim().toUpperCase() ?? ""

        if (!instrumentCurrencyValue) {
          return
        }

        const normalizedTargetCurrency =
          options?.targetCurrency?.trim().toUpperCase() ??
          helpers.form.currency?.trim().toUpperCase() ??
          ""

        if (!normalizedTargetCurrency) {
          return
        }

        const priceInTarget = convertPriceToCurrency(
          instrumentPrice,
          instrumentCurrencyValue,
          normalizedTargetCurrency,
          helpers.exchangeRates ?? null,
        )

        if (!Number.isFinite(priceInTarget)) {
          return
        }

        const formattedPrice = formatNumberInput(priceInTarget, {
          maximumFractionDigits: 6,
        })

        helpers.updateField("_suggested_market_price", formattedPrice)

        const sharesSource =
          options?.sharesOverride !== undefined
            ? options.sharesOverride
            : helpers.form.shares
        const sharesValue = parseNumberInput(sharesSource)

        if (sharesValue != null && sharesValue > 0) {
          const total = priceInTarget * sharesValue
          const formattedTotal = formatNumberInput(total, {
            maximumFractionDigits: 4,
          })
          if (formattedTotal) {
            helpers.updateField("market_value", formattedTotal)
          } else if (formattedPrice) {
            helpers.updateField("market_value", formattedPrice)
          }
        } else if (formattedPrice) {
          helpers.updateField("market_value", formattedPrice)
        }

        helpers.clearError("market_value")
      }

      const handleCurrencyChange = (event: ChangeEvent<HTMLSelectElement>) => {
        const rawValue = event.target.value
        const nextCurrency = rawValue ? rawValue.toUpperCase() : ""
        props.updateField("currency", nextCurrency)
        props.clearError("currency")

        const trackerStatus = props.form._tracker_status ?? "auto"
        const isTrackingActiveCheck =
          trackerStatus === "on" || trackerStatus === "auto"
        const hasTrackerKey =
          Boolean(props.form._initial_tracker_key?.trim()) ||
          Boolean(props.form._tracker_candidate?.trim())

        if (!isTrackingActiveCheck || !hasTrackerKey || !nextCurrency) {
          return
        }

        updateTrackedMarketValue(props, { targetCurrency: nextCurrency })
      }

      const availableCurrencyOptions = isTrackingActive
        ? getTrackingCurrencyOptions(props.currencyOptions)
        : props.currencyOptions

      return (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {renderEntityField(props)}
          <div className="space-y-1.5">
            <Label htmlFor="type">
              {props.t("management.manualPositions.stocks.fields.type")}
            </Label>
            <div className="flex flex-wrap items-center gap-2 min-h-[2.5rem] py-1">
              {Object.values(EquityType).map(value => {
                const isActive = (props.form.type as string) === value
                return (
                  <button
                    key={value}
                    type="button"
                    onClick={() => {
                      props.updateField("type", value)
                      props.clearError("type")
                      if (props.form.type !== value) {
                        props.updateField("_instrument_issuer", "")
                      }
                      if (props.form._tracker_candidate) {
                        props.updateField("_tracker_candidate", "")
                      }
                    }}
                    aria-pressed={isActive}
                    className={cn(
                      "px-2.5 py-1 text-xs font-semibold rounded-full border transition-all select-none",
                      isActive
                        ? "bg-foreground text-background border-foreground"
                        : "bg-transparent text-muted-foreground border-border hover:border-foreground/40 hover:text-foreground",
                    )}
                  >
                    {props.t(`enums.equityType.${value}`) || value}
                  </button>
                )
              })}
            </div>
            {props.errors.type && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.type}
              </p>
            )}
          </div>
          <StockInstrumentSearchField
            field="name"
            label={props.t("management.manualPositions.shared.name")}
            formProps={props}
          />
          <StockInstrumentSearchField
            field="ticker"
            label={props.t("management.manualPositions.stocks.fields.ticker")}
            formProps={props}
          />
          <StockInstrumentSearchField
            field="isin"
            label={props.t("management.manualPositions.stocks.fields.isin")}
            formProps={props}
          />
          <InstrumentIssuerPreview
            issuer={props.form._instrument_issuer}
            label={props.t("investments.issuer")}
          />
          <div className="space-y-1.5">
            <Label htmlFor="stocks-currency">
              {props.t("management.manualPositions.shared.currency")}
            </Label>
            <div className="flex items-center gap-2">
              <select
                id="stocks-currency"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={props.form.currency ?? ""}
                onChange={handleCurrencyChange}
              >
                <option value="">{props.t("common.selectOptions")}</option>
                {availableCurrencyOptions.map(option => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
              {shouldShowCurrencyWarning && (
                <Popover>
                  <PopoverTrigger asChild>
                    <button
                      type="button"
                      className="inline-flex h-8 w-8 items-center justify-center text-yellow-600 dark:text-yellow-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      aria-label={props.t(
                        "management.manualPositions.shared.currencyConversionWarning",
                      )}
                    >
                      <AlertTriangle className="h-4 w-4" />
                    </button>
                  </PopoverTrigger>
                  <PopoverContent className="w-64 text-sm">
                    {props.t(
                      "management.manualPositions.shared.currencyConversionWarning",
                    )}
                  </PopoverContent>
                </Popover>
              )}
            </div>
            {props.errors.currency && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.currency}
              </p>
            )}
          </div>
          {renderTextInput(
            "shares",
            props.t("management.manualPositions.stocks.fields.shares"),
            props,
            {
              type: "number",
              step: "0.0001",
              inputMode: "decimal",
              readOnly: lotsDriveTotals(props.form),
              helperText: lotsDriveTotals(props.form)
                ? props.t(
                    "management.manualPositions.holdings.purchases.fromPurchases",
                  )
                : undefined,
              onValueChange: (value, helpers) => {
                if (helpers.form._purchase_lots) {
                  helpers.updateField("_lots_drive_totals", "0")
                }
                const trackerStatus = helpers.form._tracker_status ?? "auto"
                const isTrackingActive =
                  trackerStatus === "on" || trackerStatus === "auto"
                const hasTrackerKey =
                  Boolean(helpers.form._initial_tracker_key?.trim()) ||
                  Boolean(helpers.form._tracker_candidate?.trim())
                const trackedPriceString =
                  helpers.form._instrument_price_value?.trim() ?? ""

                if (isTrackingActive && hasTrackerKey && trackedPriceString) {
                  updateTrackedMarketValue(helpers, {
                    sharesOverride: value,
                  })
                  return
                }

                // Never recalculate market value if tracking is or was enabled - user must set it manually
                if (hasTrackerKey) return

                const suggestedPriceString =
                  helpers.form._suggested_market_price?.trim() ?? ""
                if (!suggestedPriceString) return

                const price = parseNumberInput(suggestedPriceString)
                const sharesValue = parseNumberInput(value)

                if (price === null || sharesValue === null || sharesValue <= 0)
                  return

                const total = price * sharesValue
                const formattedTotal = formatNumberInput(total, {
                  maximumFractionDigits: 4,
                })
                if (formattedTotal) {
                  helpers.updateField("market_value", formattedTotal)
                  helpers.clearError("market_value")
                }
              },
            },
          )}
          <div className="space-y-1.5">
            <Label>
              {props.t(
                "management.manualPositions.stocks.fields.initialInvestment",
              )}
            </Label>
            <div className="relative">
              <DecimalInput
                value={props.form.initial_investment}
                readOnly={lotsDriveTotals(props.form)}
                className={cn(
                  props.form.currency ? "pr-10" : undefined,
                  lotsDriveTotals(props.form) && DERIVED_INPUT_CLASS,
                )}
                onStringChange={value => {
                  props.updateField("initial_investment", value)
                  props.updateField("_last_investment_field", "initial" as any)
                  if (props.form._purchase_lots) {
                    props.updateField("_lots_drive_totals", "0")
                  }
                  props.clearError("initial_investment")
                  props.clearError("average_buy_price")
                }}
              />
              {props.form.currency && (
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                  {getCurrencySymbol(props.form.currency)}
                </span>
              )}
            </div>
            {props.errors.initial_investment && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.initial_investment}
              </p>
            )}
            {lotsDriveTotals(props.form) && (
              <p className="text-xs text-muted-foreground">
                {props.t(
                  "management.manualPositions.holdings.purchases.fromPurchases",
                )}
              </p>
            )}
          </div>
          <div className="space-y-1.5">
            <Label>
              {props.t(
                "management.manualPositions.stocks.fields.averageBuyPrice",
              )}
            </Label>
            <div className="relative">
              <DecimalInput
                value={props.form.average_buy_price}
                readOnly={lotsDriveTotals(props.form)}
                className={cn(
                  props.form.currency ? "pr-10" : undefined,
                  lotsDriveTotals(props.form) && DERIVED_INPUT_CLASS,
                )}
                onStringChange={value => {
                  props.updateField("average_buy_price", value)
                  props.updateField("_last_investment_field", "average" as any)
                  if (props.form._purchase_lots) {
                    props.updateField("_lots_drive_totals", "0")
                  }
                  props.clearError("average_buy_price")
                  props.clearError("initial_investment")
                }}
              />
              {props.form.currency && (
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                  {getCurrencySymbol(props.form.currency)}
                </span>
              )}
            </div>
            {props.errors.average_buy_price && (
              <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                {props.errors.average_buy_price}
              </p>
            )}
            <p className="text-xs text-muted-foreground">
              {props.t(
                lotsDriveTotals(props.form)
                  ? "management.manualPositions.holdings.purchases.fromPurchases"
                  : "management.manualPositions.stocks.helpers.investmentExclusive",
              )}
            </p>
          </div>
          {(() => {
            const marketValue = parseNumberInput(props.form.market_value)
            const shares = parseNumberInput(props.form.shares)
            const perSharePrice =
              marketValue != null && shares != null && shares > 0
                ? Math.round((marketValue / shares) * 10000) / 10000
                : null
            return (
              <div className="space-y-1.5">
                <Label htmlFor="market_value">
                  {props.t(
                    "management.manualPositions.stocks.fields.marketValue",
                  )}
                </Label>
                <div className="relative">
                  <DecimalInput
                    id="market_value"
                    className={props.form.currency ? "pr-10" : undefined}
                    value={props.form.market_value ?? ""}
                    disabled={isTrackingActive}
                    onStringChange={value => {
                      props.updateField("market_value", value)
                      props.clearError("market_value")
                      if (props.form._suggested_market_price) {
                        props.updateField("_suggested_market_price", "")
                      }
                    }}
                  />
                  {props.form.currency && (
                    <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground text-sm pointer-events-none">
                      {getCurrencySymbol(props.form.currency)}
                    </span>
                  )}
                </div>
                {props.errors.market_value && (
                  <p className="text-xs text-red-600 dark:text-red-400 mt-1">
                    {props.errors.market_value}
                  </p>
                )}
                {perSharePrice != null && (
                  <p className="text-xs text-muted-foreground mt-1">
                    {formatNumberInput(perSharePrice, {
                      maximumFractionDigits: 4,
                    })}{" "}
                    {props.form.currency || ""}{" "}
                    {props.t("investments.perSharePrice")}
                  </p>
                )}
              </div>
            )
          })()}
          <div className="md:col-span-2">
            <HoldingFormTransactions
              form={props.form}
              updateField={props.updateField}
              errors={props.errors}
              productType={ProductType.STOCK_ETF}
              trackingActive={isTrackingActive}
              instrument={{
                productType: ProductType.STOCK_ETF,
                currency: props.form.currency,
                isin: props.form.isin,
                ticker: props.form.ticker,
                // a ticker typed only counts once it is complete
                tickerSettled:
                  props.form._ticker_settled === "1" ||
                  Boolean(props.form._original_entry_id),
                name: props.form.name,
                equityType: props.form.type,
                currentPrice: parseNumberInput(
                  props.form._suggested_market_price,
                ),
              }}
            />
          </div>
        </div>
      )
    },
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">
            {draft.name} {draft.ticker ? `(${draft.ticker})` : ""}
          </span>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.market_value, draft.currency)}
        </div>
        <div className="text-xs text-muted-foreground">
          {helpers.t("management.manualPositions.shared.summary.shares")}:{" "}
          {draft.shares}
        </div>
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      ticker: draft.ticker ?? "",
      isin: draft.isin ?? "",
      shares: draft.shares,
      average_buy_price: draft.average_buy_price ?? null,
      initial_investment: draft.initial_investment ?? null,
      market_value: draft.market_value ?? null,
      currency: draft.currency,
      type: draft.type ?? EquityType.STOCK,
      tracker_key: draft.manual_data?.tracker_key ?? null,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      ticker: draft.ticker,
      isin: draft.isin,
      shares: draft.shares,
      average_buy_price: draft.average_buy_price ?? null,
      initial_investment: draft.initial_investment ?? null,
      market_value: draft.market_value ?? null,
      currency: draft.currency,
      type: (draft.type ?? EquityType.STOCK) as EquityType,
      market: draft.market ?? "",
      subtype: draft.subtype ?? null,
      manual_data: {
        tracker_key: draft.manual_data?.tracker_key ?? null,
      },
      ...((draft as any)._tx_options
        ? { tx_options: (draft as any)._tx_options }
        : {}),
    }),
  },
  deposits: {
    assetKey: "deposits",
    productType: ProductType.DEPOSIT,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<Deposit>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.DEPOSIT] as
            { entries?: Deposit[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(deposit => {
            if (!isManualSource(deposit)) return
            result.push({
              ...deposit,
              localId: deposit.id || `${entity.id}-deposit-${deposit.name}`,
              originalId: deposit.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      amount: "",
      currency: defaultCurrency,
      interest_rate: "",
      creation: "",
      maturity: "",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      amount: formatNumberInput(draft.amount ?? 0),
      currency: draft.currency,
      interest_rate:
        draft.interest_rate != null
          ? formatNumberInput(
              Math.round(draft.interest_rate * 100 * 10000) / 10000,
            )
          : "",
      creation: normalizeDateInput(draft.creation ?? ""),
      maturity: normalizeDateInput(draft.maturity ?? ""),
    }),
    buildEntryFromForm: (form, { previous }) => {
      const amount = parseNumberInput(form.amount)
      const interestRatePercent = parseNumberInput(form.interest_rate)
      if (amount === null || interestRatePercent === null) return null
      const entry: Deposit = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        amount,
        currency: form.currency,
        expected_interests: 0,
        interest_rate: interestRatePercent / 100,
        creation: form.creation || "",
        maturity: form.maturity || "",
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount < 0) errors.amount = numberFieldError(t)
      const interest = parseNumberInput(form.interest_rate)
      if (interest === null) errors.interest_rate = numberFieldError(t)
      if (!form.creation) errors.creation = requiredField(t)
      if (!form.maturity) errors.maturity = requiredField(t)
      return errors
    },
    renderFormFields: props => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "amount",
          props.t("management.manualPositions.deposits.fields.amount"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "interest_rate",
          props.t("management.manualPositions.deposits.fields.interestRate"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 6, step: 0.05 },
          },
        )}
        {renderDateInput(
          "creation",
          props.t("management.manualPositions.deposits.fields.creation"),
          props,
        )}
        {renderDateInput(
          "maturity",
          props.t("management.manualPositions.deposits.fields.maturity"),
          props,
          {
            durationShortcutsFrom: "creation",
            durationShortcuts: [
              { amount: 1, unit: "months" },
              { amount: 3, unit: "months" },
              { amount: 6, unit: "months" },
              { amount: 1, unit: "years" },
              { amount: 2, unit: "years" },
            ],
          },
        )}
      </div>
    ),
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <span className="font-medium text-base">{draft.name}</span>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.amount, draft.currency)}
        </div>
        {draft.interest_rate != null && (
          <div className="text-xs text-muted-foreground">
            {(draft.interest_rate * 100).toFixed(2)}%
          </div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      amount: draft.amount,
      currency: draft.currency,
      interest_rate: draft.interest_rate,
      creation: normalizeDateInput(draft.creation ?? ""),
      maturity: normalizeDateInput(draft.maturity ?? ""),
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      amount: draft.amount,
      currency: draft.currency,
      expected_interests: 0,
      interest_rate: draft.interest_rate,
      creation: draft.creation,
      maturity: draft.maturity,
    }),
  },
  factoring: {
    assetKey: "factoring",
    productType: ProductType.FACTORING,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<FactoringDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.FACTORING] as
            { entries?: FactoringDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(factor => {
            if (!isManualSource(factor)) return
            result.push({
              ...factor,
              localId: factor.id || `${entity.id}-factoring-${factor.name}`,
              originalId: factor.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      amount: "",
      currency: defaultCurrency,
      interest_rate: "",
      late_interest_rate: "",
      start: "",
      maturity: "",
      type: "",
      state: "",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      amount: formatNumberInput(draft.amount ?? 0),
      currency: draft.currency,
      interest_rate:
        draft.interest_rate != null
          ? formatNumberInput(
              Math.round(draft.interest_rate * 100 * 10000) / 10000,
            )
          : "",
      late_interest_rate:
        draft.late_interest_rate != null
          ? formatNumberInput(
              Math.round(draft.late_interest_rate * 100 * 10000) / 10000,
            )
          : "",
      start: normalizeDateInput(draft.start ?? ""),
      maturity: normalizeDateInput(draft.maturity ?? ""),
      type: draft.type ?? "",
      state: draft.state ?? "",
    }),
    buildEntryFromForm: (form, { previous }) => {
      const amount = parseNumberInput(form.amount)
      const interestRatePercent = parseNumberInput(form.interest_rate)
      if (amount === null || interestRatePercent === null) return null
      const lateInterestRatePercent = parseNumberInput(form.late_interest_rate)
      const entry: FactoringDetail = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        amount,
        currency: form.currency,
        interest_rate: interestRatePercent / 100,
        late_interest_rate:
          lateInterestRatePercent != null ? lateInterestRatePercent / 100 : 0,
        profitability: 0,
        gross_interest_rate: interestRatePercent / 100,
        start: form.start || "",
        last_invest_date: form.start || "",
        maturity: form.maturity || "",
        type: form.type || "",
        state: form.state || "",
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.type.trim()) errors.type = requiredField(t)
      if (!form.state.trim()) errors.state = requiredField(t)
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount < 0) errors.amount = numberFieldError(t)
      const interest = parseNumberInput(form.interest_rate)
      if (interest === null) errors.interest_rate = numberFieldError(t)
      const lateInterest = form.late_interest_rate.trim()
      if (lateInterest && parseNumberInput(lateInterest) === null)
        errors.late_interest_rate = numberFieldError(t)
      if (!form.start) errors.start = requiredField(t)
      if (!form.maturity) errors.maturity = requiredField(t)
      return errors
    },
    renderFormFields: props => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "amount",
          props.t("management.manualPositions.factoring.fields.amount"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "interest_rate",
          props.t("management.manualPositions.factoring.fields.interestRate"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 25, step: 0.1 },
          },
        )}
        {renderTextInput(
          "late_interest_rate",
          props.t(
            "management.manualPositions.factoring.fields.lateInterestRate",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 25, step: 0.1 },
          },
        )}
        {renderDateInput(
          "start",
          props.t("management.manualPositions.factoring.fields.start"),
          props,
        )}
        {renderDateInput(
          "maturity",
          props.t("management.manualPositions.factoring.fields.maturity"),
          props,
        )}
        {renderTextInputWithSuggestions(
          "type",
          props.t("management.manualPositions.factoring.fields.type"),
          props,
          [
            {
              value: "PUBLIC_ADMIN",
              label: props.t("investments.projectTypes.PUBLIC_ADMIN"),
            },
            {
              value: "INSURED",
              label: props.t("investments.projectTypes.INSURED"),
            },
            {
              value: "NON_INSURED",
              label: props.t("investments.projectTypes.NON_INSURED"),
            },
          ],
        )}
        {renderTextInputWithSuggestions(
          "state",
          props.t("management.manualPositions.factoring.fields.state"),
          props,
          [
            { value: "FUNDED", label: props.t("investments.states.FUNDED") },
            {
              value: "IN_PROGRESS",
              label: props.t("investments.states.IN_PROGRESS"),
            },
            {
              value: "MANAGING_COLLECTION",
              label: props.t("investments.states.MANAGING_COLLECTION"),
            },
            {
              value: "COMPLETED",
              label: props.t("investments.states.COMPLETED"),
            },
          ],
        )}
      </div>
    ),
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name}</span>
          <Badge variant="secondary">{draft.state}</Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.amount, draft.currency)}
        </div>
        {draft.interest_rate != null && (
          <div className="text-xs text-muted-foreground">
            {(draft.interest_rate * 100).toFixed(2)}%
          </div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      amount: draft.amount,
      currency: draft.currency,
      interest_rate: draft.interest_rate,
      late_interest_rate: draft.late_interest_rate ?? null,
      start: normalizeDateInput(draft.start ?? ""),
      maturity: normalizeDateInput(draft.maturity ?? ""),
      type: draft.type,
      state: draft.state,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      amount: draft.amount,
      currency: draft.currency,
      interest_rate: draft.interest_rate,
      late_interest_rate: draft.late_interest_rate ?? 0,
      profitability: 0,
      gross_interest_rate: draft.interest_rate,
      start: draft.start,
      last_invest_date: draft.start,
      maturity: draft.maturity,
      type: draft.type,
      state: draft.state,
    }),
  },
  realEstateCf: {
    assetKey: "realEstateCf",
    productType: ProductType.REAL_ESTATE_CF,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<RealEstateCFDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[
            ProductType.REAL_ESTATE_CF
          ] as { entries?: RealEstateCFDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(realEstate => {
            if (!isManualSource(realEstate)) return
            result.push({
              ...realEstate,
              localId:
                realEstate.id || `${entity.id}-realestate-${realEstate.name}`,
              originalId: realEstate.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      amount: "",
      pending_amount: "",
      currency: defaultCurrency,
      interest_rate: "",
      extended_interest_rate: "",
      start: "",
      maturity: "",
      type: "",
      business_type: "",
      state: "",
      extended_maturity: "",
    }),
    draftToForm: draft => ({
      entity_id: draft.isNewEntity ? "" : draft.entityId,
      entity_mode: draft.isNewEntity ? "new" : "select",
      new_entity_name: draft.isNewEntity
        ? (draft.newEntityName ?? draft.entityName ?? "")
        : "",
      name: draft.name ?? "",
      amount: formatNumberInput(draft.amount ?? 0),
      pending_amount:
        draft.pending_amount != null
          ? formatNumberInput(draft.pending_amount)
          : "",
      currency: draft.currency,
      interest_rate:
        draft.interest_rate != null
          ? formatNumberInput(
              Math.round(draft.interest_rate * 100 * 10000) / 10000,
            )
          : "",
      extended_interest_rate:
        draft.extended_interest_rate != null
          ? formatNumberInput(
              Math.round(draft.extended_interest_rate * 100 * 10000) / 10000,
            )
          : "",
      start: normalizeDateInput(draft.start ?? ""),
      maturity: normalizeDateInput(draft.maturity ?? ""),
      type: draft.type ?? "",
      business_type: draft.business_type ?? "",
      state: draft.state ?? "",
      extended_maturity: normalizeDateInput(draft.extended_maturity ?? ""),
    }),
    buildEntryFromForm: (form, { previous }) => {
      const amount = parseNumberInput(form.amount)
      if (amount === null) return null
      const pending = parseNumberInput(form.pending_amount)
      const interestPercent = parseNumberInput(form.interest_rate)
      if (interestPercent === null) return null
      const extendedInterestPercent = parseNumberInput(
        form.extended_interest_rate,
      )
      const resolvedPending = pending ?? amount
      const entry: RealEstateCFDetail = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        amount,
        pending_amount: resolvedPending,
        currency: form.currency,
        interest_rate: interestPercent / 100,
        extended_interest_rate:
          extendedInterestPercent != null
            ? extendedInterestPercent / 100
            : null,
        profitability: 0,
        start: form.start || null,
        last_invest_date: form.start || null,
        maturity: form.maturity || null,
        type: form.type.trim(),
        business_type: form.business_type.trim(),
        state: form.state.trim(),
        extended_maturity: form.extended_maturity || null,
        source: DataSource.MANUAL,
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.type.trim()) errors.type = requiredField(t)
      // business_type is now optional
      if (!form.state.trim()) errors.state = requiredField(t)
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount < 0) errors.amount = numberFieldError(t)
      const pending = form.pending_amount.trim()
      if (pending && parseNumberInput(pending) === null)
        errors.pending_amount = numberFieldError(t)
      const interest = parseNumberInput(form.interest_rate)
      if (interest === null) errors.interest_rate = numberFieldError(t)
      const extendedInterest = form.extended_interest_rate.trim()
      if (extendedInterest && parseNumberInput(extendedInterest) === null)
        errors.extended_interest_rate = numberFieldError(t)
      if (!form.start) errors.start = requiredField(t)
      if (!form.maturity) errors.maturity = requiredField(t)
      return errors
    },
    renderFormFields: props => (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {renderEntityField(props)}
        {renderTextInput(
          "name",
          props.t("management.manualPositions.shared.name"),
          props,
        )}
        {renderSelectInput(
          "currency",
          props.t("management.manualPositions.shared.currency"),
          props,
          props.currencyOptions.map(value => ({ value, label: value })),
        )}
        {renderTextInput(
          "amount",
          props.t("management.manualPositions.realEstateCf.fields.amount"),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
            onValueChange: (value, helpers) => {
              const previousPending = helpers.form.pending_amount ?? ""
              const previousAmount = helpers.form.amount ?? ""
              if (
                previousPending === "" ||
                previousPending === previousAmount
              ) {
                helpers.updateField("pending_amount", value)
                helpers.clearError("pending_amount")
              }
            },
          },
        )}
        {renderTextInput(
          "pending_amount",
          props.t(
            "management.manualPositions.realEstateCf.fields.pendingAmount",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: props.form.currency
              ? getCurrencySymbol(props.form.currency)
              : undefined,
          },
        )}
        {renderTextInput(
          "interest_rate",
          props.t(
            "management.manualPositions.realEstateCf.fields.interestRate",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 25, step: 0.1 },
          },
        )}
        {renderTextInput(
          "extended_interest_rate",
          props.t(
            "management.manualPositions.realEstateCf.fields.extendedInterestRate",
          ),
          props,
          {
            type: "number",
            step: "0.01",
            inputMode: "decimal",
            suffix: "%",
            slider: { min: 0, max: 25, step: 0.1 },
          },
        )}
        {renderDateInput(
          "start",
          props.t("management.manualPositions.realEstateCf.fields.start"),
          props,
        )}
        {renderDateInput(
          "maturity",
          props.t("management.manualPositions.realEstateCf.fields.maturity"),
          props,
          {
            durationShortcutsFrom: "start",
            durationShortcuts: [
              { amount: 6, unit: "months" },
              { amount: 9, unit: "months" },
              { amount: 1, unit: "years" },
              { amount: 2, unit: "years" },
              { amount: 3, unit: "years" },
            ],
          },
        )}
        {renderTextInputWithSuggestions(
          "type",
          props.t("management.manualPositions.realEstateCf.fields.type"),
          props,
          [
            {
              value: "HOUSING",
              label: props.t("investments.projectTypes.HOUSING"),
            },
            {
              value: "FLOOR",
              label: props.t("investments.projectTypes.FLOOR"),
            },
            {
              value: "COMMERCIAL_OFFICE",
              label: props.t("investments.projectTypes.COMMERCIAL_OFFICE"),
            },
            {
              value: "HOTEL",
              label: props.t("investments.projectTypes.HOTEL"),
            },
            {
              value: "PREMISES",
              label: props.t("investments.projectTypes.PREMISES"),
            },
            {
              value: "RENEWABLES",
              label: props.t("investments.projectTypes.RENEWABLES"),
            },
            {
              value: "LOGISTIC",
              label: props.t("investments.projectTypes.LOGISTIC"),
            },
          ],
        )}
        {renderTextInputWithSuggestions(
          "business_type",
          props.t(
            "management.manualPositions.realEstateCf.fields.businessType",
          ),
          props,
          [
            {
              value: "EQUITY",
              label: props.t("investments.businessTypes.EQUITY"),
            },
            {
              value: "LENDING",
              label: props.t("investments.businessTypes.LENDING"),
            },
            { value: "SOLD", label: props.t("investments.businessTypes.SOLD") },
          ],
        )}
        {renderTextInputWithSuggestions(
          "state",
          props.t("management.manualPositions.realEstateCf.fields.state"),
          props,
          [
            { value: "FUNDED", label: props.t("investments.states.FUNDED") },
            {
              value: "IN_PROGRESS",
              label: props.t("investments.states.IN_PROGRESS"),
            },
            { value: "DISPUTE", label: props.t("investments.states.DISPUTE") },
            {
              value: "COMPLETED",
              label: props.t("investments.states.COMPLETED"),
            },
          ],
        )}
        {renderDateInput(
          "extended_maturity",
          props.t(
            "management.manualPositions.realEstateCf.fields.extendedMaturity",
          ),
          props,
        )}
      </div>
    ),
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name}</span>
          <Badge variant="secondary">{draft.state}</Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.amount, draft.currency)}
        </div>
        {draft.pending_amount != null && (
          <div className="text-xs text-muted-foreground">
            {helpers.formatCurrency(draft.pending_amount, draft.currency)}
          </div>
        )}
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      amount: draft.amount,
      pending_amount: draft.pending_amount ?? null,
      currency: draft.currency,
      interest_rate: draft.interest_rate,
      extended_interest_rate: draft.extended_interest_rate ?? null,
      start: draft.start,
      maturity: draft.maturity,
      type: draft.type,
      business_type: draft.business_type,
      state: draft.state,
      extended_maturity: draft.extended_maturity ?? null,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      amount: draft.amount,
      pending_amount: draft.pending_amount ?? 0,
      currency: draft.currency,
      interest_rate: draft.interest_rate,
      extended_interest_rate: draft.extended_interest_rate ?? null,
      profitability: 0,
      start: draft.start,
      last_invest_date: draft.start,
      maturity: draft.maturity,
      type: draft.type,
      business_type: draft.business_type,
      state: draft.state,
      extended_maturity: draft.extended_maturity ?? null,
    }),
  },
  alternatives: {
    assetKey: "alternatives",
    productType: ProductType.ALTERNATIVE,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<AlternativeDetail>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.ALTERNATIVE] as
            { entries?: AlternativeDetail[] } | undefined
          const entries = product?.entries ?? []
          entries.forEach(alternative => {
            if (!isManualSource(alternative)) return
            result.push({
              ...alternative,
              localId:
                alternative.id ||
                `${entity.id}-alternative-${alternative.name}`,
              originalId: alternative.id,
              entityId: entity.id,
              entityName: entity.name,
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      structure: AlternativeStructure.EQUITY,
      name: "",
      category: AlternativeCategory.STARTUP,
      category_name: "",
      amount: "",
      recovered: "",
      market_value: "",
      currency: defaultCurrency,
      start: "",
      interest_rate: "",
      maturity: "",
      interest_payment: "",
      variable_interest: "",
      shares: "",
      entry_company_value: "",
      company_value: "",
      tax_relief: "",
      saved: "",
      saved_amount: "",
      saved_currency: "",
      amount_change: "",
      contributed_on: localDay(),
    }),
    draftToForm: (draft: AlternativeDraft) => {
      const saved = draft.originalId ? (draft._saved ?? draft) : null
      const change = draft._tx_options?.amount_change
      const pending = draft.pending_amount ?? draft.amount
      const optionalNumber = (value?: number | null) =>
        value != null ? formatNumberInput(value) : ""
      return {
        entity_id: draft.isNewEntity ? "" : draft.entityId,
        entity_mode: draft.isNewEntity ? "new" : "select",
        new_entity_name: draft.isNewEntity
          ? (draft.newEntityName ?? draft.entityName ?? "")
          : "",
        structure: draft.structure,
        name: draft.name ?? "",
        category: isKnownCategory(draft.category)
          ? draft.category
          : AlternativeCategory.OTHER,
        category_name: isKnownCategory(draft.category) ? "" : draft.category,
        amount: formatNumberInput(draft.amount ?? 0),
        recovered:
          draft.amount - pending > 0
            ? formatNumberInput(roundMoney(draft.amount - pending))
            : "",
        market_value:
          draft.market_value !== pending
            ? optionalNumber(draft.market_value)
            : "",
        currency: draft.currency,
        start: normalizeDateInput(draft.start ?? ""),
        interest_rate:
          draft.interest_rate != null
            ? formatNumberInput(
                Math.round(draft.interest_rate * 100 * 10000) / 10000,
              )
            : "",
        maturity: normalizeDateInput(draft.maturity ?? ""),
        interest_payment: draft.info?.interest_payment ?? "",
        variable_interest: draft.info?.variable_interest ? "true" : "",
        shares: optionalNumber(draft.info?.shares),
        entry_company_value: optionalNumber(draft.info?.entry_company_value),
        company_value: optionalNumber(draft.info?.company_value),
        tax_relief: draft.info?.tax_relief ? "true" : "",
        saved: saved ? "true" : "",
        saved_amount: saved ? String(saved.amount) : "",
        saved_currency: saved?.currency ?? "",
        amount_change: change?.kind ?? "",
        contributed_on: change?.date ?? localDay(),
      }
    },
    buildEntryFromForm: (form, { previous }) => {
      const amount = parseNumberInput(form.amount)
      if (amount === null) return null
      const stake = form.structure === AlternativeStructure.EQUITY
      const before: AlternativeDraft | undefined = previous
      // as it is saved, whatever was changed since and not saved yet
      const saved = before?.originalId ? (before._saved ?? before) : null
      const growth = amountGrowth(form)
      const contributes = growth > 0 && form.amount_change === "CONTRIBUTION"
      // only told of a loan: a new stake has nothing sold yet
      const recovered =
        stake && !saved ? 0 : (parseNumberInput(form.recovered) ?? 0)
      const pending = roundMoney(Math.max(amount - recovered, 0))
      const interestPercent = stake
        ? null
        : parseNumberInput(form.interest_rate)
      const typedValue =
        stake && !saved ? parseNumberInput(form.market_value) : null
      const valued = saved?.value_source === AlternativeValueSource.VALUATION
      // what the user said that it is worth only moves with more capital
      const marketValue =
        saved && stake
          ? valued && !contributes
            ? saved.market_value
            : Math.max(saved.market_value + pending - saved.pending_amount, 0)
          : (typedValue ?? pending)
      const entry: AlternativeDetail & AlternativeDraftNotes = {
        id: previous?.id || previous?.originalId || "",
        key: previous?.key ?? null,
        name: form.name.trim(),
        structure: form.structure as AlternativeStructure,
        category:
          (form.category === AlternativeCategory.OTHER &&
            form.category_name.trim()) ||
          form.category,
        state: previous?.state ?? AlternativeState.ACTIVE,
        amount,
        pending_amount: pending,
        market_value: marketValue,
        value_source: saved
          ? saved.value_source
          : marketValue !== pending
            ? AlternativeValueSource.VALUATION
            : AlternativeValueSource.COST,
        value_date: previous?.value_date ?? null,
        currency: form.currency,
        start: form.start,
        interest_rate: interestPercent !== null ? interestPercent / 100 : null,
        maturity: stake ? null : form.maturity || null,
        profitability: previous?.profitability ?? null,
        info: stake
          ? {
              shares: parseNumberInput(form.shares),
              entry_company_value: parseNumberInput(form.entry_company_value),
              company_value: parseNumberInput(form.company_value),
              tax_relief: form.tax_relief === "true",
            }
          : {
              interest_payment: (form.interest_payment ||
                null) as AlternativeInterestPayment | null,
              variable_interest: form.variable_interest === "true",
            },
        valuations: previous?.valuations ?? [],
        source: DataSource.MANUAL,
      }
      if (saved) {
        entry._saved = {
          amount: saved.amount,
          pending_amount: saved.pending_amount,
          market_value: saved.market_value,
          value_source: saved.value_source,
          currency: saved.currency,
        }
      }
      if (growth > 0) {
        entry._tx_options = {
          amount_change: contributes
            ? { kind: "CONTRIBUTION", date: form.contributed_on }
            : { kind: "CORRECTION" },
        }
      }
      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.name.trim()) errors.name = requiredField(t)
      if (!form.currency) errors.currency = requiredField(t)
      if (!form.start) errors.start = requiredField(t)
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount <= 0) errors.amount = numberFieldError(t)
      if (amountGrowth(form) > 0) {
        if (!form.amount_change) {
          errors.amount_change = t(
            "management.manualPositions.alternatives.amountChange.choose",
          )
        } else if (form.amount_change === "CONTRIBUTION") {
          if (!form.contributed_on) errors.contributed_on = requiredField(t)
          else if (form.contributed_on > localDay())
            errors.contributed_on = t(
              "management.manualPositions.holdings.errors.IN_FUTURE",
            )
          else if (form.start && form.contributed_on < form.start)
            errors.contributed_on = t("alternatives.valuation.beforePurchase")
        }
      }
      const optionalFields =
        form.structure === AlternativeStructure.EQUITY
          ? ([
              "market_value",
              "shares",
              "entry_company_value",
              "company_value",
            ] as const)
          : (["interest_rate", "recovered"] as const)
      optionalFields.forEach(field => {
        if (form[field].trim() && parseNumberInput(form[field]) === null) {
          errors[field] = numberFieldError(t)
        }
      })
      if (
        form.structure === AlternativeStructure.LENDING &&
        amount !== null &&
        (parseNumberInput(form.recovered) ?? 0) > amount
      ) {
        errors.recovered = numberFieldError(t)
      }
      if (
        form.structure === AlternativeStructure.LENDING &&
        form.maturity &&
        form.start &&
        form.maturity < form.start
      ) {
        errors.maturity = invalidDateError(t)
      }
      return errors
    },
    renderFormFields: props => {
      const { form, t } = props
      const field = (name: string) =>
        t(`management.manualPositions.alternatives.fields.${name}`)
      const stake = form.structure === AlternativeStructure.EQUITY
      const symbol = form.currency
        ? getCurrencySymbol(form.currency)
        : undefined
      const growth = amountGrowth(form)
      const change = (name: string) =>
        t(`management.manualPositions.alternatives.amountChange.${name}`)
      const money = {
        type: "number",
        step: "0.01",
        inputMode: "decimal" as const,
        suffix: symbol,
      }
      const renderSwitch = (
        name: "tax_relief" | "variable_interest",
        label: string,
      ) => (
        <div className="flex items-center gap-2 md:self-end md:pb-2.5">
          <Switch
            id={`alternative-${name}`}
            checked={form[name] === "true"}
            onCheckedChange={checked =>
              props.updateField(name, checked ? "true" : "")
            }
          />
          <Label
            htmlFor={`alternative-${name}`}
            className="cursor-pointer text-sm"
          >
            {label}
          </Label>
        </div>
      )
      return (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="md:col-span-2">
              {renderBadgeSelector("structure", field("structure"), props, [
                {
                  value: AlternativeStructure.EQUITY,
                  label: t("enums.alternativeStructure.EQUITY"),
                },
                {
                  value: AlternativeStructure.LENDING,
                  label: t("enums.alternativeStructure.LENDING"),
                },
              ])}
              <p className="text-xs text-muted-foreground">
                {field(stake ? "stakeHint" : "loanHint")}
              </p>
            </div>
            {renderTextInput(
              "name",
              t("management.manualPositions.shared.name"),
              props,
            )}
            {renderEntityField(props)}
            <div className="md:col-span-2 space-y-3">
              {renderBadgeSelector(
                "category",
                field("category"),
                props,
                Object.values(AlternativeCategory).map(value => ({
                  value,
                  label: t(`enums.alternativeCategory.${value}`),
                })),
              )}
              {form.category === AlternativeCategory.OTHER &&
                renderTextInput("category_name", field("categoryName"), props, {
                  placeholder: field("categoryNamePlaceholder"),
                })}
            </div>
            {renderTextInput("amount", field("amount"), props, money)}
            {renderSelectInput(
              "currency",
              t("management.manualPositions.shared.currency"),
              props,
              props.currencyOptions.map(value => ({ value, label: value })),
            )}
            {growth > 0 && (
              <div
                className="space-y-3 md:col-span-2"
                data-testid="alternative-amount-change"
              >
                <div>
                  {renderBadgeSelector(
                    "amount_change",
                    change("label").replace(
                      "{amount}",
                      formatCurrency(growth, props.locale, form.currency),
                    ),
                    props,
                    [
                      { value: "CONTRIBUTION", label: change("contribution") },
                      { value: "CORRECTION", label: change("correction") },
                    ],
                  )}
                  {form.amount_change && (
                    <p className="text-xs text-muted-foreground">
                      {change(
                        form.amount_change === "CONTRIBUTION"
                          ? "contributionHint"
                          : "correctionHint",
                      )}
                    </p>
                  )}
                </div>
                {form.amount_change === "CONTRIBUTION" && (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {renderDateInput("contributed_on", change("date"), props)}
                  </div>
                )}
              </div>
            )}
            {renderDateInput("start", field("start"), props)}
            {stake
              ? !form.saved &&
                renderTextInput("market_value", field("marketValue"), props, {
                  ...money,
                  helperText: field("marketValueHint"),
                })
              : renderTextInput("interest_rate", field("interestRate"), props, {
                  type: "number",
                  step: "0.01",
                  inputMode: "decimal",
                  suffix: "%",
                  slider: { min: 0, max: 25, step: 0.1 },
                })}
          </div>
          <div className="space-y-4 border-t border-border/60 pt-4">
            <h3 className="text-sm font-semibold">{t("common.optional")}</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {stake ? (
                <>
                  {renderTextInput("shares", field("shares"), props, {
                    type: "number",
                    inputMode: "decimal",
                  })}
                  {renderSwitch("tax_relief", field("taxRelief"))}
                  {renderTextInput(
                    "entry_company_value",
                    field("entryCompanyValue"),
                    props,
                    money,
                  )}
                  {renderTextInput(
                    "company_value",
                    field("companyValue"),
                    props,
                    money,
                  )}
                </>
              ) : (
                <>
                  {renderDateInput("maturity", field("maturity"), props, {
                    durationShortcutsFrom: "start",
                    durationShortcuts: [
                      { amount: 6, unit: "months" },
                      { amount: 1, unit: "years" },
                      { amount: 2, unit: "years" },
                      { amount: 3, unit: "years" },
                      { amount: 5, unit: "years" },
                    ],
                  })}
                  {renderTextInput("recovered", field("recovered"), props, {
                    ...money,
                    placeholder: "0",
                  })}
                  <div className="md:col-span-2">
                    {renderBadgeSelector(
                      "interest_payment",
                      field("interestPayment"),
                      props,
                      Object.values(AlternativeInterestPayment).map(value => ({
                        value,
                        label: t(`enums.alternativeInterestPayment.${value}`),
                      })),
                      true,
                    )}
                  </div>
                  {renderSwitch("variable_interest", field("variableInterest"))}
                </>
              )}
            </div>
          </div>
        </div>
      )
    },
    getDisplayName: draft => draft.name,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <span className="font-medium text-base">{draft.name}</span>
          <Badge variant="secondary">
            {helpers.t(`enums.alternativeStructure.${draft.structure}`)}
          </Badge>
        </div>
        <div className="text-sm text-muted-foreground">
          {helpers.formatCurrency(draft.amount, draft.currency)}
        </div>
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      structure: draft.structure,
      category: draft.category,
      amount: draft.amount,
      pending_amount: draft.pending_amount ?? draft.amount,
      market_value: draft.originalId ? null : draft.market_value,
      currency: draft.currency,
      start: normalizeDateInput(draft.start ?? ""),
      interest_rate: draft.interest_rate ?? null,
      maturity: draft.maturity ?? null,
      shares: draft.info?.shares ?? null,
      entry_company_value: draft.info?.entry_company_value ?? null,
      company_value: draft.info?.company_value ?? null,
      tax_relief: Boolean(draft.info?.tax_relief),
      variable_interest: Boolean(draft.info?.variable_interest),
      interest_payment: draft.info?.interest_payment ?? null,
    }),
    toPayloadEntry: (draft: AlternativeDraft) => ({
      id: draft.id || draft.originalId,
      key: draft.key ?? null,
      name: draft.name,
      structure: draft.structure,
      category: draft.category,
      state: draft.state,
      amount: draft.amount,
      pending_amount: draft.pending_amount,
      // the valuations tell what a saved one is worth
      ...(!draft.originalId &&
      draft.value_source === AlternativeValueSource.VALUATION
        ? { market_value: draft.market_value }
        : {}),
      currency: draft.currency,
      start: draft.start,
      interest_rate: draft.interest_rate ?? null,
      maturity: draft.maturity ?? null,
      info: draft.info ?? null,
      ...(draft._tx_options ? { tx_options: draft._tx_options } : {}),
    }),
  },
  crypto: {
    assetKey: "crypto",
    productType: ProductType.CRYPTO,
    buildDraftsFromPositions: ({ positionsData, manualEntities }) => {
      if (!positionsData?.positions) return []
      const result: ManualPositionDraft<CryptoCurrencyPosition>[] = []
      manualEntities.forEach(entity => {
        const entityPositions = positionsData.positions[entity.id] ?? []
        entityPositions.forEach(entityPosition => {
          const product = entityPosition.products[ProductType.CRYPTO] as
            { entries?: { assets?: CryptoCurrencyPosition[] }[] } | undefined
          const wallets = product?.entries ?? []
          wallets.forEach(wallet => {
            const assets = wallet.assets ?? []
            assets.forEach(asset => {
              if (!isManualSource(asset)) return
              result.push({
                ...asset,
                localId:
                  asset.id ||
                  `${entity.id}-crypto-${asset.symbol}-${asset.name}`,
                originalId: asset.id,
                entityId: entity.id,
                entityName: entity.name,
              })
            })
          })
        })
      })
      return result
    },
    createEmptyForm: ({ defaultCurrency }) => ({
      entity_id: "",
      entity_mode: "select" as const,
      new_entity_name: "",
      name: "",
      symbol: "",
      amount: "",
      average_buy_price: "",
      initial_investment: "",
      investment_currency: (defaultCurrency ?? "").toUpperCase(),
      _price_currency: "",
      _last_investment_field: "",
      ...holdingFormDefaults(),
      contract_address: "",
      _search_query: "",
      _search_mode: "symbol" as const,
      _selected_asset: null,
      _asset_details: null,
      _selected_platform: null,
      _provider: "",
      _new_entity_icon_url: "",
      _net_crypto_entity_details: null,
      _entity_type: EntityType.CRYPTO_WALLET,
    }),
    draftToForm: draft => {
      const hasCryptoAsset = Boolean(draft.crypto_asset)
      const cryptoAsset = draft.crypto_asset

      const placeholderEntityId =
        typeof draft.entityId === "string" && draft.entityId.startsWith("new-")
          ? draft.entityId
          : null

      const draftAny = draft as any

      const unitPriceFromDraft = (() => {
        if (
          typeof draftAny?._unit_price === "number" &&
          draftAny._unit_price > 0
        ) {
          return draftAny._unit_price as number
        }
        const amount = typeof draft.amount === "number" ? draft.amount : null
        const marketValue =
          typeof draft.market_value === "number" ? draft.market_value : null
        if (!amount || amount <= 0 || !marketValue || marketValue <= 0) {
          return null
        }
        return marketValue / amount
      })()

      const priceKey = (draft.currency ?? "usd").toLowerCase()

      const identity = cryptoAssetIdentity(cryptoAsset)
      const assetDetails: CryptoAssetDetails | null =
        hasCryptoAsset && cryptoAsset
          ? {
              provider_id: identity?.providerId ?? "",
              symbol: cryptoAsset.symbol,
              name: cryptoAsset.name,
              icon_url: cryptoAsset.icon_urls?.[0] ?? null,
              platforms: [],
              price: unitPriceFromDraft
                ? { [priceKey]: unitPriceFromDraft }
                : {},
              provider: identity?.provider ?? "",
              type: draft.type ?? CryptoCurrencyType.NATIVE,
            }
          : null

      const entityMode: "select" | "new" = placeholderEntityId
        ? "select"
        : draft.isNewEntity
          ? "new"
          : "select"

      const entityIdValue = placeholderEntityId
        ? placeholderEntityId
        : draft.isNewEntity
          ? ""
          : (draft.entityId ?? "")

      return {
        entity_id: entityIdValue,
        entity_mode: entityMode as any,
        new_entity_name:
          entityMode === "new"
            ? (draft.newEntityName ?? draft.entityName ?? "")
            : "",
        name: draft.name ?? "",
        symbol: draft.symbol ?? "",
        amount: plainNumber(draft.amount ?? 0),
        average_buy_price: plainNumber(draft.average_buy_price),
        initial_investment: plainNumber(draft.initial_investment),
        investment_currency: (draft.investment_currency ?? "").toUpperCase(),
        _price_currency: (draft.currency ?? "").toUpperCase(),
        // an amount typed as paid stays the one that counts
        _last_investment_field:
          draftAny._tx_options?.purchases?.[0]?.amount != null ? "initial" : "",
        ...holdingFormFromDraft({
          ...draftAny,
          shares: draft.amount,
          // its price today comes with its quote
          market_value: null,
        }),
        contract_address: draft.contract_address ?? "",
        _search_query: "",
        _search_mode: "symbol" as const,
        _selected_asset: hasCryptoAsset
          ? { symbol: cryptoAsset!.symbol, name: cryptoAsset!.name }
          : null,
        _asset_details: assetDetails,
        _selected_platform: null,
        _provider: "",
        _new_entity_icon_url:
          (draftAny._new_entity_icon_url as string | undefined) ?? "",
        _net_crypto_entity_details:
          (draftAny._net_crypto_entity_details as
            | { provider_asset_id: string; provider: string }
            | null
            | undefined) ?? null,
        _entity_type: draft._entity_type ?? EntityType.CRYPTO_WALLET,
      }
    },
    buildEntryFromForm: (form, { previous, defaultCurrency }) => {
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount <= 0) return null

      const cost = cryptoCost(form)
      const averageBuyPrice = parseNumberInput(cost.average)
      const initialInvestment = parseNumberInput(cost.initial)
      const txOptions = holdingTxOptions(asHoldingForm(form, defaultCurrency), {
        shares: amount,
        average_buy_price: averageBuyPrice,
      })
      // its trades are in this currency, so it goes with them even when what
      // it cost in total is not known
      const investmentCurrency =
        averageBuyPrice != null || initialInvestment != null || txOptions
          ? cryptoTradeCurrency(form, defaultCurrency) || null
          : null

      const assetDetails = form._asset_details as CryptoAssetDetails | null
      const previousEntry = previous as
        | (CryptoCurrencyPosition & { crypto_asset?: CryptoAsset | null })
        | undefined
      const cryptoType =
        assetDetails?.type ??
        previousEntry?.type ??
        (assetDetails
          ? assetDetails.platforms.length > 0
            ? CryptoCurrencyType.TOKEN
            : CryptoCurrencyType.NATIVE
          : CryptoCurrencyType.NATIVE)

      const quote = cryptoUnitPrice(assetDetails?.price, defaultCurrency)
      const unitPrice = quote?.price ?? null
      let marketValue: number | null = null
      // without a price, the last one known is kept when saving
      let priceCurrency: string | null =
        previousEntry?.currency ?? defaultCurrency?.toUpperCase() ?? null
      if (quote) {
        marketValue = amount * quote.price
        priceCurrency = quote.currency
      } else if (!assetDetails && previousEntry) {
        marketValue = previousEntry.market_value ?? null
      }

      const previousAsset = previousEntry?.crypto_asset ?? null
      const previousIdentity = cryptoAssetIdentity(previousAsset)
      const sameAsset =
        previousAsset !== null &&
        (previousIdentity?.providerId ?? "") === assetDetails?.provider_id &&
        (previousIdentity?.provider ?? "") === assetDetails?.provider
      const cryptoAsset: CryptoAsset | null =
        assetDetails && !sameAsset
          ? {
              id: assetDetails.provider_id,
              name: assetDetails.name,
              symbol: assetDetails.symbol.toUpperCase(),
              icon_urls: assetDetails.icon_url ? [assetDetails.icon_url] : null,
              external_ids: {
                [assetDetails.provider]: assetDetails.provider_id,
              },
            }
          : previousAsset

      const entry: CryptoCurrencyPosition & {
        _new_entity_icon_url?: string
        _net_crypto_entity_details?: {
          provider_asset_id: string
          provider: string
        } | null
        _entity_type?: EntityType
        _unit_price?: number | null
        _tx_options?: ManualEntryTxOptions
        _original_shares?: number | null
        _before_trade?: string
      } = {
        id: previous?.id || previous?.originalId || "",
        name: form.name.trim(),
        symbol: form.symbol.trim().toUpperCase(),
        amount,
        type: cryptoType,
        crypto_asset: cryptoAsset,
        contract_address: form.contract_address.trim() || null,
        market_value: marketValue,
        currency: priceCurrency,
        initial_investment: initialInvestment,
        average_buy_price: averageBuyPrice,
        investment_currency: investmentCurrency,
        source: DataSource.MANUAL,
      }

      if (unitPrice != null) {
        entry._unit_price = unitPrice
      }
      if (txOptions) entry._tx_options = txOptions
      if (form._original_entry_id) {
        entry._original_shares = parseNumberInput(form._original_shares)
        entry._before_trade = form._before_trade
      }

      if (form._new_entity_icon_url) {
        entry._new_entity_icon_url = form._new_entity_icon_url
      }

      if (
        !entry._new_entity_icon_url &&
        previousEntry &&
        (previousEntry as any)._new_entity_icon_url
      ) {
        entry._new_entity_icon_url = (previousEntry as any)._new_entity_icon_url
      }

      if (form._net_crypto_entity_details) {
        entry._net_crypto_entity_details = form._net_crypto_entity_details
      }

      if (
        !entry._net_crypto_entity_details &&
        previousEntry &&
        (previousEntry as any)._net_crypto_entity_details
      ) {
        entry._net_crypto_entity_details = (
          previousEntry as any
        )._net_crypto_entity_details
      }
      if (form._entity_type) {
        entry._entity_type = form._entity_type
      }

      if (!entry.id) {
        delete (entry as any).id
      }
      return entry
    },
    validateForm: (form, { t }) => {
      const errors: ManualFormErrors<typeof form> = {}
      if (!form.symbol.trim() && !form.name.trim()) {
        errors.symbol = t(
          "management.manualPositions.crypto.validation.symbolOrName",
        )
        errors.name = t(
          "management.manualPositions.crypto.validation.symbolOrName",
        )
      }
      const amount = parseNumberInput(form.amount)
      if (amount === null || amount <= 0) {
        errors.amount = numberFieldError(t)
      }

      const { average: avgText, initial: initText } = cryptoCost(form)
      const avg = avgText ? parseNumberInput(avgText) : null
      const init = initText ? parseNumberInput(initText) : null
      if (avgText && avg === null) {
        errors.average_buy_price = numberFieldError(t)
      }
      if (initText && init === null) {
        errors.initial_investment = numberFieldError(t)
      }
      if ((avg !== null || init !== null) && !form.investment_currency.trim()) {
        errors.investment_currency = requiredField(t)
      }
      const { shares, ...txErrors } = validateHoldingTransactions(
        asHoldingForm(form),
        t,
        ProductType.CRYPTO,
        form.symbol,
      )
      Object.assign(errors, txErrors)
      if (shares && !errors.amount) errors.amount = shares
      return errors
    },
    renderFormFields: (props: ManualFormFieldRenderProps<CryptoFormState>) => (
      <CryptoAssetSearchField formProps={props} />
    ),
    getDisplayName: draft => draft.name || draft.symbol,
    renderDraftSummary: (draft, helpers) => (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <Coins className="h-4 w-4 text-muted-foreground" />
          <span className="font-medium text-base">
            {draft.name || draft.symbol}
          </span>
          {draft.type === CryptoCurrencyType.TOKEN && (
            <Badge variant="secondary" className="text-xs">
              Token
            </Badge>
          )}
        </div>
        <div className="text-sm text-muted-foreground">
          {draft.amount != null &&
            formatNumber(draft.amount, helpers.locale, {
              maximumFractionDigits: 3,
            })}{" "}
          {draft.symbol?.toUpperCase()}
        </div>
      </div>
    ),
    normalizeDraftForCompare: draft => ({
      entityId: draft.entityId,
      name: draft.name,
      symbol: draft.symbol,
      amount: draft.amount,
      type: draft.type,
      contract_address: draft.contract_address ?? null,
      crypto_asset: draft.crypto_asset
        ? {
            id: draft.crypto_asset.id,
            name: draft.crypto_asset.name,
            symbol: draft.crypto_asset.symbol,
          }
        : null,
      initial_investment: draft.initial_investment ?? null,
      average_buy_price: draft.average_buy_price ?? null,
      investment_currency: draft.investment_currency ?? null,
    }),
    toPayloadEntry: draft => ({
      id: draft.id || draft.originalId,
      name: draft.name,
      symbol: draft.symbol,
      amount: draft.amount,
      type: draft.type ?? CryptoCurrencyType.NATIVE,
      crypto_asset: draft.crypto_asset ?? null,
      contract_address: draft.contract_address ?? null,
      market_value: draft.market_value ?? null,
      currency: draft.currency ?? null,
      initial_investment: draft.initial_investment ?? null,
      average_buy_price: draft.average_buy_price ?? null,
      investment_currency: draft.investment_currency ?? null,
      source: DataSource.MANUAL,
      ...((draft as any)._tx_options
        ? { tx_options: (draft as any)._tx_options }
        : {}),
    }),
  },
}

export {
  manualPositionConfigs,
  convertPriceToCurrency as manualPositionConvertPriceToCurrency,
  formatNumberInput as manualPositionFormatNumberInput,
}
