import { useId, useState, type ReactNode } from "react"
import { Check, ChevronDown } from "lucide-react"

import { NumberField } from "@/components/calculations/rental/NumberField"
import { CountrySelect } from "@/components/CountrySelect"
import { Collapse } from "@/components/ui/Collapse"
import { Label } from "@/components/ui/Label"
import { Switch } from "@/components/ui/Switch"
import { useI18n } from "@/i18n"
import { formatPercentTick, lowercaseLabel } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RentalTax, RentalTaxReductionBase } from "@/types/rental"
import { parseNumberInput } from "@/utils/manualData"
import {
  applyCountry,
  applyRegime,
  findRegime,
  regimesOf,
  usualLosses,
  type RentalRegimeId,
  type RentalTaxSettings,
} from "@/utils/rentalTax"

const CUSTOM = "custom"
const PERCENT = { min: 0, max: 100 }
const SELECT_CLASS =
  "h-10 w-full rounded-md border border-input bg-background px-3 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"

const DEDUCTIONS = [
  ["deduct_costs", "costs"],
  ["deduct_interests", "interests"],
  ["deduct_amortizations", "amortizations"],
] as const

const percentText = (fraction: number | null) =>
  fraction === null ? "" : String(Number((fraction * 100).toFixed(4)))

/** What is deducted and the rest, in a line. */
export function useTaxSummary() {
  const { t, locale } = useI18n()
  const texts = t.realEstate.taxes

  return (tax: RentalTax) => {
    const deducted = DEDUCTIONS.filter(([field]) => tax[field]).map(([, key]) =>
      lowercaseLabel(texts.deductions[key], locale),
    )
    const withRate = (text: string, rate: number) =>
      text.replace("{rate}", formatPercentTick(rate, locale))
    return [
      deducted.length > 0
        ? texts.summary.deducts.replace(
            "{items}",
            new Intl.ListFormat(locale, { type: "conjunction" }).format(
              deducted,
            ),
          )
        : texts.summary.nothing,
      ...(tax.reduction_rate > 0
        ? [withRate(texts.summary[tax.reduction_base], tax.reduction_rate)]
        : []),
      ...(tax.surcharge_rate > 0
        ? [withRate(texts.summary.surcharge, tax.surcharge_rate)]
        : []),
    ].join(" · ")
  }
}

export function useRegimeName() {
  const texts = useI18n().t.realEstate.taxes
  return (tax: RentalTax) =>
    texts.regimes[findRegime(tax)?.id ?? CUSTOM] as string
}

interface PercentFieldProps {
  label: string
  value: number | null
  onChange: (value: number | null) => void
  hint?: string
  className?: string
}

function PercentField({ value, onChange, ...field }: PercentFieldProps) {
  return (
    <NumberField
      {...field}
      value={percentText(value)}
      onChange={text => {
        const typed = parseNumberInput(text)
        onChange(typed === null ? null : Math.min(typed, PERCENT.max) / 100)
      }}
      suffix="%"
      range={PERCENT}
    />
  )
}

interface RentalTaxFieldsProps {
  settings: RentalTaxSettings
  onChange: (settings: RentalTaxSettings) => void
  hasBuildingAmortized: boolean
  /** Shown while amortizations are deducted. */
  otherAmortization?: ReactNode
}

/**
 * How a rent is taxed. The regime says it all in most cases, so what it is
 * made of stays folded.
 */
export function RentalTaxFields({
  settings,
  onChange,
  hasBuildingAmortized,
  otherAmortization,
}: RentalTaxFieldsProps) {
  const { t } = useI18n()
  const texts = t.realEstate.taxes
  const id = useId()
  const summaryOf = useTaxSummary()
  const [isOpen, setIsOpen] = useState(false)
  const { tax, rate } = settings
  const regimes = regimesOf(tax.country)
  const regime = findRegime(tax)
  const isFixed = regime?.rate !== undefined
  // left out where nothing like it exists
  const hasSurcharge =
    tax.surcharge_rate > 0 ||
    regimes.length === 0 ||
    regimes.some(({ rules }) => rules.surcharge_rate > 0)
  const hints: Partial<Record<RentalRegimeId, string>> = texts.regimeHints
  const countryHints: Record<string, string> = texts.countryHints
  const hint = !tax.country
    ? texts.noCountry
    : regimes.length === 0
      ? (countryHints[tax.country] ?? texts.unknownCountry)
      : !regime
        ? texts.customHint
        : (hints[regime.id] ?? countryHints[tax.country])

  const shareHints: Record<string, string> = texts.buildingShareHints
  const amortizationHint =
    hasBuildingAmortized && !tax.building_amortization_rate
      ? texts.ownAmortizationHint
      : [texts.amortizationHint, tax.country && shareHints[tax.country]]
          .filter(Boolean)
          .join(" ")

  const setTax = (changes: Partial<RentalTax>) =>
    onChange({ tax: { ...tax, ...changes }, rate })
  const setRule = (changes: Partial<RentalTax>) =>
    setTax({ ...changes, regime: null })

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <Label
            htmlFor={regimes.length > 0 ? `${id}-regime` : undefined}
            className="text-xs font-normal"
          >
            {regimes.length > 0 ? texts.regime : texts.country}
          </Label>
          <span id={`${id}-country`} className="sr-only">
            {texts.country}
          </span>
          <CountrySelect
            value={tax.country}
            onChange={country =>
              onChange(
                applyCountry(settings, country, { hasBuildingAmortized }),
              )
            }
            labelId={`${id}-country`}
            className="h-7 min-w-0 gap-1.5 border-transparent bg-transparent px-1.5 text-xs text-muted-foreground hover:text-foreground"
          />
        </div>
        {regimes.length > 0 && (
          <select
            id={`${id}-regime`}
            value={regime?.id ?? CUSTOM}
            onChange={event => {
              const next = regimes.find(({ id }) => id === event.target.value)
              if (next) {
                onChange(
                  applyRegime(settings, tax.country, next, {
                    hasBuildingAmortized,
                  }),
                )
              } else {
                setRule({})
                setIsOpen(true)
              }
            }}
            aria-describedby={hint ? `${id}-hint` : undefined}
            className={SELECT_CLASS}
          >
            {regimes.map(option => (
              <option key={option.id} value={option.id}>
                {texts.regimes[option.id]}
              </option>
            ))}
            <option value={CUSTOM}>{texts.regimes.custom}</option>
          </select>
        )}
        {hint && (
          <p id={`${id}-hint`} className="text-xs text-muted-foreground">
            {hint}
          </p>
        )}
      </div>

      <PercentField
        key={`${tax.country}-${tax.regime}-rate`}
        label={isFixed ? texts.fixedRate : texts.marginalRate}
        value={rate}
        onChange={value => onChange({ tax, rate: value })}
        hint={isFixed ? undefined : texts.marginalRateHint}
      />

      <div>
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          aria-expanded={isOpen}
          aria-controls={`${id}-rules`}
          className="flex w-full items-start gap-3 rounded-md bg-muted/50 px-3 py-2 text-left text-xs transition-colors hover:bg-muted"
        >
          <span className="min-w-0 flex-1 text-muted-foreground">
            {summaryOf(tax)}
          </span>
          <span className="flex shrink-0 items-center gap-1 font-medium">
            {texts.adjust}
            <ChevronDown
              className={cn(
                "h-3.5 w-3.5 transition-transform",
                isOpen && "rotate-180",
              )}
            />
          </span>
        </button>
        {/* collapsing clips, and would cut the focus ring of the fields */}
        <div className="-mx-1">
          <Collapse open={isOpen} id={`${id}-rules`}>
            <div className="space-y-4 px-1 pb-1">
              <div role="group" aria-labelledby={`${id}-deducted`}>
                <p id={`${id}-deducted`} className="mb-1.5 text-xs">
                  {texts.deducted}
                </p>
                <div className="flex flex-wrap gap-2">
                  {DEDUCTIONS.map(([field, key]) => (
                    <button
                      key={field}
                      type="button"
                      aria-pressed={tax[field]}
                      onClick={() => setRule({ [field]: !tax[field] })}
                      className={cn(
                        "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-xs transition-colors",
                        tax[field]
                          ? "border-foreground/40 bg-muted font-medium"
                          : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {tax[field] && <Check className="h-3.5 w-3.5" />}
                      {texts.deductions[key]}
                    </button>
                  ))}
                </div>
                {DEDUCTIONS.some(([field]) => tax[field]) && (
                  <label className="mt-3 flex items-center justify-between gap-3 text-xs">
                    {texts.whileVacant}
                    <Switch
                      size="sm"
                      checked={tax.deduct_while_vacant}
                      onCheckedChange={deduct_while_vacant =>
                        setRule({ deduct_while_vacant })
                      }
                      aria-label={texts.whileVacant}
                    />
                  </label>
                )}
              </div>

              {tax.deduct_amortizations && (
                <div className="grid grid-cols-2 gap-3">
                  <PercentField
                    label={texts.amortizationRate}
                    value={tax.building_amortization_rate}
                    onChange={building_amortization_rate =>
                      setTax({ building_amortization_rate })
                    }
                  />
                  <PercentField
                    label={texts.buildingShare}
                    value={tax.building_share}
                    onChange={building_share => setTax({ building_share })}
                  />
                  <p className="col-span-2 -mt-1 text-xs text-muted-foreground">
                    {amortizationHint}
                  </p>
                  {otherAmortization}
                </div>
              )}

              <div className="grid grid-cols-2 items-end gap-3">
                <PercentField
                  label={texts.reduction}
                  value={tax.reduction_rate || null}
                  onChange={value => setRule({ reduction_rate: value ?? 0 })}
                />
                <select
                  aria-label={texts.reductionBase}
                  value={tax.reduction_base}
                  onChange={event =>
                    setRule({
                      reduction_base: event.target
                        .value as RentalTaxReductionBase,
                    })
                  }
                  className={SELECT_CLASS}
                >
                  <option value="PROFIT">{texts.reductionBases.PROFIT}</option>
                  <option value="INCOME">{texts.reductionBases.INCOME}</option>
                </select>
                {hasSurcharge && (
                  <PercentField
                    label={texts.surcharge}
                    value={tax.surcharge_rate || null}
                    onChange={value => setRule({ surcharge_rate: value ?? 0 })}
                    className="col-span-2"
                  />
                )}
              </div>

              <label className="flex items-start justify-between gap-3 text-xs">
                <span>
                  {texts.losses}
                  {tax.losses === "COMPENSATED_EXCEPT_INTERESTS" && (
                    <span className="block text-muted-foreground">
                      {texts.lossesExceptInterests}
                    </span>
                  )}
                </span>
                <Switch
                  size="sm"
                  checked={tax.losses !== "NOT_COMPENSATED"}
                  onCheckedChange={isOn =>
                    setRule({
                      losses: isOn
                        ? usualLosses(tax.country)
                        : "NOT_COMPENSATED",
                    })
                  }
                  aria-label={texts.losses}
                />
              </label>
            </div>
          </Collapse>
        </div>
      </div>
    </div>
  )
}
