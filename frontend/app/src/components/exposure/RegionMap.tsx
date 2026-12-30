import { useState, type PointerEvent, type ReactNode } from "react"

import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import { REGIONS, type ExposureCode } from "@/types/instrumentExposure"
import {
  regionShareColor,
  type ExposureSlice,
} from "@/utils/instrumentExposure"
import { shareText } from "./exposureText"
import { OTHER_LAND, REGION_SHAPES, WORLD_MAP } from "./regionShapes"

// half of what its tooltip takes, to keep it over the map near the sides
const TOOLTIP_MARGIN = 72

interface Hovered {
  code: ExposureCode
  x: number
  y: number
}

/** The world with the regions that weigh more in a stronger color. */
export function RegionMap({
  slices,
  currency,
  onSelect,
  caption,
}: {
  slices: ExposureSlice[]
  currency: string
  onSelect: (code: ExposureCode) => void
  caption?: ReactNode
}) {
  const { t, locale } = useI18n()
  const [hovered, setHovered] = useState<Hovered | null>(null)
  const byCode = new Map(slices.map(slice => [slice.code, slice]))
  const hoveredSlice = hovered && byCode.get(hovered.code)

  const hover = (code: ExposureCode, event: PointerEvent<SVGPathElement>) => {
    // a finger opens the region right away
    if (event.pointerType === "touch") return
    const box = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!box) return
    setHovered({
      code,
      x: Math.min(
        Math.max(event.clientX - box.left, TOOLTIP_MARGIN),
        box.width - TOOLTIP_MARGIN,
      ),
      y: event.clientY - box.top,
    })
  }

  return (
    <div className="w-full" data-testid="region-map">
      <div className="relative">
        <svg
          viewBox={`0 0 ${WORLD_MAP.width} ${WORLD_MAP.height}`}
          className="block w-full stroke-background"
          strokeWidth={0.75}
          strokeLinejoin="round"
          // the legend tells the same and can be used without a pointer
          aria-hidden="true"
        >
          <path
            d={OTHER_LAND}
            className="fill-muted-foreground/20"
            vectorEffect="non-scaling-stroke"
          />
          {REGIONS.map(code => {
            const slice = byCode.get(code)
            return (
              <path
                key={code}
                d={REGION_SHAPES[code]}
                data-region={code}
                vectorEffect="non-scaling-stroke"
                className={cn(
                  "transition-opacity",
                  slice
                    ? cn(
                        "cursor-pointer fill-current",
                        regionShareColor(slice.percentage),
                      )
                    : "fill-muted-foreground/20",
                  hoveredSlice && hoveredSlice.code !== code && "opacity-60",
                )}
                onClick={slice && (() => onSelect(code))}
                onPointerMove={slice && (event => hover(code, event))}
                onPointerLeave={() => setHovered(null)}
              />
            )
          })}
        </svg>
        {hovered && hoveredSlice && (
          <div
            className="pointer-events-none absolute z-50 -translate-x-1/2 -translate-y-[calc(100%+10px)] whitespace-nowrap rounded-lg border border-border bg-popover px-3 py-2 text-center text-xs text-muted-foreground shadow-lg"
            style={{ left: hovered.x, top: hovered.y }}
          >
            <p className="text-sm font-medium text-popover-foreground">
              {t.exposure.codes[hovered.code]}
            </p>
            <p>
              <Sensitive>
                {shareText(hoveredSlice.percentage, locale)} ·{" "}
                {formatCurrency(hoveredSlice.value, locale, currency)}
              </Sensitive>
            </p>
          </div>
        )}
      </div>
      {caption && <div className="mt-2 text-center">{caption}</div>}
    </div>
  )
}
