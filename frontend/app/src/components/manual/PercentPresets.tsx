import { useI18n } from "@/i18n"
import { formatPercentTick } from "@/lib/formatters"
import { cn } from "@/lib/utils"

/** Common flat withholding rates on interest, in ascending order. */
export const WITHHOLDING_PRESETS = [19, 26, 28, 31.4, 33]

interface PercentPresetsProps {
  presets?: number[]
  selected: number | null
  onSelect: (preset: number) => void
  testIdPrefix?: string
  className?: string
}

/** Small selectable chips for common percentages. */
export function PercentPresets({
  presets = WITHHOLDING_PRESETS,
  selected,
  onSelect,
  testIdPrefix,
  className,
}: PercentPresetsProps) {
  const { locale } = useI18n()
  return (
    <div className={cn("flex flex-wrap gap-1.5", className)}>
      {presets.map(preset => {
        const active = selected === preset
        return (
          <button
            key={preset}
            type="button"
            aria-pressed={active}
            data-testid={testIdPrefix ? `${testIdPrefix}-${preset}` : undefined}
            onClick={() => onSelect(preset)}
            className={cn(
              // the chip looks small, the area that takes the tap does not
              "relative inline-flex h-7 min-w-[2.75rem] items-center justify-center rounded-full border px-2 text-xs font-medium tabular-nums transition-colors after:absolute after:-inset-y-2 after:inset-x-0 after:content-[''] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
              active
                ? "border-foreground bg-foreground text-background"
                : "border-border text-muted-foreground hover:text-foreground",
            )}
          >
            {formatPercentTick(preset / 100, locale)}
          </button>
        )
      })}
    </div>
  )
}
