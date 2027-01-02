import { ChevronRight, X } from "lucide-react"

import {
  DIALOG_BODY_CLASS,
  DIALOG_CARD_CLASS,
} from "@/components/manual/ManualDialog"
import { Button } from "@/components/ui/Button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card"
import { Sensitive } from "@/components/ui/Sensitive"
import { useI18n } from "@/i18n"
import { formatCurrency } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import {
  UNKNOWN_EXPOSURE,
  type ExposureCode,
  type ExposureDimension,
} from "@/types/instrumentExposure"
import {
  incompleteDimensions,
  type ExposureByKey,
  type ExposurePart,
} from "@/utils/instrumentExposure"
import { AIFillButton } from "./AIFillButton"
import { shareText } from "./exposureText"
import { ExposureMark } from "./ExposureMark"
import { HoldingLogo } from "./HoldingLogo"
import { RegionCountries } from "./RegionCountries"

interface ExposureSliceDialogProps {
  code: ExposureCode
  dimension: ExposureDimension
  /** Of everything that is spread. */
  percentage: number
  parts: ExposurePart[]
  byKey: ExposureByKey
  currency: string
  onSelect: (key: string) => void
  onClose: () => void
}

/** The holdings a slice is made of. */
export function ExposureSliceDialog({
  code,
  dimension,
  percentage,
  parts,
  byKey,
  currency,
  onSelect,
  onClose,
}: ExposureSliceDialogProps) {
  const { t, locale } = useI18n()
  const total = parts.reduce((sum, part) => sum + part.value, 0)
  const fillable = parts.flatMap(({ key }) => {
    const holding = byKey.get(key)
    return holding && incompleteDimensions(holding).includes(dimension)
      ? [key]
      : []
  })

  return (
    <Card className={DIALOG_CARD_CLASS} data-testid="exposure-slice">
      <CardHeader className="flex shrink-0 flex-row items-start justify-between gap-4 space-y-0 pb-3">
        <div className="min-w-0 space-y-1">
          <CardTitle className="flex items-center gap-2 text-xl">
            <ExposureMark
              code={code}
              dimension={dimension}
              percentage={percentage}
              className="h-5 w-5"
            />
            {t.exposure.codes[code]}
          </CardTitle>
          <p className="text-sm text-muted-foreground">
            <Sensitive>{formatCurrency(total, locale, currency)}</Sensitive>
          </p>
          <RegionCountries code={code} />
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="shrink-0"
          onClick={onClose}
          aria-label={t.common.close}
        >
          <X className="h-4 w-4" />
        </Button>
      </CardHeader>
      <CardContent className={cn("space-y-3 px-0", DIALOG_BODY_CLASS)}>
        {code === UNKNOWN_EXPOSURE && (
          <div className="space-y-3 px-6">
            <p className="text-sm text-muted-foreground">
              {t.exposure.classify[dimension]}
            </p>
            {fillable.length > 0 && (
              <AIFillButton request={{ keys: fillable }} onOpen={onClose} />
            )}
          </div>
        )}
        <ul className="divide-y divide-border/50">
          {parts.map(part => {
            const holding = byKey.get(part.key)
            return (
              <li key={part.key}>
                <button
                  type="button"
                  // what is still being added cannot be classified yet
                  disabled={!holding}
                  onClick={() => onSelect(part.key)}
                  className="flex w-full items-center gap-3 px-6 py-2.5 text-left transition-colors enabled:hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
                >
                  {holding && <HoldingLogo holding={holding} size="sm" />}
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">
                    {part.name}
                  </span>
                  <span className="shrink-0 text-right text-sm tabular-nums">
                    <Sensitive>
                      {formatCurrency(part.value, locale, currency)}
                    </Sensitive>
                    {part.percentage < 99.995 && (
                      <span className="block text-xs text-muted-foreground">
                        {shareText(part.percentage, locale)}
                      </span>
                    )}
                  </span>
                  {holding && (
                    <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      </CardContent>
    </Card>
  )
}
