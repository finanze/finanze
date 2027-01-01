import { useEffect, useId, useMemo, useState } from "react"
import { useLocation, useNavigate } from "react-router-dom"
import { ChevronDown, HandCoins } from "lucide-react"

import {
  useLoanMoney,
  type LoanColumn,
} from "@/components/calculations/loan/chartParts"
import { DebtView } from "@/components/calculations/loan/DebtView"
import { InstallmentsView } from "@/components/calculations/loan/InstallmentsView"
import { LoanFigures } from "@/components/calculations/loan/LoanFigures"
import { LoanForm } from "@/components/calculations/loan/LoanForm"
import { LoanPicker } from "@/components/calculations/loan/LoanPicker"
import { OptionsView } from "@/components/calculations/loan/OptionsView"
import { RepaymentComparison } from "@/components/calculations/loan/RepaymentComparison"
import { RepaymentsForm } from "@/components/calculations/loan/RepaymentsForm"
import { ScheduleTable } from "@/components/calculations/loan/ScheduleTable"
import { WorthView } from "@/components/calculations/loan/WorthView"
import { SavedCalculationsBar } from "@/components/calculations/SavedCalculationsBar"
import { Card } from "@/components/ui/Card"
import { Collapse } from "@/components/ui/Collapse"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import { EmptyState } from "@/components/ui/EmptyState"
import { Sensitive } from "@/components/ui/Sensitive"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs"
import { useAppContext } from "@/context/AppContext"
import { useSessionState } from "@/context/CalculationsContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useCalculationFigures } from "@/hooks/useCalculationFigures"
import { useSavedCalculation } from "@/hooks/useSavedCalculation"
import { useI18n } from "@/i18n"
import { formatCurrency, formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { simulateLoan } from "@/services/api"
import type { LoanSimulationRequest } from "@/types/loanSimulation"
import {
  SavedCalculationType,
  type SavedCalculation,
} from "@/types/savedCalculation"
import { convertCurrency } from "@/utils/financialDataUtils"
import {
  buildLoanRequest,
  buildScenarioRequest,
  currentLoans,
  effectOf,
  loanFingerprint,
  loanInputsFrom,
  newLoanCalculation,
  newLoanScenario,
  newRepayment,
  principalOf,
  repaymentsOf,
  restoreLoanCalculation,
  returnScale,
  savedLoan,
  suggestedRepayment,
  type LoanCalculation,
  type LoanCalculatorState,
  type LoanInputs,
  type LoanScenario,
  type OwnLoan,
  type RepaymentInputs,
} from "@/utils/loanCalculation"
import type { LoanGrouping } from "@/utils/loanChart"
import { parseNumberInput } from "@/utils/manualData"
import { scenarioColor } from "@/utils/rentalScenario"

const CARD_CLASS =
  "-mx-6 rounded-none border-x-0 p-4 sm:p-5 md:mx-0 md:rounded-lg md:border-x"
const LOAN_ID = "loan"

type LoanView = "installments" | "debt" | "worth" | "options"

/**
 * A loan installment by installment and, when the user wants to know, what
 * changes by repaying part of it ahead of time in up to four ways.
 */
export function LoanCalculator() {
  const { t, locale } = useI18n()
  const texts = t.calculations.loan
  const location = useLocation()
  const navigate = useNavigate()
  const { settings, exchangeRates } = useAppContext()
  const { positionsData } = useFinancialData()

  const [calculation, setCalculation] = useSessionState(
    "loan.calculation",
    newLoanCalculation,
  )
  const { inputs, scenarios, selectedId, expectedReturn } = calculation
  const update = (changes: Partial<LoanCalculation>) =>
    setCalculation(previous => ({ ...previous, ...changes }))
  const [isRepaying, setIsRepaying] = useSessionState("loan.isRepaying", false)
  const controls = useSavedCalculation({
    type: SavedCalculationType.LOAN,
    data: calculation,
    blank: newLoanCalculation,
    restore: restoreLoanCalculation,
    fingerprintOf: loanFingerprint,
    onLoad: loaded => {
      setCalculation(loaded)
      setIsRepaying(loaded.scenarios.length > 0)
    },
  })
  const { currency } = controls
  const { money } = useLoanMoney(currency)

  const [selectedView, setSelectedView] = useSessionState<LoanView>(
    "loan.view",
    "installments",
  )
  const [grouping, setGrouping] = useSessionState<LoanGrouping>(
    "loan.grouping",
    "installment",
  )
  const [isTableOpen, setIsTableOpen] = useState(false)
  const tableId = useId()

  const request = useMemo(() => buildLoanRequest(inputs), [inputs])
  const requests = useMemo(
    (): Record<string, LoanSimulationRequest | null> =>
      request
        ? {
            [LOAN_ID]: request,
            ...Object.fromEntries(
              scenarios.map(scenario => [
                scenario.id,
                buildScenarioRequest(request, scenario, inputs),
              ]),
            ),
          }
        : {},
    [request, scenarios, inputs],
  )
  const figures = useCalculationFigures(requests, simulateLoan, "loan.figures")
  const main = figures[LOAN_ID]
  const simulation = main?.analysis
  const isUpdating = Object.values(figures).some(figure => figure.isUpdating)
  const isInstallmentTooLow =
    inputs.installment !== null && simulation === null && !isUpdating

  const active =
    scenarios.find(({ id }) => id === selectedId) ?? scenarios[0] ?? null
  const nameOf = (scenario: LoanScenario) => {
    const names = texts.repayments.names
    const [first, ...rest] = repaymentsOf(scenario, inputs)
    if (!first) return names.empty
    const name = names[first.frequency]
      .replace("{amount}", money(parseNumberInput(first.amount) ?? 0))
      .replace(
        "{date}",
        formatDate(first.date, locale, { month: "short", year: "numeric" }),
      )
    return [
      `${name} · ${names.effects[effectOf(first.effect, inputs)]}`,
      ...(rest.length > 0 ? [`+${rest.length}`] : []),
    ].join(" ")
  }
  const columns: LoanColumn[] = scenarios.flatMap(scenario => {
    const result = figures[scenario.id]?.analysis?.scenarios[0]
    return result && result.repaid > 0
      ? [
          {
            id: scenario.id,
            label: nameOf(scenario),
            color: scenarioColor(scenario),
            result,
          },
        ]
      : []
  })

  const addScenario = (repayments?: RepaymentInputs[]) => {
    const added = newLoanScenario(
      scenarios,
      repayments ?? [suggestedRepayment(inputs, simulation?.loan ?? null)],
    )
    if (!added) return
    update({ scenarios: [...scenarios, added], selectedId: added.id })
    setIsRepaying(true)
  }
  const removeScenario = (id: string) => {
    const index = scenarios.findIndex(scenario => scenario.id === id)
    const rest = scenarios.filter(scenario => scenario.id !== id)
    update({
      scenarios: rest,
      selectedId:
        id === active?.id
          ? (rest[Math.max(index - 1, 0)]?.id ?? null)
          : selectedId,
    })
  }

  // one that was only brought can be changed for another without asking
  const [broughtFingerprint, setBroughtFingerprint] = useSessionState<
    string | null
  >("loan.brought", null)
  const [pendingLoan, setPendingLoan] = useState<LoanInputs | null>(null)
  const ownLoans = useMemo(() => currentLoans(positionsData), [positionsData])

  const start = (loan: LoanInputs) => {
    controls.startNew()
    const next = newLoanCalculation(loan)
    setCalculation(next)
    setBroughtFingerprint(loanFingerprint(next))
    setPendingLoan(null)
  }
  const bring = ({ loan }: OwnLoan) => {
    const next = loanInputsFrom(loan, amount =>
      convertCurrency(
        amount,
        loan.currency,
        settings.general.defaultCurrency,
        exchangeRates,
      ),
    )
    const canBeLost =
      !controls.isDirty ||
      principalOf(inputs) === 0 ||
      loanFingerprint(calculation) === broughtFingerprint
    if (canBeLost) start(next)
    else setPendingLoan(next)
  }

  const sentLoanId = (location.state as LoanCalculatorState | null)?.loanId
  useEffect(() => {
    const sent = ownLoans.find(({ loan }) => loan.id === sentLoanId)
    if (!sent) return
    bring(sent)
    setIsRepaying(true)
    // so it is not brought again when coming back
    navigate(`${location.pathname}${location.search}`, { replace: true })
  }, [sentLoanId, ownLoans])

  const views: LoanView[] = [
    "installments",
    "debt",
    ...(columns.length > 0 ? (["worth"] as const) : []),
    "options",
  ]
  const view = views.includes(selectedView) ? selectedView : "installments"
  const hint =
    view === "installments"
      ? [
          texts.hints.installments,
          ...(columns.length > 0 ? [texts.hints.noLongerPaid] : []),
        ].join(" ")
      : texts.hints[view]

  const describeSaved = (saved: SavedCalculation) => {
    const { principal, count, currency: savedCurrency } = savedLoan(saved)
    const { single, plural } = t.calculations.saved.scenarios
    return (
      <>
        <Sensitive>
          {formatCurrency(principal, locale, savedCurrency, undefined, {
            minimumFractionDigits: 0,
            maximumFractionDigits: 0,
          })}
        </Sensitive>
        {count > 0 &&
          ` · ${count === 1 ? single : plural.replace("{count}", String(count))}`}
      </>
    )
  }
  // worked out once the list is opened, and only the ones that change later
  const [isListUsed, setIsListUsed] = useSessionState("loan.isListUsed", false)
  const savedFigures = useCalculationFigures(
    isListUsed
      ? Object.fromEntries(
          controls.saved.map(saved => [saved.id, savedLoan(saved).request]),
        )
      : {},
    simulateLoan,
    "loan.savedFigures",
  )
  const renderSavedFigures = (saved: SavedCalculation) => {
    const loan = savedFigures[saved.id]?.analysis?.loan
    if (!loan) return null
    return (
      <span className="shrink-0 text-right tabular-nums">
        <span className="block">
          <Sensitive>
            {formatCurrency(
              loan.first_installment,
              locale,
              savedLoan(saved).currency,
            )}
          </Sensitive>
        </span>
        <span className="block text-xs text-muted-foreground">
          {formatDate(loan.end, locale, { month: "short", year: "numeric" })}
        </span>
      </span>
    )
  }

  const describeNothing = () => {
    if (request && isInstallmentTooLow) {
      return { title: texts.installmentTooLow }
    }
    if (request && simulation === null) return { title: texts.error }
    return {
      title:
        principalOf(inputs) > 0 ? texts.empty.incomplete : texts.empty.title,
      description: texts.empty.description,
    }
  }

  const chart = simulation && {
    simulation,
    columns,
    activeId: active?.id ?? null,
    currency,
  }
  const select = (id: string) => update({ selectedId: id })
  const fading = cn("transition-opacity", isUpdating && "opacity-60 delay-500")

  return (
    <>
      <div className="space-y-4">
        <SavedCalculationsBar
          controls={controls}
          canSave={principalOf(inputs) > 0}
          describe={describeSaved}
          renderFigures={renderSavedFigures}
          onMenuOpen={() => setIsListUsed(true)}
        />
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:gap-6">
          <Card className={cn(CARD_CLASS, "space-y-5")}>
            {/* the space above keeps both lines clear of the blur under the status bar */}
            <div className="sticky top-[min(1rem,var(--safe-area-inset-top,0px))] z-20 -mx-4 -mt-4 flex min-h-14 items-center justify-between gap-3 bg-card px-4 pb-1 pt-[min(1.75rem,calc(1rem+var(--safe-area-inset-top,0px)))] sm:-mx-5 sm:px-5 lg:static lg:mt-0 lg:min-h-0 lg:py-0">
              <h3 className="text-base font-semibold">{texts.title}</h3>
              {simulation && (
                <p
                  className={cn(
                    "text-right text-sm font-semibold leading-tight tabular-nums lg:hidden",
                    fading,
                  )}
                >
                  <Sensitive>
                    {money(simulation.loan.first_installment, 2)}
                  </Sensitive>
                  <span className="block text-xs font-normal text-muted-foreground">
                    {t.banking.installmentByFrequency[inputs.frequency]}
                  </span>
                </p>
              )}
            </div>
            <LoanForm
              key={controls.current?.id ?? broughtFingerprint}
              inputs={inputs}
              onChange={changed => update({ inputs: changed })}
              currency={currency}
              end={simulation?.loan.end}
              isInstallmentTooLow={isInstallmentTooLow}
              picker={
                ownLoans.length > 0 && (
                  <LoanPicker loans={ownLoans} onPick={bring} />
                )
              }
            />
            <RepaymentsForm
              inputs={inputs}
              onFeeChange={fee => update({ inputs: { ...inputs, fee } })}
              scenarios={scenarios}
              active={active}
              nameOf={nameOf}
              onSelect={select}
              onChange={repayments =>
                update({
                  scenarios: scenarios.map(scenario =>
                    scenario.id === active?.id
                      ? { ...scenario, repayments }
                      : scenario,
                  ),
                })
              }
              onAdd={addScenario}
              onRemove={removeScenario}
              currency={currency}
              end={simulation?.loan.end}
              isOpen={isRepaying}
              onOpenChange={setIsRepaying}
            />
          </Card>

          <div className={cn("min-w-0 space-y-4", fading)}>
            {!chart || !request ? (
              <Card className={CARD_CLASS}>
                <EmptyState icon={HandCoins} {...describeNothing()} />
              </Card>
            ) : (
              <>
                <Card className={CARD_CLASS}>
                  <LoanFigures
                    loan={chart.simulation.loan}
                    request={request}
                    currency={currency}
                  />
                </Card>
                {columns.length > 0 && (
                  <Card className={CARD_CLASS}>
                    <RepaymentComparison {...chart} onSelect={select} />
                  </Card>
                )}
                <Card className={cn(CARD_CLASS, "space-y-4")}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Tabs
                      value={view}
                      onValueChange={value =>
                        setSelectedView(value as LoanView)
                      }
                      className="max-w-full"
                    >
                      <TabsList className="max-w-full">
                        {views.map(key => (
                          <TabsTrigger
                            key={key}
                            value={key}
                            className="min-w-0 px-2 text-xs sm:px-3 sm:text-sm"
                          >
                            {texts.views[key]}
                          </TabsTrigger>
                        ))}
                      </TabsList>
                    </Tabs>
                    {view === "installments" && (
                      <div className="flex gap-1 text-xs">
                        {(["installment", "year"] as const).map(key => (
                          <button
                            key={key}
                            type="button"
                            aria-pressed={grouping === key}
                            onClick={() => setGrouping(key)}
                            className={cn(
                              "h-8 rounded-full border px-3 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                              grouping === key
                                ? "border-foreground/40 bg-muted font-medium"
                                : "text-muted-foreground hover:text-foreground",
                            )}
                          >
                            {texts.grouping[key]}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <p className="text-xs text-muted-foreground">{hint}</p>
                  {view === "installments" && (
                    <InstallmentsView
                      {...chart}
                      grouping={grouping}
                      isInterestOnly={inputs.amortization === "INTEREST_ONLY"}
                      onSelect={select}
                    />
                  )}
                  {view === "debt" && <DebtView {...chart} />}
                  {view === "worth" && (
                    <WorthView
                      {...chart}
                      scale={returnScale(inputs)}
                      expectedReturn={expectedReturn}
                      onExpectedReturnChange={value =>
                        update({ expectedReturn: value })
                      }
                    />
                  )}
                  {view === "options" && (
                    <OptionsView
                      request={request}
                      loan={chart.simulation.loan}
                      scenarios={scenarios}
                      onAdd={(amount, date, effect) =>
                        addScenario([
                          newRepayment({
                            amount: String(amount),
                            date,
                            effect,
                          }),
                        ])
                      }
                      onRemove={removeScenario}
                      currency={currency}
                    />
                  )}
                </Card>
                <Card className={CARD_CLASS}>
                  <button
                    type="button"
                    onClick={() => setIsTableOpen(!isTableOpen)}
                    aria-expanded={isTableOpen}
                    aria-controls={tableId}
                    className="flex w-full items-center gap-2 text-sm font-medium"
                  >
                    <span className="flex-1 text-left">{texts.table}</span>
                    <ChevronDown
                      className={cn(
                        "h-4 w-4 text-muted-foreground transition-transform",
                        isTableOpen && "rotate-180",
                      )}
                    />
                  </button>
                  <Collapse open={isTableOpen} id={tableId}>
                    <ScheduleTable {...chart} />
                  </Collapse>
                </Card>
              </>
            )}
          </div>
        </div>
      </div>

      <ConfirmationDialog
        isOpen={pendingLoan !== null}
        title={t.calculations.saved.discard.title}
        message={t.calculations.saved.discard.message}
        confirmText={t.common.discard}
        cancelText={t.common.cancel}
        onConfirm={() => pendingLoan && start(pendingLoan)}
        onCancel={() => setPendingLoan(null)}
      />
    </>
  )
}
