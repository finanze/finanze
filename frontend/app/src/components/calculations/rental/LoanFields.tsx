import { Plus, X } from "lucide-react"

import { NumberField } from "@/components/calculations/rental/NumberField"
import { useI18n } from "@/i18n"
import {
  EXTRA_LOAN_RANGES,
  getInvalidLoanFields,
  MAX_EXTRA_LOANS,
  newExtraLoan,
  type ExtraLoanInputs,
} from "@/utils/rentalScenario"

export const QUIET_BUTTON =
  "text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"

interface PledgeFieldProps {
  value: string | null
  onChange: (value: string | null) => void
  symbol: string
}

/** Only a question until there is something to say. */
export function PledgeField({ value, onChange, symbol }: PledgeFieldProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental.loan

  if (value === null) {
    return (
      <button
        type="button"
        onClick={() => onChange("")}
        className={`col-span-2 -mt-1 justify-self-start text-xs ${QUIET_BUTTON}`}
      >
        {texts.askPledged}
      </button>
    )
  }
  return (
    <NumberField
      label={texts.pledged}
      value={value}
      onChange={onChange}
      suffix={symbol}
      hint={texts.pledgedHint}
      className="col-span-2"
      action={
        <button
          type="button"
          onClick={() => onChange(null)}
          aria-label={texts.removePledged}
          className={`absolute inset-y-1 right-1 flex w-9 items-center justify-center ${QUIET_BUTTON}`}
        >
          <X className="h-4 w-4" />
        </button>
      }
    />
  )
}

interface ExtraLoansProps {
  loans: ExtraLoanInputs[]
  onChange: (loans: ExtraLoanInputs[]) => void
  symbol: string
}

/** Loans apart from the main one, with a button to add more. */
export function ExtraLoans({ loans, onChange, symbol }: ExtraLoansProps) {
  const { t } = useI18n()
  const texts = t.calculations.rental

  const update = (id: string, changes: Partial<ExtraLoanInputs>) =>
    onChange(
      loans.map(loan => (loan.id === id ? { ...loan, ...changes } : loan)),
    )

  return (
    <>
      {loans.map(loan => {
        const invalid = getInvalidLoanFields(loan)
        return (
          <fieldset
            key={loan.id}
            className="col-span-2 grid min-w-0 grid-cols-2 gap-3 border-t pt-3"
          >
            <NumberField
              label={texts.loan.title}
              value={loan.amount}
              onChange={amount => update(loan.id, { amount })}
              suffix={symbol}
              className="col-span-2"
              action={
                <button
                  type="button"
                  onClick={() => onChange(loans.filter(l => l !== loan))}
                  aria-label={texts.loan.remove}
                  className={`absolute inset-y-1 right-1 flex w-9 items-center justify-center ${QUIET_BUTTON}`}
                >
                  <X className="h-4 w-4" />
                </button>
              }
            />
            <NumberField
              label={texts.fields.interestRate}
              value={loan.interestRate}
              onChange={interestRate => update(loan.id, { interestRate })}
              suffix="%"
              range={EXTRA_LOAN_RANGES.interestRate}
              isInvalid={invalid.has("interestRate")}
            />
            <NumberField
              label={texts.fields.loanYears}
              value={loan.years}
              onChange={years => update(loan.id, { years })}
              suffix={texts.years}
              range={EXTRA_LOAN_RANGES.years}
              isInvalid={invalid.has("years")}
            />
            <PledgeField
              value={loan.pledged}
              onChange={pledged => update(loan.id, { pledged })}
              symbol={symbol}
            />
          </fieldset>
        )
      })}
      {loans.length < MAX_EXTRA_LOANS && (
        <button
          type="button"
          onClick={() => onChange([...loans, newExtraLoan()])}
          className={`col-span-2 inline-flex items-center gap-1 justify-self-start text-xs ${QUIET_BUTTON}`}
        >
          <Plus className="h-3.5 w-3.5" />
          {texts.loan.add}
        </button>
      )}
    </>
  )
}
