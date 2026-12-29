import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import type {
  ExposureCode,
  ExposureDimension,
} from "@/types/instrumentExposure"
import type { ExposureSlice } from "@/utils/instrumentExposure"
import { ExposureMark } from "./ExposureMark"
import { shareText } from "./exposureText"

/** The slices with their names, as there are too many to tell them by color. */
export function ExposureLegend({
  dimension,
  slices,
  onSelect,
}: {
  dimension: ExposureDimension
  slices: ExposureSlice[]
  onSelect: (code: ExposureCode) => void
}) {
  const { t, locale } = useI18n()

  return (
    <ul
      className="mt-2 grid grid-cols-1 gap-x-4 min-[400px]:grid-cols-2"
      data-testid="exposure-legend"
    >
      {slices.map(({ code, percentage }) => (
        <li key={code} className="min-w-0">
          <button
            type="button"
            onClick={() => onSelect(code)}
            className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ExposureMark code={code} dimension={dimension} />
            <span className="min-w-0 flex-1 truncate">
              {t.exposure.codes[code]}
            </span>
            <span className="shrink-0 tabular-nums text-muted-foreground">
              <Sensitive>{shareText(percentage, locale)}</Sensitive>
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}
