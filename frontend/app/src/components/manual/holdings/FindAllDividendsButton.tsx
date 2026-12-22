import { Coins } from "lucide-react"

import { useI18n } from "@/i18n"
import { BADGE_BUTTON_CLASS } from "@/components/ui/badgeButton"
import { cn } from "@/lib/utils"
import type {
  HoldingDraftLike,
  useManualHoldingActions,
} from "./useManualHoldingActions"

interface FindAllDividendsButtonProps {
  // what the page shows, some of it not kept by hand
  drafts: (HoldingDraftLike | null | undefined)[]
  holdings: Pick<
    ReturnType<typeof useManualHoldingActions>,
    "blocked" | "findsSplits" | "openDividends"
  >
}

/** Looks for the dividends of every hand-kept holding a page shows. */
export function FindAllDividendsButton({
  drafts,
  holdings,
}: FindAllDividendsButtonProps) {
  const { t } = useI18n()
  const copy = t.management.manualPositions.holdings
  const saved = drafts.filter((draft): draft is HoldingDraftLike =>
    Boolean(draft?.originalId),
  )
  if (saved.length === 0) return null
  const label = holdings.findsSplits
    ? copy.actions.dividendsAndSplits
    : copy.actions.dividends

  return (
    <button
      type="button"
      className={cn(BADGE_BUTTON_CLASS, "ml-auto")}
      onClick={() => holdings.openDividends(saved)}
      disabled={holdings.blocked}
      title={holdings.blocked ? copy.trade.saveFirst : undefined}
      aria-label={label}
      data-testid="find-all-dividends"
    >
      <Coins className="h-3.5 w-3.5" />
      <span className="sm:hidden">{copy.actions.dividendsShort}</span>
      <span className="hidden sm:inline">{label}</span>
    </button>
  )
}
