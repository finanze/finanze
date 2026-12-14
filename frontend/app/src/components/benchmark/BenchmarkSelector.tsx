import { useState } from "react"
import { Check, GitCompareArrows } from "lucide-react"

import { Button } from "@/components/ui/Button"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { BENCHMARK_IDS, type BenchmarkId } from "@/types/benchmark"

const OPTIONS: (BenchmarkId | null)[] = [null, ...BENCHMARK_IDS]

interface BenchmarkSelectorProps {
  value: BenchmarkId | null
  onChange: (value: BenchmarkId | null) => void
  variant?: "compact" | "outline"
  contentClassName?: string
}

export function BenchmarkSelector({
  value,
  onChange,
  variant = "compact",
  contentClassName,
}: BenchmarkSelectorProps) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const label = value
    ? t.benchmarks.versus.replace("{benchmark}", t.benchmarks.names[value])
    : t.benchmarks.compare

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant={
            value ? "default" : variant === "outline" ? "outline" : "ghost"
          }
          size="sm"
          className={cn(
            "h-7 gap-1 text-xs",
            variant === "compact" ? "px-1.5 text-[11px]" : "px-2",
          )}
          title={t.benchmarks.compareWith}
          aria-label={label}
          data-testid="benchmark-selector"
        >
          <GitCompareArrows className="h-3.5 w-3.5 shrink-0" />
          {/* on phones a chosen benchmark already names itself in the chips */}
          <span className={cn("truncate", value && "hidden sm:inline")}>
            {label}
          </span>
        </Button>
      </PopoverTrigger>
      <PopoverContent className={cn("w-52 p-1", contentClassName)} align="end">
        <p className="px-2 pb-1 pt-1.5 text-[11px] font-medium text-muted-foreground">
          {t.benchmarks.compareWith}
        </p>
        <div role="radiogroup" aria-label={t.benchmarks.compareWith}>
          {OPTIONS.map(option => {
            const selected = option === value
            return (
              <button
                key={option ?? "NONE"}
                type="button"
                role="radio"
                aria-checked={selected}
                data-testid={`benchmark-option-${option ?? "NONE"}`}
                onClick={() => {
                  onChange(option)
                  setOpen(false)
                }}
                className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-xs hover:bg-accent hover:text-accent-foreground"
              >
                <span>
                  {option ? t.benchmarks.names[option] : t.benchmarks.none}
                </span>
                {selected && <Check className="h-3.5 w-3.5 text-primary" />}
              </button>
            )
          })}
        </div>
      </PopoverContent>
    </Popover>
  )
}
