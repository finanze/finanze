import { useId, useState, type ReactNode } from "react"
import { ChevronDown, Trash2 } from "lucide-react"

import { ScenarioDot } from "@/components/calculations/rental/ScenarioComparison"
import { Button } from "@/components/ui/Button"
import { Card, CardContent } from "@/components/ui/Card"
import { Collapse } from "@/components/ui/Collapse"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Input } from "@/components/ui/Input"
import { Label } from "@/components/ui/Label"
import { Slider } from "@/components/ui/Slider"
import { useI18n } from "@/i18n"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { parseNumberInput } from "@/utils/manualData"
import {
  FIELD_RANGES,
  getInvalidFields,
  toggleUnit,
  type RentalScenario,
  type RentalScenarioInputs,
  type ScenarioField,
} from "@/utils/rentalScenario"

interface ScenarioFormProps {
  scenario: RentalScenario
  defaultName: string
  currency: string
  onChange: (changes: Partial<RentalScenario>) => void
  onRemove?: () => void
  /** Kept in sight on small screens, where the results are below the form. */
  summary: ReactNode
  footer: ReactNode
}

interface FieldProps {
  field: ScenarioField
  /** Shown after the number: percent, years or the currency by default. */
  suffix?: string
  placeholder?: string
  className?: string
}

const TAX_FIELDS: ScenarioField[] = ["marginalTaxRate", "yearlyAmortization"]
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
  onChange,
  onRemove,
  summary,
  footer,
}: ScenarioFormProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental
  const { inputs } = scenario
  const formId = useId()
  const symbol = getCurrencySymbol(currency)
  const invalid = getInvalidFields(inputs)

  const setInputs = (changes: Partial<RentalScenarioInputs>) =>
    onChange({ inputs: { ...inputs, ...changes } })

  const renderField = ({
    field,
    suffix = symbol,
    placeholder = "0",
    className,
  }: FieldProps) => {
    const range = FIELD_RANGES[field]
    const isInvalid = invalid.has(field)
    const id = `${formId}-${field}`
    const hasUnit = field === "expenses" || field === "financed"
    const inAmount = hasUnit && inputs[`${field}Unit`] === "amount"
    const otherUnit = inAmount ? "%" : symbol

    return (
      <div key={field} className={cn("min-w-0 space-y-1.5", className)}>
        <Label htmlFor={id} className="block truncate text-xs font-normal">
          {texts.fields[field]}
        </Label>
        <div className="relative">
          <DecimalInput
            // a focused input keeps the text it was typed with
            key={`${scenario.id}-${inAmount}`}
            id={id}
            value={inputs[field]}
            onStringChange={value => setInputs({ [field]: value })}
            placeholder={placeholder}
            allowNegative={(range?.min ?? 0) < 0}
            suffix={hasUnit ? undefined : suffix}
            aria-invalid={isInvalid}
            aria-describedby={isInvalid ? `${id}-range` : undefined}
            className={cn(
              suffix.length > 1 && "pr-14",
              hasUnit && "pr-12",
              isInvalid && "border-red-500 focus-visible:ring-red-500",
            )}
          />
          {hasUnit && (
            <button
              type="button"
              onClick={() => onChange({ inputs: toggleUnit(inputs, field) })}
              aria-label={texts.changeUnit
                .replace("{field}", texts.fields[field])
                .replace("{unit}", otherUnit)}
              className="absolute inset-y-1 right-1 min-w-9 rounded bg-muted px-2 text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {inAmount ? symbol : "%"}
            </button>
          )}
        </div>
        {isInvalid && range && (
          <p id={`${id}-range`} className="text-xs text-red-500">
            {texts.range
              .replace("{min}", String(range.min))
              .replace("{max}", String(range.max))}
          </p>
        )}
      </div>
    )
  }

  const hasLoan = (parseNumberInput(inputs.financed) ?? 0) > 0

  return (
    <Card className="-mx-6 rounded-none border-x-0 md:mx-0 md:rounded-lg md:border-x">
      <CardContent className="space-y-5 p-4 sm:p-5">
        <div className="sticky top-[var(--safe-area-inset-top,0px)] z-20 -mx-4 flex items-center gap-2 bg-card px-4 py-1 sm:-mx-5 sm:px-5 lg:static lg:py-0">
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
          {onRemove && (
            <Button
              variant="ghost"
              size="sm"
              onClick={onRemove}
              aria-label={t.calculations.savings.removeScenario}
              className="h-9 w-9 shrink-0 p-0 text-muted-foreground"
            >
              <Trash2 className="h-4 w-4" />
            </Button>
          )}
        </div>

        <Section title={texts.sections.purchase}>
          {renderField({ field: "price", className: "col-span-2" })}
          {renderField({ field: "expenses" })}
          {renderField({ field: "renovation" })}
        </Section>

        <Section title={texts.sections.financing}>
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
        </Section>

        <Section title={texts.sections.rental}>
          {renderField({ field: "rent", className: "col-span-2" })}
          {renderField({ field: "yearlyCosts" })}
          {renderField({ field: "vacancyRate", suffix: "%" })}
        </Section>

        <Section
          title={texts.sections.taxes}
          collapsible
          forceOpen={TAX_FIELDS.some(field => invalid.has(field))}
        >
          {renderField({ field: "marginalTaxRate", suffix: "%" })}
          {renderField({ field: "yearlyAmortization" })}
        </Section>

        <Section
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
        </Section>

        {footer}
      </CardContent>
    </Card>
  )
}

interface SectionProps {
  title: string
  children: ReactNode
  collapsible?: boolean
  /** Keeps it open while something inside needs to be corrected. */
  forceOpen?: boolean
}

function Section({ title, children, collapsible, forceOpen }: SectionProps) {
  const [open, setOpen] = useState(false)
  const contentId = useId()
  const fields = <div className="grid grid-cols-2 gap-3">{children}</div>

  if (!collapsible) {
    return (
      <section className="space-y-3">
        <h3 className="text-sm font-medium">{title}</h3>
        {fields}
      </section>
    )
  }

  const isOpen = open || Boolean(forceOpen)
  return (
    <section className="space-y-3 border-t pt-4">
      <h3>
        <button
          type="button"
          onClick={() => setOpen(!isOpen)}
          aria-expanded={isOpen}
          aria-controls={contentId}
          className="flex w-full items-center justify-between text-sm font-medium"
        >
          {title}
          <ChevronDown
            className={cn(
              "h-4 w-4 text-muted-foreground transition-transform",
              isOpen && "rotate-180",
            )}
          />
        </button>
      </h3>
      <Collapse open={isOpen} id={contentId}>
        {fields}
      </Collapse>
    </section>
  )
}
