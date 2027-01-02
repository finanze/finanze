import { Loader2, Sparkles } from "lucide-react"

import { Button } from "@/components/ui/Button"
import {
  useExposureSuggestions,
  type FillRequest,
} from "@/context/ExposureSuggestionsContext"
import { useI18n } from "@/i18n"

interface AIFillButtonProps {
  request?: FillRequest
  /** Before its dialog opens. */
  onOpen?: () => void
}

/** Opens the dialog to fill in investments with an AI, or takes back to the
 * answers that are on their way or waiting to be reviewed. */
export function AIFillButton({ request, onOpen }: AIFillButtonProps) {
  const copy = useI18n().t.exposure.ai
  const { items, openFill } = useExposureSuggestions()
  const waiting = items.filter(({ isWatched }) => !isWatched)
  const isAsking = waiting.some(
    ({ status }) => status === "waiting" || status === "asking",
  )

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className="shrink-0"
      onClick={() => {
        onOpen?.()
        openFill(request)
      }}
      data-testid="exposure-ai-open"
    >
      {isAsking ? (
        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
      ) : (
        <Sparkles className="mr-2 h-4 w-4 text-violet-500" />
      )}
      {isAsking
        ? copy.asking
        : waiting.length > 0
          ? copy.reviewTitle
          : copy.fill}
    </Button>
  )
}
