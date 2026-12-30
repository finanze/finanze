import { ChevronDown, ChevronUp } from "lucide-react"
import { useState, type ReactNode } from "react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import type {
  ExposureCode,
  ExposureDimension,
} from "@/types/instrumentExposure"
import type { ExposureSlice } from "@/utils/instrumentExposure"
import { ExposureMark } from "./ExposureMark"
import { shareText } from "./exposureText"

// with the one that shows the rest, as tall as the chart they go beside
const SHOWN_WHEN_COMPACT = 7

/** The slices with their names, as there are too many to tell them by color. */
export function ExposureLegend({
  dimension,
  slices,
  onSelect,
  compact = false,
}: {
  dimension: ExposureDimension
  slices: ExposureSlice[]
  onSelect: (code: ExposureCode) => void
  /** Only the largest ones until the rest are asked for. */
  compact?: boolean
}) {
  const { t, locale } = useI18n()
  const [expanded, setExpanded] = useState(false)
  // hiding a single one would save nothing
  const folds = compact && slices.length > SHOWN_WHEN_COMPACT + 1
  const shown =
    folds && !expanded ? slices.slice(0, SHOWN_WHEN_COMPACT) : slices
  const hidden = slices.slice(shown.length)

  const row = (
    mark: ReactNode,
    name: string,
    percentage: number | null,
    onClick: () => void,
    isMuted = false,
  ) => (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex w-full items-center gap-2 rounded-md px-2 text-left text-sm transition-colors hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
        compact ? "py-1" : "py-1.5",
        isMuted && "text-muted-foreground",
      )}
    >
      <span className="flex h-4 w-4 shrink-0 items-center justify-center">
        {mark}
      </span>
      <span className="min-w-0 flex-1 truncate">{name}</span>
      {percentage !== null && (
        <span className="shrink-0 tabular-nums text-muted-foreground">
          <Sensitive>{shareText(percentage, locale)}</Sensitive>
        </span>
      )}
    </button>
  )

  return (
    <ul
      className={cn(
        "grid grid-cols-[repeat(auto-fill,minmax(min(15rem,100%),1fr))] gap-x-4",
        !compact && "mt-2",
      )}
      data-testid="exposure-legend"
    >
      {shown.map(({ code, percentage }) => (
        <li key={code} className="min-w-0">
          {row(
            <ExposureMark
              code={code}
              dimension={dimension}
              percentage={percentage}
            />,
            t.exposure.codes[code],
            percentage,
            () => onSelect(code),
          )}
        </li>
      ))}
      {folds && (
        <li className="min-w-0">
          {expanded
            ? row(
                <ChevronUp className="h-4 w-4" aria-hidden="true" />,
                t.common.showLess,
                null,
                () => setExpanded(false),
                true,
              )
            : row(
                <ChevronDown className="h-4 w-4" aria-hidden="true" />,
                t.management.categoryLegend.showMore.replace(
                  "{count}",
                  String(hidden.length),
                ),
                hidden.reduce((sum, slice) => sum + slice.percentage, 0),
                () => setExpanded(true),
                true,
              )}
        </li>
      )}
    </ul>
  )
}
