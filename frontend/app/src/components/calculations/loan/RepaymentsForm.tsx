import { Plus } from "lucide-react"

import { FormSection } from "@/components/calculations/FormSection"
import { DateField } from "@/components/calculations/loan/DateField"
import {
  AskButton,
  RemoveButton,
} from "@/components/calculations/loan/LoanForm"
import { NumberField } from "@/components/calculations/NumberField"
import { ScenarioDot } from "@/components/calculations/rental/ScenarioComparison"
import { SelectField } from "@/components/calculations/SelectField"
import { Button } from "@/components/ui/Button"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn, getCurrencySymbol } from "@/lib/utils"
import {
  copyRepayments,
  effectsOf,
  getInvalidLoanFields,
  loanRanges,
  loanStart,
  MAX_REPAYMENTS,
  newRepayment,
  otherEffect,
  REPAYMENT_FREQUENCIES,
  repaymentError,
  type LoanInputs,
  type LoanScenario,
  type RepaymentInputs,
} from "@/utils/loanCalculation"
import { MAX_SCENARIOS } from "@/utils/rentalScenario"

interface RepaymentsFormProps {
  inputs: LoanInputs
  onFeeChange: (fee: string) => void
  scenarios: LoanScenario[]
  active: LoanScenario | null
  nameOf: (scenario: LoanScenario) => string
  onSelect: (id: string) => void
  onChange: (repayments: RepaymentInputs[]) => void
  /** With the ones of a new scenario, or the usual ones. */
  onAdd: (repayments?: RepaymentInputs[]) => void
  onRemove: (id: string) => void
  currency: string
  end?: string
  isOpen: boolean
  onOpenChange: (isOpen: boolean) => void
}

/** Optional, so it is closed until the user wants to try some repayment. */
export function RepaymentsForm({
  inputs,
  onFeeChange,
  scenarios,
  active,
  nameOf,
  onSelect,
  onChange,
  onAdd,
  onRemove,
  currency,
  end,
  isOpen,
  onOpenChange,
}: RepaymentsFormProps) {
  const { t } = useI18n()
  const texts = t.calculations.loan
  const { single, plural } = t.calculations.saved.scenarios
  const isFull = scenarios.length >= MAX_SCENARIOS
  const isFeeInvalid = getInvalidLoanFields(inputs).has("fee")
  const hasOtherEffect = effectsOf(inputs).length > 1

  return (
    <FormSection
      title={texts.sections.repayments}
      collapsible
      forceOpen={isFeeInvalid}
      open={isOpen}
      onOpenChange={onOpenChange}
      aside={
        scenarios.length === 0
          ? null
          : scenarios.length === 1
            ? single
            : plural.replace("{count}", String(scenarios.length))
      }
    >
      {!active ? (
        <div className="col-span-2 space-y-3">
          <p className="text-xs text-muted-foreground">
            {texts.repayments.hint}
          </p>
          <Button variant="outline" size="sm" onClick={() => onAdd()}>
            <Plus className="mr-1.5 h-4 w-4" />
            {texts.repayments.add}
          </Button>
        </div>
      ) : (
        <>
          {scenarios.length > 1 && (
            <div className="col-span-2 flex flex-wrap gap-1.5">
              {scenarios.map(scenario => (
                <button
                  key={scenario.id}
                  type="button"
                  aria-pressed={scenario === active}
                  onClick={() => onSelect(scenario.id)}
                  className={cn(
                    "inline-flex h-8 max-w-full items-center gap-2 rounded-full border px-3 text-xs transition-colors",
                    scenario === active
                      ? "border-foreground/40 bg-muted font-medium"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  <ScenarioDot scenario={scenario} />
                  <span className="truncate">
                    <Sensitive>{nameOf(scenario)}</Sensitive>
                  </span>
                </button>
              ))}
            </div>
          )}

          {active.repayments.map((repayment, index) => (
            <RepaymentFields
              key={repayment.id}
              repayment={repayment}
              inputs={inputs}
              currency={currency}
              end={end}
              isFirst={index === 0}
              onChange={changes =>
                onChange(
                  active.repayments.map(r =>
                    r === repayment ? { ...r, ...changes } : r,
                  ),
                )
              }
              onRemove={() =>
                active.repayments.length > 1
                  ? onChange(active.repayments.filter(r => r !== repayment))
                  : onRemove(active.id)
              }
            />
          ))}

          <div className="col-span-2 flex flex-col items-start gap-2.5">
            {active.repayments.length < MAX_REPAYMENTS && (
              <AskButton
                isAnother
                onClick={() =>
                  onChange([
                    ...active.repayments,
                    newRepayment({
                      ...active.repayments.at(-1),
                      frequency: "ONCE",
                      until: "",
                    }),
                  ])
                }
              >
                {texts.repayments.another}
              </AskButton>
            )}
            {!isFull && (
              <>
                {hasOtherEffect && (
                  <AskButton
                    isAnother
                    onClick={() =>
                      onAdd(
                        copyRepayments(active.repayments, ({ effect }) => ({
                          effect: otherEffect(effect),
                        })),
                      )
                    }
                  >
                    {
                      texts.repayments.compareWith[
                        otherEffect(active.repayments[0].effect)
                      ]
                    }
                  </AskButton>
                )}
                <AskButton isAnother onClick={() => onAdd()}>
                  {t.calculations.savings.addScenario}
                </AskButton>
              </>
            )}
            {scenarios.length > 1 && (
              <AskButton onClick={() => onRemove(active.id)}>
                {t.calculations.savings.removeScenario}
              </AskButton>
            )}
          </div>

          <NumberField
            label={texts.fields.fee}
            value={inputs.fee}
            onChange={onFeeChange}
            suffix="%"
            hint={texts.feeHint}
            range={loanRanges(inputs).fee}
            isInvalid={isFeeInvalid}
            className="col-span-2"
          />
        </>
      )}
    </FormSection>
  )
}

interface RepaymentFieldsProps {
  repayment: RepaymentInputs
  inputs: LoanInputs
  currency: string
  end?: string
  isFirst: boolean
  onChange: (changes: Partial<RepaymentInputs>) => void
  onRemove: () => void
}

function RepaymentFields({
  repayment,
  inputs,
  currency,
  end,
  isFirst,
  onChange,
  onRemove,
}: RepaymentFieldsProps) {
  const { t } = useI18n()
  const texts = t.calculations.loan.repayments
  const isRepeated = repayment.frequency !== "ONCE"
  const effects = effectsOf(inputs)
  const error = repaymentError(repayment, inputs)
  const fromYear = Number(loanStart(inputs).slice(0, 4))

  return (
    <fieldset
      className={cn(
        "col-span-2 grid min-w-0 grid-cols-2 gap-3",
        !isFirst && "border-t pt-3",
      )}
    >
      <NumberField
        label={texts.amount}
        value={repayment.amount}
        onChange={amount => onChange({ amount })}
        suffix={getCurrencySymbol(currency)}
        action={<RemoveButton label={texts.remove} onClick={onRemove} />}
      />
      <SelectField
        label={texts.frequency}
        value={repayment.frequency}
        options={REPAYMENT_FREQUENCIES}
        labelOf={frequency => texts.frequencies[frequency]}
        onChange={frequency => onChange({ frequency })}
      />
      <DateField
        label={isRepeated ? texts.since : texts.date}
        value={repayment.date}
        onChange={date => onChange({ date })}
        maxDate={end}
        fromYear={fromYear}
        error={error === "beforeLoan" ? texts.errors.beforeLoan : undefined}
        className={isRepeated ? undefined : "col-span-2"}
      />
      {isRepeated && (
        <div className="min-w-0 space-y-1">
          <DateField
            label={texts.until}
            value={repayment.until}
            onChange={until => onChange({ until })}
            placeholder={texts.untilTheEnd}
            maxDate={end}
            fromYear={fromYear}
            error={
              error === "untilBeforeDate"
                ? texts.errors.untilBeforeDate
                : undefined
            }
          />
          {repayment.until && (
            <AskButton onClick={() => onChange({ until: "" })}>
              {texts.untilTheEnd}
            </AskButton>
          )}
        </div>
      )}
      {effects.length > 1 && (
        <div
          role="group"
          aria-label={texts.effect}
          className="col-span-2 grid grid-cols-2 gap-1 rounded-md bg-muted p-1"
        >
          {effects.map(effect => (
            <button
              key={effect}
              type="button"
              aria-pressed={repayment.effect === effect}
              onClick={() => onChange({ effect })}
              className={cn(
                "h-8 rounded-sm text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                repayment.effect === effect
                  ? "bg-background font-medium shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {texts.effects[effect]}
            </button>
          ))}
        </div>
      )}
    </fieldset>
  )
}
