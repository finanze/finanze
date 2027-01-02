import { useId, useState } from "react"
import { Sparkles } from "lucide-react"

import { ExternalSuggestionsSurface } from "@/components/labels/ExternalSuggestionsSurface"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import {
  useExposureSuggestions,
  type ExposureSuggestionItem,
} from "@/context/ExposureSuggestionsContext"
import { useAIModelOptions } from "@/hooks/useAIModelOptions"
import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { AITask } from "@/types/ai"
import type {
  ExposureDimension,
  ExposureHolding,
} from "@/types/instrumentExposure"
import { DIMENSIONS, incompleteDimensions } from "@/utils/instrumentExposure"
import {
  AI_FILL_SURFACE_CLASS,
  AIFillForm,
  DEFAULT_AI_FILL,
  candidatesOf,
  suggestionOptions,
} from "./AIFillForm"
import { suggestionErrorText } from "./exposureText"

interface AIFillPanelProps {
  holding: ExposureHolding
  /** What was asked from here, until its answer is taken. */
  item?: ExposureSuggestionItem
  onLeave: () => void
}

/** Asks an AI for one investment. */
export function AIFillPanel({ holding, item, onLeave }: AIFillPanelProps) {
  const { t } = useI18n()
  const copy = t.exposure.ai
  const { ask, remove } = useExposureSuggestions()
  const models = useAIModelOptions(AITask.INSTRUMENT_DATA)
  const labelId = useId()
  const [choice, setChoice] = useState(DEFAULT_AI_FILL)
  const [dimensions, setDimensions] = useState<ExposureDimension[]>(() => {
    const incomplete = incompleteDimensions(holding)
    return incomplete.length > 0 ? incomplete : [...DIMENSIONS]
  })

  return (
    <ExternalSuggestionsSurface
      className={AI_FILL_SURFACE_CLASS}
      data-testid="exposure-ai-panel"
    >
      {item && !item.error ? (
        <div className="flex items-center gap-3" role="status">
          <LoadingSpinner size="sm" className="shrink-0" />
          <p className="min-w-0 flex-1 text-sm">
            {copy.asking}
            <span className="block text-xs text-muted-foreground">
              {copy.askingHint}
            </span>
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="shrink-0"
            onClick={() => remove([item.id])}
          >
            {t.common.cancel}
          </Button>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-3">
            <span className="text-sm font-medium" id={labelId}>
              {copy.whatToFill}
            </span>
            <div role="group" aria-labelledby={labelId} className="flex gap-2">
              {DIMENSIONS.map(dimension => {
                const isOn = dimensions.includes(dimension)
                return (
                  <button
                    key={dimension}
                    type="button"
                    aria-pressed={isOn}
                    onClick={() =>
                      setDimensions(
                        DIMENSIONS.filter(other =>
                          other === dimension
                            ? !isOn
                            : dimensions.includes(other),
                        ),
                      )
                    }
                    className={cn(
                      "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                      isOn
                        ? "border-violet-500/60 bg-violet-500/15 text-foreground"
                        : "border-border bg-background/70 text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {dimension === "REGION"
                      ? t.exposure.region
                      : t.exposure.sector}
                  </button>
                )
              })}
            </div>
          </div>
          <AIFillForm
            models={models}
            value={choice}
            onChange={setChoice}
            sheets={holding.has_sheet ? 1 : 0}
            isSingle
            onLeave={onLeave}
          />
          <div className="space-y-3">
            {item?.error && (
              <p role="alert" className="text-sm text-destructive">
                {suggestionErrorText(t, item.error)}
              </p>
            )}
            <div className="flex justify-end">
              <Button
                type="button"
                size="sm"
                disabled={
                  candidatesOf(choice, models).length === 0 ||
                  dimensions.length === 0
                }
                onClick={() =>
                  ask(
                    [{ holding, dimensions }],
                    suggestionOptions(choice),
                    true,
                  )
                }
                data-testid="exposure-ai-ask"
              >
                <Sparkles className="mr-2 h-4 w-4" />
                {item?.error ? t.common.retry : copy.ask}
              </Button>
            </div>
          </div>
        </div>
      )}
    </ExternalSuggestionsSurface>
  )
}
