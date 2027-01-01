import type { ReactNode } from "react"
import { Copy, Eraser, Trash2 } from "lucide-react"

import { FormSection } from "@/components/calculations/FormSection"
import {
  ExtraLoans,
  PledgeField,
} from "@/components/calculations/rental/LoanFields"
import { NumberField } from "@/components/calculations/NumberField"
import { ScenarioDot } from "@/components/calculations/rental/ScenarioComparison"
import { Button } from "@/components/ui/Button"
import { Card, CardContent } from "@/components/ui/Card"
import { Input } from "@/components/ui/Input"
import { Sensitive } from "@/components/ui/Sensitive"
import { Slider } from "@/components/ui/Slider"
import { RentalTaxFields } from "@/components/real-estate/RentalTaxFields"
import { RentalTaxResult } from "@/components/real-estate/RentalTaxResult"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { getCurrencySymbol } from "@/lib/utils"
import type { RentalAnalysis } from "@/types/rental"
import { parseNumberInput } from "@/utils/manualData"
import { pickRentalReturns } from "@/utils/rental"
import {
  BUYER_RANGES,
  FIELD_RANGES,
  getInvalidBuyerFields,
  getInvalidFields,
  hasBuildingAmortized,
  taxSettingsOf,
  toggleUnit,
  withTaxSettings,
  type BuyerInputs,
  type RentalScenario,
  type RentalScenarioInputs,
  type ScenarioField,
} from "@/utils/rentalScenario"

interface ScenarioFormProps {
  scenario: RentalScenario
  defaultName: string
  currency: string
  analysis: RentalAnalysis | null
  onChange: (changes: Partial<RentalScenario>) => void
  /** The same for every scenario. */
  buyer: BuyerInputs
  onBuyerChange: (buyer: BuyerInputs) => void
  /** The ones that cannot be used now are left out. */
  onDuplicate?: () => void
  onClear?: () => void
  onRemove?: () => void
  /** Kept in sight on small screens, where the results are below the form. */
  summary: ReactNode
  footer: ReactNode
}

interface FieldProps {
  field: ScenarioField
  /** The currency by default. */
  suffix?: string
  placeholder?: string
  /** Null to leave out the usual one. */
  hint?: string | null
  className?: string
}

const SALE_FIELDS: ScenarioField[] = [
  "saleYears",
  "saleExpenses",
  "valueGrowth",
  "rentGrowth",
  "costGrowth",
  "marketValue",
]

export function ScenarioForm({
  scenario,
  defaultName,
  currency,
  analysis,
  onChange,
  buyer,
  onBuyerChange,
  onDuplicate,
  onClear,
  onRemove,
  summary,
  footer,
}: ScenarioFormProps) {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental
  const { inputs } = scenario
  const symbol = getCurrencySymbol(currency)
  const invalid = getInvalidFields(inputs)
  const taxSettings = taxSettingsOf(inputs)
  const returns = pickRentalReturns(analysis, true)
  const invalidBuyer = getInvalidBuyerFields(buyer)
  const fieldHints: Partial<Record<ScenarioField, string>> = texts.fieldHints
  const buyerHints: Partial<Record<keyof BuyerInputs, string>> =
    texts.buyer.hints

  const setInputs = (changes: Partial<RentalScenarioInputs>) =>
    onChange({ inputs: { ...inputs, ...changes } })

  const renderField = ({
    field,
    suffix = symbol,
    placeholder,
    hint = fieldHints[field],
    className,
  }: FieldProps) => {
    const hasUnit = field === "expenses" || field === "financed"
    const inAmount = hasUnit && inputs[`${field}Unit`] === "amount"

    return (
      <NumberField
        // a focused input keeps the text it was typed with
        key={`${scenario.id}-${field}-${inAmount}`}
        label={texts.fields[field]}
        value={inputs[field]}
        onChange={value => setInputs({ [field]: value })}
        suffix={suffix}
        hint={hint ?? undefined}
        placeholder={placeholder}
        range={FIELD_RANGES[field]}
        isInvalid={invalid.has(field)}
        className={className}
        action={
          hasUnit && (
            <button
              type="button"
              onClick={() => onChange({ inputs: toggleUnit(inputs, field) })}
              aria-label={texts.changeUnit
                .replace("{field}", texts.fields[field])
                .replace("{unit}", inAmount ? "%" : symbol)}
              className="absolute inset-y-1 right-1 min-w-9 rounded bg-muted px-2 text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {inAmount ? symbol : "%"}
            </button>
          )
        }
      />
    )
  }

  const renderBuyerField = (field: keyof BuyerInputs, suffix = symbol) => (
    <NumberField
      key={field}
      label={texts.buyer.fields[field]}
      value={buyer[field]}
      onChange={value => onBuyerChange({ ...buyer, [field]: value })}
      suffix={suffix}
      hint={buyerHints[field]}
      range={BUYER_RANGES[field]}
      isInvalid={invalidBuyer.has(field)}
    />
  )

  const hasLoan = (parseNumberInput(inputs.financed) ?? 0) > 0
  const actions = [
    { label: texts.duplicate, Icon: Copy, onClick: onDuplicate },
    { label: texts.clear, Icon: Eraser, onClick: onClear },
    {
      label: t.calculations.savings.removeScenario,
      Icon: Trash2,
      onClick: onRemove,
    },
  ].filter(action => action.onClick)

  return (
    <Card className="-mx-6 rounded-none border-x-0 md:mx-0 md:rounded-lg md:border-x">
      <CardContent className="space-y-5 p-4 sm:p-5">
        {/* the space above keeps both lines clear of the blur under the status bar */}
        <div className="sticky top-[min(1rem,var(--safe-area-inset-top,0px))] z-20 -mx-4 -mt-4 flex items-center gap-2 bg-card px-4 pb-1 pt-[min(1.75rem,calc(1rem+var(--safe-area-inset-top,0px)))] sm:-mx-5 sm:px-5 lg:static lg:mt-0 lg:py-0">
          <ScenarioDot scenario={scenario} />
          <Input
            value={scenario.name}
            onChange={event => onChange({ name: event.target.value })}
            placeholder={defaultName}
            aria-label={texts.scenarioName}
            maxLength={40}
            className="h-9 min-w-0 border-transparent bg-transparent px-2 text-base font-semibold placeholder:text-foreground hover:border-input"
          />
          <div className="shrink-0 lg:hidden">{summary}</div>
          {actions.length > 0 && (
            <div className="flex shrink-0">
              {actions.map(({ label, Icon, onClick }) => (
                <Button
                  key={label}
                  variant="ghost"
                  size="sm"
                  onClick={onClick}
                  aria-label={label}
                  title={label}
                  className="h-9 w-8 p-0 text-muted-foreground"
                >
                  <Icon className="h-4 w-4" />
                </Button>
              ))}
            </div>
          )}
        </div>

        <FormSection title={texts.sections.purchase}>
          {renderField({ field: "price", className: "col-span-2" })}
          {renderField({ field: "expenses" })}
          {renderField({ field: "renovation" })}
        </FormSection>

        <FormSection title={texts.sections.financing}>
          {renderField({ field: "financed", className: "col-span-2" })}
          {inputs.financedUnit === "rate" && (
            <Slider
              value={parseNumberInput(inputs.financed)}
              onValueChange={value => setInputs({ financed: String(value) })}
              min={0}
              max={100}
              step={5}
              showValue={false}
              aria-label={texts.fields.financed}
              className="col-span-2 -mt-1"
            />
          )}
          {hasLoan && renderField({ field: "interestRate", suffix: "%" })}
          {hasLoan && renderField({ field: "loanYears", suffix: texts.years })}
          {hasLoan && (
            <PledgeField
              key={`${scenario.id}-pledged`}
              value={inputs.pledged}
              onChange={pledged => setInputs({ pledged })}
              symbol={symbol}
            />
          )}
          <ExtraLoans
            key={`${scenario.id}-loans`}
            loans={inputs.extraLoans}
            onChange={extraLoans => setInputs({ extraLoans })}
            symbol={symbol}
          />
        </FormSection>

        <FormSection title={texts.sections.rental}>
          {renderField({ field: "rent", className: "col-span-2" })}
          {renderField({ field: "yearlyCosts" })}
          {renderField({ field: "vacancyRate", suffix: "%" })}
        </FormSection>

        <FormSection
          title={texts.sections.taxes}
          collapsible
          aside={
            taxSettings.rate === null ? (
              t.realEstate.taxes.addRate
            ) : returns?.tax != null ? (
              <Sensitive>
                {t.realEstate.taxes.perYear.replace(
                  "{amount}",
                  formatCurrency(returns.tax * 12, locale, currency),
                )}
              </Sensitive>
            ) : null
          }
        >
          <div className="col-span-2 space-y-3">
            <RentalTaxFields
              key={scenario.id}
              settings={taxSettings}
              onChange={settings =>
                onChange({ inputs: withTaxSettings(inputs, settings) })
              }
              hasBuildingAmortized={hasBuildingAmortized(inputs)}
              otherAmortization={renderField({
                field: "yearlyAmortization",
                className: "col-span-2",
                ...(hasBuildingAmortized(inputs) && { hint: null }),
              })}
            />
            {returns && taxSettings.rate !== null && (
              <RentalTaxResult
                returns={returns}
                settings={taxSettings}
                currency={currency}
                months={12}
              />
            )}
          </div>
        </FormSection>

        <FormSection
          title={texts.sections.sale}
          collapsible
          forceOpen={SALE_FIELDS.some(field => invalid.has(field))}
        >
          {renderField({ field: "saleYears", suffix: texts.years })}
          {renderField({ field: "saleExpenses", suffix: "%" })}
          {renderField({ field: "valueGrowth", suffix: "%" })}
          {renderField({ field: "rentGrowth", suffix: "%" })}
          {renderField({ field: "costGrowth", suffix: "%" })}
          {renderField({
            field: "marketValue",
            placeholder: inputs.price || "0",
          })}
        </FormSection>

        <FormSection
          title={texts.sections.buyer}
          collapsible
          forceOpen={invalidBuyer.size > 0}
        >
          <p className="col-span-2 text-xs text-muted-foreground">
            {texts.buyer.hint}
          </p>
          {renderBuyerField("income")}
          {renderBuyerField("installments")}
          {renderBuyerField("maxDebtRatio", "%")}
          {renderBuyerField("rentShare", "%")}
          {renderBuyerField("availableCash")}
        </FormSection>

        {footer}
      </CardContent>
    </Card>
  )
}
