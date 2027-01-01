import type { ReactNode } from "react"
import { Plus, X } from "lucide-react"

import { useLoanMoney } from "@/components/calculations/loan/chartParts"
import { DateField } from "@/components/calculations/loan/DateField"
import { NumberField } from "@/components/calculations/NumberField"
import { QUIET_BUTTON } from "@/components/calculations/rental/LoanFields"
import { SelectField } from "@/components/calculations/SelectField"
import { useI18n } from "@/i18n"
import { cn, getCurrencySymbol } from "@/lib/utils"
import { InstallmentFrequency } from "@/types/position"
import {
  addPeriods,
  AMORTIZATION_TYPES,
  getInvalidLoanFields,
  loanRanges,
  MAX_RATE_CHANGES,
  newRateChange,
  principalOf,
  toggleDownPaymentUnit,
  toggleTermUnit,
  toggleUnit,
  withAmortization,
  withDownPayment,
  withFrequency,
  withInterestOnly,
  withoutDownPayment,
  type LoanInputs,
  type RateChangeInputs,
  type TermUnit,
} from "@/utils/loanCalculation"

const YEARS_BETWEEN_RATES = 5

/** Only a question until there is something to say. */
export function AskButton({
  onClick,
  isAnother = false,
  children,
}: {
  onClick: () => void
  isAnother?: boolean
  children: ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "col-span-2 inline-flex items-center gap-1 justify-self-start text-left text-xs",
        QUIET_BUTTON,
      )}
    >
      {isAnother && <Plus className="h-3.5 w-3.5" />}
      {children}
    </button>
  )
}

/** In the place of the suffix of a field. */
export function RemoveButton({
  label,
  onClick,
}: {
  label: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={cn(
        "absolute inset-y-1 right-1 flex w-9 items-center justify-center",
        QUIET_BUTTON,
      )}
    >
      <X className="h-4 w-4" />
    </button>
  )
}

function UnitButton({
  field,
  unit,
  otherUnit,
  onClick,
}: {
  field: string
  unit: string
  otherUnit: string
  onClick: () => void
}) {
  const { t } = useI18n()
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={t.calculations.rental.changeUnit
        .replace("{field}", field)
        .replace("{unit}", otherUnit)}
      className="absolute inset-y-1 right-1 min-w-9 rounded bg-muted px-2 text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {unit}
    </button>
  )
}

interface LoanFormProps {
  inputs: LoanInputs
  onChange: (inputs: LoanInputs) => void
  currency: string
  /** The last day of the loan, once it is known. */
  end?: string
  isInstallmentTooLow: boolean
  /** To bring one of the user, if there is any. */
  picker: ReactNode
}

export function LoanForm({
  inputs,
  onChange,
  currency,
  end,
  isInstallmentTooLow,
  picker,
}: LoanFormProps) {
  const { t } = useI18n()
  const texts = t.calculations.loan
  const { drawn } = useLoanMoney(currency)
  const symbol = getCurrencySymbol(currency)
  const ranges = loanRanges(inputs)
  const invalid = getInvalidLoanFields(inputs)
  const {
    amortization,
    downPayment,
    installment,
    interestOnly,
    rateChanges,
    termUnit,
  } = inputs
  const principal = principalOf(inputs)

  const set = (changes: Partial<LoanInputs>) =>
    onChange({ ...inputs, ...changes })
  const setRateChange = (id: string, changes: Partial<RateChangeInputs>) =>
    set({
      rateChanges: rateChanges.map(change =>
        change.id === id ? { ...change, ...changes } : change,
      ),
    })
  const addRateChange = () =>
    set({
      rateChanges: [
        ...rateChanges,
        newRateChange(
          addPeriods(
            rateChanges.at(-1)?.date || inputs.firstInstallment,
            InstallmentFrequency.YEARLY,
            YEARS_BETWEEN_RATES,
          ),
        ),
      ],
    })

  const inAmount = downPayment?.unit === "amount"
  const otherUnit = (unit: TermUnit) =>
    texts.units[unit === "years" ? "installments" : "years"]

  return (
    <div className="grid grid-cols-2 gap-3">
      {downPayment ? (
        <>
          <NumberField
            key="price"
            label={texts.fields.price}
            value={downPayment.price}
            onChange={price => set({ downPayment: { ...downPayment, price } })}
            suffix={symbol}
            className="col-span-2"
          />
          <NumberField
            // a focused input keeps the text it was typed with
            key={`downPayment-${downPayment.unit}`}
            label={texts.fields.downPayment}
            value={downPayment.value}
            onChange={value => set({ downPayment: { ...downPayment, value } })}
            suffix={inAmount ? symbol : "%"}
            range={ranges.downPayment}
            isInvalid={invalid.has("downPayment")}
            hint={
              principal > 0
                ? texts.borrowed.replace("{amount}", drawn(principal))
                : undefined
            }
            className="col-span-2"
            action={
              <UnitButton
                field={texts.fields.downPayment}
                unit={inAmount ? symbol : "%"}
                otherUnit={inAmount ? "%" : symbol}
                onClick={() =>
                  set({ downPayment: toggleDownPaymentUnit(downPayment) })
                }
              />
            }
          />
        </>
      ) : (
        <NumberField
          key="amount"
          label={texts.fields.amount}
          value={inputs.amount}
          onChange={amount => set({ amount })}
          suffix={symbol}
          className="col-span-2"
        />
      )}
      <div className="col-span-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        {downPayment ? (
          <AskButton onClick={() => onChange(withoutDownPayment(inputs))}>
            {texts.withoutDownPayment}
          </AskButton>
        ) : (
          <AskButton onClick={() => onChange(withDownPayment(inputs))}>
            {texts.askDownPayment}
          </AskButton>
        )}
        {picker}
      </div>

      <NumberField
        label={texts.fields.interestRate}
        value={inputs.interestRate}
        onChange={interestRate => set({ interestRate })}
        suffix="%"
        range={ranges.interestRate}
        isInvalid={invalid.has("interestRate")}
      />
      {installment === null ? (
        <NumberField
          key={`term-${termUnit}`}
          label={texts.fields.term}
          value={inputs.term}
          onChange={term => set({ term })}
          suffix={texts.units[termUnit]}
          range={ranges.term}
          isInvalid={invalid.has("term")}
          action={
            <UnitButton
              field={texts.fields.term}
              unit={texts.units[termUnit]}
              otherUnit={otherUnit(termUnit)}
              onClick={() => onChange(toggleTermUnit(inputs))}
            />
          }
        />
      ) : (
        <NumberField
          key="installment"
          label={texts.fields.installment}
          value={installment}
          onChange={value => set({ installment: value })}
          suffix={symbol}
          action={
            <RemoveButton
              label={texts.backToTerm}
              onClick={() => set({ installment: null })}
            />
          }
        />
      )}
      {isInstallmentTooLow && (
        <p className="col-span-2 -mt-1 text-xs text-red-500">
          {texts.installmentTooLow}
        </p>
      )}
      {installment === null && amortization === "CONSTANT_INSTALLMENT" && (
        <AskButton onClick={() => set({ installment: "" })}>
          {texts.askInstallment}
        </AskButton>
      )}

      <SelectField
        label={texts.fields.frequency}
        value={inputs.frequency}
        options={Object.values(InstallmentFrequency)}
        labelOf={frequency => t.enums.installmentFrequency[frequency]}
        onChange={frequency => onChange(withFrequency(inputs, frequency))}
      />
      <DateField
        label={texts.fields.firstInstallment}
        value={inputs.firstInstallment}
        onChange={firstInstallment => set({ firstInstallment })}
      />

      <SelectField
        label={texts.fields.amortization}
        value={amortization}
        options={AMORTIZATION_TYPES}
        labelOf={type => texts.amortizations[type]}
        onChange={type => onChange(withAmortization(inputs, type))}
        className="col-span-2"
      />
      {interestOnly ? (
        <>
          <NumberField
            key={`interestOnly-${interestOnly.unit}`}
            label={texts.fields.interestOnly}
            value={interestOnly.value}
            onChange={value =>
              set({ interestOnly: { ...interestOnly, value } })
            }
            suffix={texts.units[interestOnly.unit]}
            range={ranges.interestOnly}
            isInvalid={invalid.has("interestOnly")}
            hint={texts.interestOnlyHint}
            className="col-span-2"
            action={
              <UnitButton
                field={texts.fields.interestOnly}
                unit={texts.units[interestOnly.unit]}
                otherUnit={otherUnit(interestOnly.unit)}
                onClick={() =>
                  set({
                    interestOnly: toggleUnit(interestOnly, inputs.frequency),
                  })
                }
              />
            }
          />
          <AskButton onClick={() => set({ interestOnly: null })}>
            {texts.withoutInterestOnly}
          </AskButton>
        </>
      ) : (
        amortization !== "INTEREST_ONLY" && (
          <AskButton onClick={() => onChange(withInterestOnly(inputs))}>
            {texts.askInterestOnly}
          </AskButton>
        )
      )}

      {rateChanges.map(change => (
        <fieldset
          key={change.id}
          className="col-span-2 grid min-w-0 grid-cols-2 gap-3 border-t pt-3"
        >
          <DateField
            label={texts.fields.since}
            value={change.date}
            onChange={date => setRateChange(change.id, { date })}
            maxDate={end}
            fromYear={Number(inputs.firstInstallment.slice(0, 4))}
          />
          <NumberField
            label={texts.fields.newRate}
            value={change.interestRate}
            onChange={interestRate =>
              setRateChange(change.id, { interestRate })
            }
            suffix="%"
            action={
              <RemoveButton
                label={texts.removeRateChange}
                onClick={() =>
                  set({ rateChanges: rateChanges.filter(c => c !== change) })
                }
              />
            }
          />
        </fieldset>
      ))}
      {rateChanges.length < MAX_RATE_CHANGES && (
        <AskButton onClick={addRateChange} isAnother={rateChanges.length > 0}>
          {rateChanges.length > 0 ? texts.addRateChange : texts.askRateChange}
        </AskButton>
      )}
    </div>
  )
}
