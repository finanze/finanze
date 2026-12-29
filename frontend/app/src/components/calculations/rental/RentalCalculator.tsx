import { useMemo, useRef, useState } from "react"
import { useNavigate } from "react-router-dom"
import { ChevronDown, House, Plus } from "lucide-react"

import { SavedCalculationsBar } from "@/components/calculations/SavedCalculationsBar"
import {
  FIGURES,
  FigureValue,
  ScenarioComparison,
  ScenarioDot,
  ScenarioSummary,
  type ScenarioColumn,
} from "@/components/calculations/rental/ScenarioComparison"
import { FinancingCombiner } from "@/components/calculations/rental/FinancingCombiner"
import { SaleProjection } from "@/components/calculations/rental/SaleProjection"
import { ScenarioForm } from "@/components/calculations/rental/ScenarioForm"
import {
  RealEstateFormModal,
  type RealEstateFormData,
} from "@/components/RealEstateFormModal"
import { Button } from "@/components/ui/Button"
import { Card } from "@/components/ui/Card"
import { EmptyState } from "@/components/ui/EmptyState"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { Sensitive } from "@/components/ui/Sensitive"
import { useAppContext } from "@/context/AppContext"
import { useSessionState } from "@/context/CalculationsContext"
import { useFinancialData } from "@/context/FinancialDataContext"
import { useRentalAnalyses } from "@/hooks/useRentalAnalysis"
import { useSavedCalculation } from "@/hooks/useSavedCalculation"
import { useTaxCountry } from "@/hooks/useTaxCountry"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type { RealEstate } from "@/types"
import {
  SavedCalculationType,
  type SavedCalculation,
} from "@/types/savedCalculation"
import { convertCurrency } from "@/utils/financialDataUtils"
import { parseNumberInput } from "@/utils/manualData"
import {
  convertScenarioInputs,
  mainOfSaved,
  newRentalCalculation,
  newScenario,
  rentalFingerprint,
  restoreRentalCalculation,
  savedRentalRequest,
  selectedScenario,
  type RentalCalculation,
} from "@/utils/rentalCalculation"
import {
  buildScenarioRequest,
  DEFAULT_INPUTS,
  getNotices,
  isPriced,
  MAX_SCENARIOS,
  propertyFromScenario,
  scenarioFromProperty,
  withUsualTax,
  type RentalScenario,
  type RentalScenarioInputs,
} from "@/utils/rentalScenario"

const CARD_CLASS =
  "-mx-6 rounded-none border-x-0 p-4 sm:p-5 md:mx-0 md:rounded-lg md:border-x"

/** The ones shown in the list of saved calculations. */
const [CASHFLOW, COC] = (["cashflow", "coc"] as const).map(key =>
  FIGURES.find(figure => figure.key === key)!,
)

/**
 * Rental profitability of properties that do not have to be saved, with up to
 * four options side by side. Each option has all its figures, so anything can
 * differ.
 */
export function RentalCalculator() {
  const { t, locale } = useI18n()
  const texts = t.calculations.rental
  const navigate = useNavigate()
  const { exchangeRates } = useAppContext()
  const { realEstateList } = useFinancialData()

  const taxCountry = useTaxCountry()
  const [calculation, setCalculation] = useSessionState(
    "rental.calculation",
    newRentalCalculation,
  )
  const { scenarios: typed, target, buyer } = calculation
  const update = (changes: Partial<RentalCalculation>) =>
    setCalculation(previous => ({ ...previous, ...changes }))
  const scenarios = useMemo(
    () =>
      typed.map(scenario => ({
        ...scenario,
        inputs: withUsualTax(scenario.inputs, taxCountry),
      })),
    [typed, taxCountry],
  )
  const controls = useSavedCalculation({
    type: SavedCalculationType.RENTAL,
    data: calculation,
    settled: { ...calculation, scenarios },
    blank: newRentalCalculation,
    restore: restoreRentalCalculation,
    fingerprintOf: rentalFingerprint,
    onLoad: setCalculation,
  })
  const { currency } = controls
  const [isPickerOpen, setIsPickerOpen] = useState(false)
  const [draft, setDraft] = useState<Partial<RealEstateFormData> | null>(null)

  const resultsRef = useRef<HTMLDivElement>(null)

  const active = selectedScenario({ ...calculation, scenarios })
  const isFull = scenarios.length >= MAX_SCENARIOS
  const canLoad = !isFull || !isPriced(active.inputs)

  const requests = useMemo(
    () =>
      Object.fromEntries(
        scenarios.map(({ id, inputs }) => [
          id,
          buildScenarioRequest(inputs, currency, target, buyer),
        ]),
      ),
    [scenarios, currency, target, buyer],
  )
  const figures = useRentalAnalyses(requests, "rental.figures")

  // worked out once the list is opened, and only the ones that change later
  const [isListUsed, setIsListUsed] = useSessionState(
    "rental.isListUsed",
    false,
  )
  const savedFigures = useRentalAnalyses(
    isListUsed
      ? Object.fromEntries(
          controls.saved.map(saved => [saved.id, savedRentalRequest(saved)]),
        )
      : {},
    "rental.savedFigures",
  )

  const defaultName = ({ slot }: RentalScenario) =>
    t.calculations.savings.scenarioName.replace("{number}", String(slot + 1))
  const columns: ScenarioColumn[] = scenarios.map(scenario => ({
    scenario,
    label: scenario.name.trim() || defaultName(scenario),
    analysis: figures[scenario.id]?.analysis ?? null,
    isUpdating: figures[scenario.id]?.isUpdating ?? false,
  }))
  const activeColumn = columns.find(c => c.scenario.id === active.id)!

  const notices = getNotices(active.inputs, activeColumn.analysis)

  const updateActive = (changes: Partial<RentalScenario>) =>
    setCalculation(previous => ({
      ...previous,
      scenarios: previous.scenarios.map(s =>
        s.id === active.id ? { ...s, ...changes } : s,
      ),
    }))

  const addScenario = (
    inputs: RentalScenarioInputs,
    name?: string,
    mixId?: string,
  ) => {
    const slot = Array.from({ length: MAX_SCENARIOS }, (_, i) => i).find(
      i => !scenarios.some(s => s.slot === i),
    )
    if (slot === undefined) return
    const added = newScenario(slot, inputs, name, mixId)
    update({ scenarios: [...typed, added], selectedId: added.id })
  }

  /** In place of the active one while nothing is typed in it. */
  const bring = (brought: RentalScenarioInputs, name: string) => {
    const inputs = withUsualTax(brought, taxCountry)
    if (isPriced(active.inputs)) addScenario(inputs, name)
    else updateActive({ inputs, name })
  }

  // as a new one in the same place, so its fields and figures start over
  const clearActive = () => {
    const cleared = newScenario(active.slot)
    update({
      scenarios: typed.map(s => (s.id === active.id ? cleared : s)),
      selectedId: cleared.id,
    })
  }

  const removeActive = () => {
    const index = scenarios.indexOf(active)
    const rest = typed.filter(s => s.id !== active.id)
    update({ scenarios: rest, selectedId: rest[Math.max(index - 1, 0)].id })
  }

  const loadProperty = (property: RealEstate) => {
    const inputs = scenarioFromProperty(
      property,
      amount =>
        convertCurrency(amount, property.currency, currency, exchangeRates),
      taxCountry,
    )
    bring(inputs, property.basic_info.name)
    setIsPickerOpen(false)
  }

  const addSaved = (saved: SavedCalculation) => {
    const { inputs, currency: savedCurrency } = mainOfSaved(saved)
    bring(
      savedCurrency === currency
        ? inputs
        : convertScenarioInputs(inputs, amount =>
            convertCurrency(amount, savedCurrency, currency, exchangeRates),
          ),
      saved.name,
    )
  }

  const describeSaved = (saved: SavedCalculation) => {
    const { inputs, count, currency: savedCurrency } = mainOfSaved(saved)
    const price = parseNumberInput(inputs.price) ?? 0
    const { single, plural } = t.calculations.saved.scenarios
    return (
      <>
        <Sensitive>
          {formatCurrency(price, locale, savedCurrency, undefined, {
            minimumFractionDigits: 0,
            maximumFractionDigits: 0,
          })}
        </Sensitive>
        {" · "}
        {count === 1 ? single : plural.replace("{count}", String(count))}
      </>
    )
  }

  const renderSavedFigures = (saved: SavedCalculation) => {
    const analysis = savedFigures[saved.id]?.analysis
    if (!analysis) return null
    const { currency: savedCurrency } = mainOfSaved(saved)
    return (
      <span className="shrink-0 text-right tabular-nums">
        <span className="block">
          <FigureValue
            figure={CASHFLOW}
            analysis={analysis}
            currency={savedCurrency}
          />
        </span>
        <span className="block text-xs text-muted-foreground">
          {texts.figures.coc}{" "}
          <FigureValue
            figure={COC}
            analysis={analysis}
            currency={savedCurrency}
          />
        </span>
      </span>
    )
  }

  return (
    <>
      <div className="space-y-4">
        <SavedCalculationsBar
          controls={controls}
          canSave={scenarios.some(({ inputs }) => isPriced(inputs))}
          suggestedName={
            active.name.trim() ||
            scenarios.find(({ name }) => name.trim())?.name.trim()
          }
          describe={describeSaved}
          renderFigures={renderSavedFigures}
          onMenuOpen={() => setIsListUsed(true)}
          onAdd={addSaved}
          canAdd={canLoad}
        />
        <div className="flex flex-wrap items-center gap-2">
          {scenarios.length > 1 &&
            columns.map(({ scenario, label }) => (
              <button
                key={scenario.id}
                type="button"
                aria-pressed={scenario.id === active.id}
                onClick={() => update({ selectedId: scenario.id })}
                className={cn(
                  "inline-flex h-9 max-w-48 items-center gap-2 rounded-full border px-3 text-sm transition-colors",
                  scenario.id === active.id
                    ? "border-foreground/40 bg-muted font-medium"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                <ScenarioDot scenario={scenario} />
                <span className="truncate">{label}</span>
              </button>
            ))}
          {!isFull && (
            <Button
              variant="outline"
              size="sm"
              disabled={!isPriced(active.inputs)}
              onClick={() => addScenario(DEFAULT_INPUTS)}
              className="rounded-full"
            >
              <Plus className="mr-1.5 h-4 w-4" />
              {t.calculations.savings.addScenario}
            </Button>
          )}
          {realEstateList.length > 0 && (
            <Popover open={isPickerOpen} onOpenChange={setIsPickerOpen}>
              <PopoverTrigger asChild>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!canLoad}
                  className="ml-auto"
                >
                  <House className="mr-1.5 h-4 w-4" />
                  {texts.loadProperty}
                  <ChevronDown className="ml-1 h-4 w-4" />
                </Button>
              </PopoverTrigger>
              <PopoverContent
                align="end"
                className="max-h-72 overflow-auto p-1"
              >
                {realEstateList.map(property => (
                  <button
                    key={property.id}
                    type="button"
                    onClick={() => loadProperty(property)}
                    className="block w-full truncate rounded px-3 py-2 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
                  >
                    {property.basic_info.name}
                  </button>
                ))}
              </PopoverContent>
            </Popover>
          )}
        </div>

        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:gap-6">
          <ScenarioForm
            scenario={active}
            defaultName={defaultName(active)}
            currency={currency}
            analysis={activeColumn.analysis}
            onChange={updateActive}
            buyer={buyer}
            onBuyerChange={changed => update({ buyer: changed })}
            onDuplicate={
              isFull || !isPriced(active.inputs)
                ? undefined
                : () => addScenario(active.inputs, undefined, active.mixId)
            }
            onClear={
              typed.some(
                ({ id, inputs, name }) =>
                  id === active.id && inputs === DEFAULT_INPUTS && !name,
              )
                ? undefined
                : clearActive
            }
            onRemove={scenarios.length > 1 ? removeActive : undefined}
            summary={
              <ScenarioSummary column={activeColumn} currency={currency} />
            }
            footer={
              <Button
                variant="outline"
                className="w-full"
                disabled={!activeColumn.analysis || activeColumn.isUpdating}
                onClick={() =>
                  setDraft(
                    propertyFromScenario(
                      active,
                      activeColumn.analysis!,
                      currency,
                      t,
                    ),
                  )
                }
              >
                {texts.createProperty}
              </Button>
            }
          />

          <div ref={resultsRef} className="min-w-0 scroll-mt-4 space-y-4">
            {columns.some(column => isPriced(column.scenario.inputs)) ? (
              <>
                <Card className={cn(CARD_CLASS, "space-y-5")}>
                  {notices.length > 0 && (
                    <ul className="space-y-1 text-xs text-amber-600 dark:text-amber-400">
                      {notices.map(notice => (
                        <li key={notice}>{texts.notices[notice]}</li>
                      ))}
                    </ul>
                  )}
                  <ScenarioComparison
                    columns={columns}
                    activeId={active.id}
                    onSelect={id => update({ selectedId: id })}
                    currency={currency}
                    target={target}
                    onTargetChange={changed => update({ target: changed })}
                  />
                </Card>
                {isPriced(active.inputs) && (
                  <Card className={CARD_CLASS}>
                    <FinancingCombiner
                      mixId={active.mixId}
                      mix={calculation.mixes[active.mixId]}
                      onMixChange={mix =>
                        setCalculation(previous => ({
                          ...previous,
                          mixes: { ...previous.mixes, [active.mixId]: mix },
                        }))
                      }
                      name={activeColumn.label}
                      inputs={active.inputs}
                      buyer={buyer}
                      currency={currency}
                      canOpen={!isFull}
                      onOpen={(inputs, name) => {
                        addScenario(inputs, name, active.mixId)
                        resultsRef.current?.scrollIntoView({
                          behavior: "smooth",
                        })
                      }}
                    />
                  </Card>
                )}
                {columns.some(column => column.analysis?.projection) && (
                  <Card className={CARD_CLASS}>
                    <SaleProjection
                      columns={columns}
                      activeId={active.id}
                      currency={currency}
                    />
                  </Card>
                )}
              </>
            ) : (
              <Card className={CARD_CLASS}>
                <EmptyState
                  icon={House}
                  title={texts.empty.title}
                  description={texts.empty.description}
                />
              </Card>
            )}
          </div>
        </div>
      </div>

      <RealEstateFormModal
        isOpen={draft !== null}
        draft={draft}
        onClose={() => setDraft(null)}
        onSuccess={() => {
          setDraft(null)
          navigate("/real-estate")
        }}
      />
    </>
  )
}
