import {
  addDays,
  addMonths,
  differenceInCalendarDays,
  differenceInMonths,
  format,
  parseISO,
  startOfMonth,
} from "date-fns"

import { FlowFrequency } from "@/types"
import type {
  AmortizationType,
  LoanRepaymentRequest,
  LoanSchedule,
  LoanSimulationRequest,
  RepaymentEffect,
} from "@/types/loanSimulation"
import {
  InstallmentFrequency,
  InterestType,
  ProductType,
  type EntitiesPosition,
  type Loan,
  type Loans,
} from "@/types/position"
import type { SavedCalculation, SavedData } from "@/types/savedCalculation"
import { parseNumberInput } from "@/utils/manualData"
import {
  isWithin,
  MAX_SCENARIOS,
  type AmountUnit,
  type FieldRange,
} from "@/utils/rentalScenario"

export const MAX_LOAN_YEARS = 50
export const MAX_RATE_CHANGES = 10
export const MAX_REPAYMENTS = 20
/** More points than these would not be told apart in the chart. */
const MAX_RETURN_STEPS = 60
const MONTHS_PER_YEAR = 12

/** The days or months of each period of the ones that are not twice a month. */
const PERIODS: Record<
  InstallmentFrequency,
  { days?: number; months?: number }
> = {
  [InstallmentFrequency.WEEKLY]: { days: 7 },
  [InstallmentFrequency.BIWEEKLY]: { days: 14 },
  [InstallmentFrequency.SEMIMONTHLY]: {},
  [InstallmentFrequency.MONTHLY]: { months: 1 },
  [InstallmentFrequency.BIMONTHLY]: { months: 2 },
  [InstallmentFrequency.QUARTERLY]: { months: 3 },
  [InstallmentFrequency.SEMIANNUAL]: { months: 6 },
  [InstallmentFrequency.YEARLY]: { months: 12 },
}

export const INSTALLMENTS_PER_YEAR: Record<InstallmentFrequency, number> = {
  [InstallmentFrequency.WEEKLY]: 52,
  [InstallmentFrequency.BIWEEKLY]: 26,
  [InstallmentFrequency.SEMIMONTHLY]: 24,
  [InstallmentFrequency.MONTHLY]: 12,
  [InstallmentFrequency.BIMONTHLY]: 6,
  [InstallmentFrequency.QUARTERLY]: 4,
  [InstallmentFrequency.SEMIANNUAL]: 2,
  [InstallmentFrequency.YEARLY]: 1,
}

export const REPAYMENT_FREQUENCIES = [
  "ONCE",
  FlowFrequency.MONTHLY,
  FlowFrequency.QUARTERLY,
  FlowFrequency.YEARLY,
] as const
export type RepaymentFrequency = (typeof REPAYMENT_FREQUENCIES)[number]

export const REPAYMENT_EFFECTS: RepaymentEffect[] = ["TERM", "INSTALLMENT"]

export const AMORTIZATION_TYPES: AmortizationType[] = [
  "CONSTANT_INSTALLMENT",
  "CONSTANT_PRINCIPAL",
  "INTEREST_ONLY",
]

export type TermUnit = "years" | "installments"

/** A length of time and how it was typed. */
export interface TermInputs {
  value: string
  unit: TermUnit
}

/** What is bought and how much of it is paid without the loan. */
export interface DownPaymentInputs {
  price: string
  value: string
  unit: AmountUnit
}

export interface RateChangeInputs {
  id: string
  date: string
  interestRate: string
}

/** What is typed about the loan, as text. Rates are percentages. */
export interface LoanInputs {
  amount: string
  /** Null unless the amount is worked out from it. */
  downPayment: DownPaymentInputs | null
  interestRate: string
  term: string
  termUnit: TermUnit
  /** Null while the term is the known one. */
  installment: string | null
  frequency: InstallmentFrequency
  amortization: AmortizationType
  /** How long only interests are paid at first. Null if it is not the case. */
  interestOnly: TermInputs | null
  firstInstallment: string
  rateChanges: RateChangeInputs[]
  fee: string
}

export interface RepaymentInputs {
  id: string
  amount: string
  date: string
  frequency: RepaymentFrequency
  /** Empty to repeat it until the loan ends. */
  until: string
  effect: RepaymentEffect
}

export interface LoanScenario {
  id: string
  /** Which colour it has, from zero. */
  slot: number
  repayments: RepaymentInputs[]
}

/** Everything that is typed in the calculator, which is what gets saved. */
export interface LoanCalculation {
  inputs: LoanInputs
  scenarios: LoanScenario[]
  selectedId: string | null
  /** What the money of the repayments would yield instead, as a percentage. */
  expectedReturn: number
}

export type LoanField =
  "downPayment" | "interestRate" | "term" | "interestOnly" | "fee"

let lastId = 0
const newId = () => `${Date.now()}-${lastId++}`

const numberOf = (text: string) => parseNumberInput(text) ?? 0

const amountText = (value: number) => String(Number(value.toFixed(2)))

/** Without the noise of dividing decimals. */
const fraction = (percentage: number) => Number((percentage / 100).toFixed(8))

const toText = (date: Date) => format(date, "yyyy-MM-dd")

/** Always from the first date, so a day 31 is not lost after a short month. */
export function addPeriods(
  date: string,
  frequency: InstallmentFrequency,
  count: number,
) {
  const first = parseISO(date)
  const { days, months } = PERIODS[frequency]
  if (days) return toText(addDays(first, days * count))
  if (months) return toText(addMonths(first, months * count))
  const half = Math.abs(count % 2)
  return toText(addDays(addMonths(first, (count - half) / 2), 15 * half))
}

export const newLoanInputs = (): LoanInputs => ({
  amount: "",
  downPayment: null,
  interestRate: "3",
  term: "25",
  termUnit: "years",
  installment: null,
  frequency: InstallmentFrequency.MONTHLY,
  amortization: "CONSTANT_INSTALLMENT",
  interestOnly: null,
  firstInstallment: toText(startOfMonth(addMonths(new Date(), 1))),
  rateChanges: [],
  fee: "",
})

export const newLoanCalculation = (
  inputs: LoanInputs = newLoanInputs(),
): LoanCalculation => ({
  inputs,
  scenarios: [],
  selectedId: null,
  expectedReturn: 2,
})

export const principalOf = ({ amount, downPayment }: LoanInputs) => {
  if (!downPayment) return numberOf(amount)
  const price = numberOf(downPayment.price)
  const value = numberOf(downPayment.value)
  return Math.max(
    0,
    Number(
      (downPayment.unit === "rate"
        ? price * (1 - value / 100)
        : price - value
      ).toFixed(2),
    ),
  )
}

const DEFAULT_DOWN_PAYMENT = 20

/** The price that leaves the same loan, to begin with. */
export const withDownPayment = (inputs: LoanInputs): LoanInputs => ({
  ...inputs,
  downPayment: {
    price: inputs.amount.trim()
      ? amountText(numberOf(inputs.amount) / (1 - DEFAULT_DOWN_PAYMENT / 100))
      : "",
    value: String(DEFAULT_DOWN_PAYMENT),
    unit: "rate",
  },
})

export const withoutDownPayment = (inputs: LoanInputs): LoanInputs => ({
  ...inputs,
  amount: principalOf(inputs) > 0 ? amountText(principalOf(inputs)) : "",
  downPayment: null,
})

/** The same down payment, written in the other unit. */
export function toggleDownPaymentUnit(
  downPayment: DownPaymentInputs,
): DownPaymentInputs {
  const price = numberOf(downPayment.price)
  const value = numberOf(downPayment.value)
  const isRate = downPayment.unit === "rate"
  return {
    ...downPayment,
    unit: isRate ? "amount" : "rate",
    value:
      price > 0
        ? amountText(isRate ? (price * value) / 100 : (value / price) * 100)
        : "",
  }
}

/** The same time, written in the other unit. */
export function toggleUnit(
  { value, unit }: TermInputs,
  frequency: InstallmentFrequency,
): TermInputs {
  const time = parseNumberInput(value)
  const perYear = INSTALLMENTS_PER_YEAR[frequency]
  const isYears = unit === "years"
  return {
    unit: isYears ? "installments" : "years",
    value:
      time === null
        ? ""
        : amountText(isYears ? Math.round(time * perYear) : time / perYear),
  }
}

export const termOf = ({ term, termUnit }: LoanInputs): TermInputs => ({
  value: term,
  unit: termUnit,
})

export function toggleTermUnit(inputs: LoanInputs): LoanInputs {
  const { value, unit } = toggleUnit(termOf(inputs), inputs.frequency)
  return { ...inputs, term: value, termUnit: unit }
}

const installmentsIn = (
  { value, unit }: TermInputs,
  frequency: InstallmentFrequency,
) =>
  Math.round(
    numberOf(value) * (unit === "years" ? INSTALLMENTS_PER_YEAR[frequency] : 1),
  )

/** The term is kept, although the installments are others. */
export function withFrequency(
  inputs: LoanInputs,
  frequency: InstallmentFrequency,
): LoanInputs {
  const convert = ({ value, unit }: TermInputs): TermInputs => ({
    unit,
    value:
      unit === "installments" && value.trim()
        ? String(
            Math.max(
              1,
              Math.round(
                (numberOf(value) * INSTALLMENTS_PER_YEAR[frequency]) /
                  INSTALLMENTS_PER_YEAR[inputs.frequency],
              ),
            ),
          )
        : value,
  })
  return {
    ...inputs,
    frequency,
    term: convert(termOf(inputs)).value,
    interestOnly: inputs.interestOnly && convert(inputs.interestOnly),
  }
}

/** Without what makes no sense for a loan that is paid back in that way. */
export const withAmortization = (
  inputs: LoanInputs,
  amortization: AmortizationType,
): LoanInputs => ({
  ...inputs,
  amortization,
  // only a constant one says how long the loan lasts
  installment:
    amortization === "CONSTANT_INSTALLMENT" ? inputs.installment : null,
  interestOnly: amortization === "INTEREST_ONLY" ? null : inputs.interestOnly,
})

/** A year of them to begin with, if the loan is longer than that. */
export function withInterestOnly(inputs: LoanInputs): LoanInputs {
  const { frequency, termUnit: unit } = inputs
  const year = INSTALLMENTS_PER_YEAR[frequency]
  const isLonger =
    inputs.installment !== null ||
    installmentsIn(termOf(inputs), frequency) > year
  return {
    ...inputs,
    interestOnly: {
      value: isLonger ? String(unit === "years" ? 1 : year) : "",
      unit,
    },
  }
}

/** How many of the first installments only pay interests. */
export const interestOnlyInstallments = ({
  interestOnly,
  frequency,
}: LoanInputs) => (interestOnly ? installmentsIn(interestOnly, frequency) : 0)

/** Something has to be left to pay the loan back. */
function interestOnlyRange(inputs: LoanInputs): FieldRange {
  const { interestOnly, installment, frequency } = inputs
  const perYear = INSTALLMENTS_PER_YEAR[frequency]
  const total =
    installment === null
      ? installmentsIn(termOf(inputs), frequency)
      : MAX_LOAN_YEARS * perYear
  const max = Math.max(total - 1, 0)
  return interestOnly?.unit === "installments"
    ? { min: 0, max, integer: true }
    : { min: 0, max: Math.floor((max / perYear) * 10) / 10 }
}

export function loanRanges(inputs: LoanInputs): Record<LoanField, FieldRange> {
  const { downPayment, termUnit, frequency } = inputs
  return {
    downPayment: {
      min: 0,
      max: downPayment?.unit === "amount" ? numberOf(downPayment.price) : 100,
    },
    interestRate: { min: 0, max: 100 },
    term:
      termUnit === "years"
        ? { min: 0, max: MAX_LOAN_YEARS }
        : {
            min: 1,
            max: MAX_LOAN_YEARS * INSTALLMENTS_PER_YEAR[frequency],
            integer: true,
          },
    interestOnly: interestOnlyRange(inputs),
    fee: { min: 0, max: 100 },
  }
}

export function getInvalidLoanFields(inputs: LoanInputs): Set<LoanField> {
  const ranges = loanRanges(inputs)
  const typed: Record<LoanField, string> = {
    downPayment: inputs.downPayment?.value ?? "",
    interestRate: inputs.interestRate,
    term: inputs.installment === null ? inputs.term : "",
    interestOnly: inputs.interestOnly?.value ?? "",
    fee: inputs.fee,
  }
  return new Set(
    (Object.keys(ranges) as LoanField[]).filter(field => {
      const value = parseNumberInput(typed[field])
      return value !== null && !isWithin(value, ranges[field])
    }),
  )
}

export const loanStart = ({ firstInstallment, frequency }: LoanInputs) =>
  addPeriods(firstInstallment, frequency, -1)

export type RepaymentError = "beforeLoan" | "untilBeforeDate"

export function repaymentError(
  { date, frequency, until }: RepaymentInputs,
  inputs: LoanInputs,
): RepaymentError | null {
  if (date && inputs.firstInstallment && date < loanStart(inputs)) {
    return "beforeLoan"
  }
  return frequency !== "ONCE" && until && until < date
    ? "untilBeforeDate"
    : null
}

/** Without what is not complete yet. */
export const repaymentsOf = (scenario: LoanScenario, inputs: LoanInputs) =>
  scenario.repayments.filter(
    repayment =>
      numberOf(repayment.amount) > 0 &&
      repayment.date &&
      !repaymentError(repayment, inputs),
  )

/** With interests only there is nothing else to lower than the installment. */
export const effectsOf = ({
  amortization,
}: Pick<LoanInputs, "amortization">): RepaymentEffect[] =>
  amortization === "INTEREST_ONLY" ? ["INSTALLMENT"] : REPAYMENT_EFFECTS

export const effectOf = (
  effect: RepaymentEffect,
  loan: Pick<LoanInputs, "amortization">,
) => {
  const effects = effectsOf(loan)
  return effects.includes(effect) ? effect : effects[0]
}

const repaymentRequest = (
  repayment: RepaymentInputs,
  inputs: LoanInputs,
): LoanRepaymentRequest => {
  const isOnce = repayment.frequency === "ONCE"
  return {
    amount: numberOf(repayment.amount),
    date: repayment.date,
    frequency: repayment.frequency === "ONCE" ? null : repayment.frequency,
    until: isOnce ? null : repayment.until || null,
    effect: effectOf(repayment.effect, inputs),
  }
}

/** The loan alone, or null while there is something left to type. */
export function buildLoanRequest(
  inputs: LoanInputs,
): LoanSimulationRequest | null {
  const principal = principalOf(inputs)
  const interestRate = parseNumberInput(inputs.interestRate)
  if (
    principal <= 0 ||
    interestRate === null ||
    !inputs.firstInstallment ||
    getInvalidLoanFields(inputs).size > 0
  ) {
    return null
  }

  const installments = installmentsIn(termOf(inputs), inputs.frequency)
  const installment =
    inputs.installment === null ? null : numberOf(inputs.installment)
  if (installment === null ? installments < 1 : installment <= 0) return null

  return {
    principal,
    interest_rate: fraction(interestRate),
    first_installment: inputs.firstInstallment,
    installments: installment === null ? installments : null,
    installment,
    frequency: inputs.frequency,
    amortization: inputs.amortization,
    interest_only_installments: interestOnlyInstallments(inputs),
    rate_changes: inputs.rateChanges.flatMap(change => {
      const rate = parseNumberInput(change.interestRate)
      return change.date &&
        rate !== null &&
        isWithin(rate, loanRanges(inputs).interestRate)
        ? [{ date: change.date, interest_rate: fraction(rate) }]
        : []
    }),
    repayment_fee_rate: fraction(numberOf(inputs.fee)),
    scenarios: [],
    returns: [],
    with_periods: true,
  }
}

/** The loan with the repayments of one scenario. */
export const buildScenarioRequest = (
  request: LoanSimulationRequest,
  scenario: LoanScenario,
  inputs: LoanInputs,
): LoanSimulationRequest => ({
  ...request,
  scenarios: [
    repaymentsOf(scenario, inputs).map(repayment =>
      repaymentRequest(repayment, inputs),
    ),
  ],
  returns: returnScale(inputs).values.map(fraction),
})

/** Yearly returns to compare with, as percentages, up to twice the rate. */
export function returnScale({ interestRate, rateChanges }: LoanInputs) {
  const highest = Math.max(
    ...[interestRate, ...rateChanges.map(change => change.interestRate)].map(
      numberOf,
    ),
  )
  const max = Math.min(Math.max(Math.ceil(highest * 2), 4), 60)
  const step = [0.1, 0.2, 0.25, 0.5, 1].find(
    size => max / size <= MAX_RETURN_STEPS + 1e-9,
  )!
  const values = Array.from({ length: Math.round(max / step) + 1 }, (_, i) =>
    Number((i * step).toFixed(2)),
  )
  return { max, step, values }
}

/** Where the return that is chosen is among the ones that were asked. */
export const returnIndex = (
  { step, values }: ReturnType<typeof returnScale>,
  value: number,
) => Math.min(Math.round(value / step), values.length - 1)

const NICE = [1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10]

/** An easy to read amount close to the given one. */
export function niceAmount(value: number) {
  const power = 10 ** Math.floor(Math.log10(value))
  return NICE.map(times => times * power).reduce((best, amount) =>
    Math.abs(amount - value) < Math.abs(best - value) ? amount : best,
  )
}

const REPAID_SHARES = [0.035, 0.07, 0.1, 0.2, 0.3]
/** How long after the first installment, in months, by the length in years. */
const REPAYMENT_MONTHS: [years: number, months: number[]][] = [
  [12, [12, 36, 60, 120, 180, 240]],
  [5, [12, 24, 36, 60, 84, 108]],
  [2, [12, 24, 36, 48]],
  [0, [1, 3, 6, 9, 12, 18]],
]
const LAST_REPAYMENT = 0.95

export interface RepaymentOptions {
  amounts: number[]
  moments: { months: number; date: string }[]
}

/** Some amounts and dates that make sense for a loan. */
export function repaymentOptions(
  principal: number,
  firstInstallment: string,
  end: string,
): RepaymentOptions {
  const first = parseISO(firstInstallment)
  const length = differenceInMonths(parseISO(end), first) + 1
  const [, months] = REPAYMENT_MONTHS.find(
    ([years]) => length > years * MONTHS_PER_YEAR,
  )!
  return {
    amounts: [
      ...new Set(REPAID_SHARES.map(share => niceAmount(principal * share))),
    ],
    moments: months
      .filter(offset => offset < length * LAST_REPAYMENT)
      .map(offset => ({
        months: offset,
        date: toText(addMonths(first, offset)),
      })),
  }
}

/** Every amount in every date, by rows of amounts. */
export const buildOptionsRequest = (
  request: LoanSimulationRequest,
  { amounts, moments }: RepaymentOptions,
  effect: RepaymentEffect,
): LoanSimulationRequest => ({
  ...request,
  scenarios: amounts.flatMap(amount =>
    moments.map(({ date }) => [
      { amount, date, frequency: null, until: null, effect },
    ]),
  ),
  returns: [],
  with_periods: false,
})

export const newRepayment = (
  changes: Partial<RepaymentInputs> = {},
): RepaymentInputs => ({
  amount: "",
  date: "",
  frequency: "ONCE",
  until: "",
  effect: "TERM",
  ...changes,
  id: newId(),
})

/** Something to begin with: a tenth of the loan in a few years. */
export function suggestedRepayment(
  inputs: LoanInputs,
  loan: LoanSchedule | null,
): RepaymentInputs {
  const principal = principalOf(inputs)
  const moments = loan
    ? repaymentOptions(principal, inputs.firstInstallment, loan.end).moments
    : []
  return newRepayment({
    amount: principal > 0 ? amountText(niceAmount(principal * 0.1)) : "",
    date: moments[1]?.date ?? moments[0]?.date ?? inputs.firstInstallment,
  })
}

/** With the first free colour, or null when there are no more. */
export function newLoanScenario(
  scenarios: LoanScenario[],
  repayments: RepaymentInputs[],
): LoanScenario | null {
  const slot = Array.from({ length: MAX_SCENARIOS }, (_, i) => i).find(
    i => !scenarios.some(scenario => scenario.slot === i),
  )
  return slot === undefined ? null : { id: newId(), slot, repayments }
}

/** The same repayments, copied to change something. */
export const copyRepayments = (
  repayments: RepaymentInputs[],
  changes: (
    repayment: RepaymentInputs,
  ) => Partial<RepaymentInputs> = () => ({}),
) =>
  repayments.map(repayment =>
    newRepayment({ ...repayment, ...changes(repayment) }),
  )

export const otherEffect = (effect: RepaymentEffect): RepaymentEffect =>
  effect === "TERM" ? "INSTALLMENT" : "TERM"

/** With other ids, so nothing of what was on the screen stays. */
export function restoreLoanCalculation(
  saved: LoanCalculation,
): LoanCalculation {
  const blank = newLoanCalculation()
  const inputs = { ...blank.inputs, ...saved.inputs }
  const scenarios = (saved.scenarios ?? []).map(({ slot, repayments }) => ({
    id: newId(),
    slot,
    repayments: copyRepayments(repayments),
  }))
  const selected = (saved.scenarios ?? []).findIndex(
    ({ id }) => id === saved.selectedId,
  )
  return {
    inputs: {
      ...inputs,
      rateChanges: inputs.rateChanges.map(change => ({
        ...change,
        id: newId(),
      })),
    },
    scenarios,
    selectedId: scenarios[Math.max(selected, 0)]?.id ?? null,
    expectedReturn: saved.expectedReturn ?? blank.expectedReturn,
  }
}

/** Everything but the ids and which one is selected. */
export const loanFingerprint = ({
  inputs,
  scenarios,
  expectedReturn,
}: LoanCalculation) =>
  JSON.stringify(
    [
      inputs,
      scenarios.map(({ slot, repayments }) => [slot, repayments]),
      expectedReturn,
    ],
    (key, value) => (key === "id" ? undefined : value),
  )

/** The loan of a saved one, with what is needed to tell it from the rest. */
export function savedLoan({ data }: SavedCalculation) {
  const saved = data as SavedData<LoanCalculation>
  const inputs = { ...newLoanInputs(), ...saved.inputs }
  const request = buildLoanRequest(inputs)
  return {
    currency: saved.currency,
    count: saved.scenarios?.length ?? 0,
    principal: principalOf(inputs),
    request: request && { ...request, with_periods: false },
  }
}

export interface OwnLoan {
  loan: Loan
  entityName: string
}

/** What a page that sends a loan to the calculator leaves in the history. */
export interface LoanCalculatorState {
  loanId?: string
}

export const hasInstallmentsLeft = (
  loan: Pick<Loan, "principal_outstanding" | "maturity">,
) =>
  loan.principal_outstanding > 0 &&
  Boolean(loan.maturity) &&
  loan.maturity > toText(new Date())

/** The ones of the user that still have something to pay. */
export const currentLoans = (positions: EntitiesPosition | null): OwnLoan[] =>
  Object.values(positions?.positions ?? {})
    .flat()
    .flatMap(({ entity, products }) => {
      const loans = products[ProductType.LOAN] as Loans | undefined
      return (loans?.entries ?? [])
        .filter(hasInstallmentsLeft)
        .map(loan => ({ loan, entityName: entity.name }))
    })

const rateText = (rate: number) => String(Number((rate * 100).toFixed(3)))

/** How many installments are left from the next one, counting it. */
function installmentsLeft(
  next: string,
  maturity: string,
  frequency: InstallmentFrequency,
) {
  const [from, to] = [parseISO(next), parseISO(maturity)]
  const { days, months } = PERIODS[frequency]
  const periods = days
    ? differenceInCalendarDays(to, from) / days
    : months
      ? differenceInMonths(to, from) / months
      : (differenceInCalendarDays(to, from) * 24) / 365.25
  return Math.max(1, Math.floor(periods) + 1)
}

/** When nothing of what is paid now lowers the debt. */
const paysOnlyInterests = ({
  current_installment: installment,
  installment_interests: interests,
}: Loan) => installment > 0 && (interests ?? 0) >= installment

/** What is left of a loan of the user, from its next installment. */
export function loanInputsFrom(
  loan: Loan,
  convert: (amount: number) => number,
): LoanInputs {
  const frequency = loan.installment_frequency ?? InstallmentFrequency.MONTHLY
  const maturity = loan.maturity.slice(0, 10)
  const blank = newLoanInputs()
  const next = loan.next_payment_date?.slice(0, 10) ?? blank.firstInstallment
  const base = loan.interest_rate ?? 0
  const variable = base + (loan.euribor_rate ?? 0)

  let rate = base
  let change: string | null = null
  if (loan.interest_type === InterestType.VARIABLE) rate = variable
  if (loan.interest_type === InterestType.MIXED) {
    const fixedUntil = toText(
      addMonths(
        parseISO(loan.creation),
        (loan.fixed_years ?? 0) * MONTHS_PER_YEAR,
      ),
    )
    const isFixed = addPeriods(next, frequency, -1) < fixedUntil
    rate = isFixed ? (loan.fixed_interest_rate ?? base) : variable
    change = isFixed ? fixedUntil : null
  }

  return {
    ...blank,
    amount: amountText(convert(loan.principal_outstanding)),
    interestRate: rateText(rate),
    term: String(installmentsLeft(next, maturity, frequency)),
    termUnit: "installments",
    frequency,
    amortization: paysOnlyInterests(loan)
      ? "INTEREST_ONLY"
      : blank.amortization,
    firstInstallment: next,
    rateChanges: change
      ? [{ id: newId(), date: change, interestRate: rateText(variable) }]
      : [],
  }
}

export const newRateChange = (date: string): RateChangeInputs => ({
  id: newId(),
  date,
  interestRate: "",
})
