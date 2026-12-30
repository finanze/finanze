import type { ReactNode } from "react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useDataDisplayMode } from "@/context/DataDisplayModeContext"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { DataDisplayMode } from "@/types"
import type { LoanScenarioResult, LoanSimulation } from "@/types/loanSimulation"
import { formatShortAmount } from "@/utils/loanChart"

const HIDDEN = "••••"
const TICK_CHARACTER_WIDTH = 6.5
/** Between the amounts of an axis and what is drawn. */
export const AXIS_GAP = 6

/** What the amounts of an axis take, and nothing else. */
export const axisWidth = (labels: string[]) =>
  Math.ceil(
    Math.max(...labels.map(label => label.length)) * TICK_CHARACTER_WIDTH,
  ) + AXIS_GAP

export const LOAN_COLORS = {
  interests: "hsl(var(--foreground) / 0.8)",
  principal: "hsl(var(--muted-foreground) / 0.4)",
  loan: "hsl(var(--muted-foreground))",
}

/** A scenario that repays something, ready to be drawn. */
export interface LoanColumn {
  id: string
  label: string
  color: string
  result: LoanScenarioResult
}

export interface LoanChartProps {
  simulation: LoanSimulation
  columns: LoanColumn[]
  activeId: string | null
  currency: string
}

/** Amounts as text, hidden in the marks of a chart when they have to be. */
export function useLoanMoney(currency: string) {
  const { locale } = useI18n()
  const { mode } = useDataDisplayMode()
  const isHidden = mode === DataDisplayMode.PRIVATE

  const money = (value: number, decimals = 0) =>
    formatCurrency(value, locale, currency, undefined, {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })
  return {
    money,
    /** For the ones inside of a drawing. */
    drawn: (value: number) => (isHidden ? HIDDEN : money(value)),
    /** For an axis, which has no room to waste. */
    tick: (value: number) => (isHidden ? "" : formatShortAmount(value, locale)),
  }
}

export interface TooltipRow {
  label: string
  value: string
  color?: string
}

export function ChartTooltip({
  title,
  rows,
  className,
}: {
  title: ReactNode
  rows: TooltipRow[]
  className?: string
}) {
  return (
    <div
      className={cn(
        "space-y-1 rounded-lg border bg-popover p-3 text-xs text-popover-foreground shadow-lg",
        className,
      )}
    >
      <p className="text-muted-foreground">{title}</p>
      {rows.map(({ label, value, color }) => (
        <p key={label} className="flex items-center gap-2">
          {color && (
            <span
              className="h-2.5 w-2.5 shrink-0 rounded-sm"
              style={{ backgroundColor: color }}
            />
          )}
          <span className="min-w-0 truncate pr-0.5">{label}</span>
          <span className="ml-auto whitespace-nowrap pl-3 font-medium tabular-nums">
            <Sensitive>{value}</Sensitive>
          </span>
        </p>
      ))}
    </div>
  )
}

export function Swatch({ background }: { background: string }) {
  return (
    <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background }} />
  )
}
