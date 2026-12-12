import { useMemo, useState, type FormEvent } from "react"
import { Target } from "lucide-react"

import { Button } from "@/components/ui/Button"
import { DatePicker } from "@/components/ui/DatePicker"
import { DecimalInput } from "@/components/ui/DecimalInput"
import { Slider } from "@/components/ui/Slider"
import { useAppContext } from "@/context/AppContext"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useGoals } from "@/context/GoalsContext"
import { useI18n } from "@/i18n"
import { formatCompactCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import { GoalMetric, type GoalRequest } from "@/types/goal"
import type { ProductType } from "@/types/position"
import {
  CONTRIBUTED_GOAL_PRODUCT_TYPES,
  goalAmountSliderRange,
  suggestGoalAmounts,
  type GoalProgress,
} from "@/utils/goalProgress"
import { Sensitive } from "@/components/ui/Sensitive"
import { GoalSummary } from "./GoalSummary"
import { goalMoney } from "./goalText"
import { useArmedConfirm } from "./useArmedConfirm"

interface GoalEditorProps {
  productType: ProductType
  assetKey?: string | null
  assetName?: string | null
  label: string
  note?: string
  touch?: boolean
  onDone: () => void
}

const METRICS = [GoalMetric.VALUE, GoalMetric.CONTRIBUTED]

const startOfYear = () => `${new Date().getFullYear()}-01-01`

export function GoalEditor({
  productType,
  assetKey,
  assetName,
  label,
  note,
  touch = false,
  onDone,
}: GoalEditorProps) {
  const { t, locale } = useI18n()
  const { settings } = useAppContext()
  const { mode } = useDataDisplayMode()
  const deletion = useArmedConfirm()
  const { getProgress, getCategoryValue, getAssetValue, saveGoal, removeGoal } =
    useGoals()
  const liveProgress = getProgress(productType, assetKey)
  // Keeps the closing popover unchanged while its exit animation runs
  const [closingProgress, setClosingProgress] = useState<
    GoalProgress | null | undefined
  >(undefined)
  const progress =
    closingProgress === undefined
      ? liveProgress
      : (closingProgress ?? undefined)
  const finish = () => {
    setClosingProgress(liveProgress ?? null)
    onDone()
  }
  const goal = progress?.goal
  const currency = goal?.currency ?? settings.general.defaultCurrency
  const allowsContributed = CONTRIBUTED_GOAL_PRODUCT_TYPES.has(productType)

  const [metric, setMetric] = useState(goal?.metric ?? GoalMetric.VALUE)
  const [amount, setAmount] = useState(goal ? String(goal.target_amount) : "")
  const [startDate, setStartDate] = useState(goal?.start_date ?? "")
  const [targetDate, setTargetDate] = useState(goal?.target_date ?? "")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  // Starting point for a new value goal: shown next to the amount and used for the suggestions
  const currentValue = useMemo(() => {
    if (goal || metric !== GoalMetric.VALUE) return null
    return assetKey
      ? (getAssetValue(productType, assetKey)?.value ?? 0)
      : getCategoryValue(productType)
  }, [goal, metric, assetKey, productType, getAssetValue, getCategoryValue])
  const suggestions =
    currentValue === null || mode === DataDisplayMode.PRIVATE
      ? []
      : suggestGoalAmounts(currentValue)
  const typedAmount = amount === "" ? null : Number(amount)

  const selectMetric = (next: GoalMetric) => {
    setMetric(next)
    setError(null)
    if (next === GoalMetric.CONTRIBUTED && !startDate) {
      setStartDate(startOfYear())
    }
  }

  const errorFor = (cause: unknown, fallback: string) => {
    const messages = t.goals.errors as Record<string, string>
    const code = (cause as { code?: unknown } | null)?.code
    return typeof code === "string" && messages[code]
      ? messages[code]
      : fallback
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const targetAmount = Number(amount)
    const contributed = metric === GoalMetric.CONTRIBUTED
    if (!Number.isFinite(targetAmount) || targetAmount <= 0) {
      setError(t.goals.errors.invalidAmount)
      return
    }
    if (contributed && !startDate) {
      setError(t.goals.errors.startRequired)
      return
    }
    if (contributed && targetDate && targetDate <= startDate) {
      setError(t.goals.errors.dateOrder)
      return
    }

    const request: GoalRequest = {
      product_type: productType,
      asset_key: assetKey ?? null,
      asset_name: assetKey ? (assetName ?? null) : null,
      metric,
      target_amount: targetAmount,
      currency,
      start_date: contributed ? startDate : null,
      target_date: targetDate || null,
    }

    setBusy(true)
    setError(null)
    try {
      await saveGoal(request, goal?.id)
      finish()
    } catch (cause) {
      setError(errorFor(cause, t.goals.errors.generic))
      setBusy(false)
    }
  }

  const handleDelete = async () => {
    if (!goal) return
    setBusy(true)
    setError(null)
    try {
      await removeGoal(goal.id)
      finish()
    } catch (cause) {
      setError(errorFor(cause, t.goals.errors.delete))
      setBusy(false)
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-3"
      data-testid="goal-editor"
      noValidate
    >
      <p className="flex items-center gap-1.5 text-sm font-medium">
        <Target className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        <span className="truncate">{`${t.goals.goal} · ${label}`}</span>
      </p>

      {progress && (
        <GoalSummary
          progress={progress}
          label={label}
          testId="goal-editor-summary"
        />
      )}

      {note && (
        <p
          className="text-[11px] leading-snug text-muted-foreground"
          data-testid="goal-editor-note"
        >
          {note}
        </p>
      )}

      {allowsContributed && (
        <div className="space-y-1.5">
          <div
            role="radiogroup"
            aria-label={t.goals.goal}
            className="grid grid-cols-2 gap-0.5 rounded-md bg-muted p-0.5"
          >
            {METRICS.map(option => (
              <button
                key={option}
                type="button"
                role="radio"
                aria-checked={metric === option}
                data-testid={`goal-metric-${option}`}
                onClick={() => selectMetric(option)}
                className={cn(
                  "rounded px-2 py-1 text-xs font-medium transition-colors",
                  metric === option
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {t.goals.metric[option]}
              </button>
            ))}
          </div>
          <p className="text-[11px] leading-snug text-muted-foreground">
            {t.goals.metricHint[metric]}
          </p>
        </div>
      )}

      <div className="space-y-1">
        <div className="flex items-baseline justify-between gap-2">
          <label htmlFor="goal-amount" className="text-xs font-medium">
            {t.goals.targetAmount}
          </label>
          {currentValue !== null && currentValue > 0 && (
            <span
              className="text-[10px] text-muted-foreground"
              data-testid="goal-current-value"
            >
              <Sensitive className="text-muted-foreground">
                {t.goals.currentValue.replace(
                  "{amount}",
                  goalMoney(currentValue, locale, currency),
                )}
              </Sensitive>
            </span>
          )}
        </div>
        <DecimalInput
          id="goal-amount"
          value={amount}
          onStringChange={value => {
            setAmount(value)
            setError(null)
          }}
          suffix={
            <span className="text-[10px] text-muted-foreground">
              {currency}
            </span>
          }
          className="h-9 w-full px-2 text-sm"
          placeholder="0"
          inputMode="decimal"
          autoComplete="off"
          data-testid="goal-amount-input"
        />
        {suggestions.length > 0 && touch && (
          <Slider
            value={Number.isFinite(typedAmount) ? typedAmount : null}
            onValueChange={value => {
              setAmount(String(value))
              setError(null)
            }}
            {...goalAmountSliderRange(suggestions)}
            scale="exponential"
            unit={currency}
            showValue={false}
            aria-label={t.goals.targetAmount}
            className="pt-1"
          />
        )}
        {suggestions.length > 0 && !touch && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            {suggestions.map(suggestion => (
              <button
                key={suggestion}
                type="button"
                onClick={() => {
                  setAmount(String(suggestion))
                  setError(null)
                }}
                className="rounded-full border border-border/60 px-2 py-0.5 text-[11px] text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground"
              >
                {formatCompactCurrency(suggestion, locale, currency)}
              </button>
            ))}
          </div>
        )}
      </div>

      {metric === GoalMetric.CONTRIBUTED && (
        <div className="space-y-1">
          <label className="text-xs font-medium">{t.goals.startDate}</label>
          <DatePicker
            value={startDate}
            onChange={value => {
              setStartDate(value)
              setError(null)
            }}
            placeholder={t.goals.startDate}
            contentClassName="z-[18100]"
          />
        </div>
      )}

      <div className="space-y-1">
        <label className="flex items-center justify-between text-xs font-medium">
          <span>{t.goals.targetDate}</span>
          <span className="text-[10px] font-normal lowercase text-muted-foreground">
            {t.common.optional}
          </span>
        </label>
        <DatePicker
          value={targetDate}
          onChange={value => {
            setTargetDate(value)
            setError(null)
          }}
          placeholder={t.goals.targetDate}
          contentClassName="z-[18100]"
        />
      </div>

      {error && (
        <p
          role="alert"
          className="text-xs text-red-500"
          data-testid="goal-error"
        >
          {error}
        </p>
      )}

      <div className="flex items-center justify-between gap-2 pt-1">
        {goal ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className={cn(
              "h-8 px-2 text-xs text-red-500 hover:text-red-500",
              deletion.armed && "bg-red-500/10 hover:bg-red-500/15",
            )}
            onClick={() => deletion.confirm(handleDelete)}
            disabled={busy}
            data-testid="goal-delete"
            data-armed={deletion.armed}
          >
            {deletion.armed ? t.goals.confirmDelete : t.common.delete}
          </Button>
        ) : (
          <span />
        )}
        <Button
          type="submit"
          size="sm"
          className="h-8 px-3 text-xs"
          disabled={busy}
          data-testid="goal-save"
        >
          {t.common.save}
        </Button>
      </div>
    </form>
  )
}
