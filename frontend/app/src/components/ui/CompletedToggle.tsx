import { History, Loader2 } from "lucide-react"

import { useI18n } from "@/i18n"
import { cn } from "@/lib/utils"
import { BADGE_BUTTON_CLASS } from "./badgeButton"

interface CompletedToggleProps {
  visible: boolean
  loading?: boolean
  onToggle: () => void
}

/** Shows or hides the investments of a page that are over. */
export function CompletedToggle({
  visible,
  loading,
  onToggle,
}: CompletedToggleProps) {
  const { t } = useI18n()
  const copy = t.investments.historicSection
  const label = visible ? copy.hideToggle : copy.showToggle

  return (
    <button
      type="button"
      className={cn(
        BADGE_BUTTON_CLASS,
        "ml-auto shrink-0",
        visible &&
          "border-foreground bg-foreground text-background hover:bg-foreground/90",
      )}
      onClick={onToggle}
      aria-label={label}
      data-testid="toggle-completed"
    >
      {loading ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
      ) : (
        <History className="h-3.5 w-3.5" />
      )}
      <span className="hidden min-[380px]:max-sm:inline">
        {copy.toggleShort}
      </span>
      <span className="hidden sm:inline">{label}</span>
    </button>
  )
}
