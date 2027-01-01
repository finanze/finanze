import type { ReactNode } from "react"
import { useI18n } from "@/i18n"
import { Badge } from "@/components/ui/Badge"
import { EntityBadge } from "@/components/ui/EntityBadge"
import { SourceBadge } from "@/components/ui/SourceBadge"
import { DataSource } from "@/types"
import { categoryLabel } from "./alternativeLabels"

// the icon of the source badge makes it taller than the ones with only text
const BADGE_HEIGHT = "min-h-6"

interface AlternativeBadgesProps {
  state: string | null
  /** It is over, so its state stands out less than the one of what is held. */
  closed?: boolean
  entity: string
  category: string
  source: DataSource
  onEntityClick: () => void
  onSourceClick?: () => void
  children?: ReactNode
}

export function AlternativeBadges({
  state,
  closed = false,
  entity,
  category,
  source,
  onEntityClick,
  onSourceClick,
  children,
}: AlternativeBadgesProps) {
  const { t } = useI18n()

  return (
    <div
      className="flex flex-wrap items-center gap-1.5"
      data-testid="alternative-badges"
    >
      {state && (
        <Badge
          variant={closed ? "secondary" : "default"}
          className={BADGE_HEIGHT}
        >
          {state}
        </Badge>
      )}
      <span data-no-expand className="inline-flex">
        <EntityBadge
          name={entity}
          className={BADGE_HEIGHT}
          onClick={onEntityClick}
        />
      </span>
      <Badge variant="outline" className={BADGE_HEIGHT}>
        {categoryLabel(category, t)}
      </Badge>
      {source !== DataSource.REAL && (
        <span data-no-expand className="inline-flex">
          <SourceBadge
            source={source}
            title={t.management?.source}
            className={BADGE_HEIGHT}
            onClick={onSourceClick}
          />
        </span>
      )}
      {children}
    </div>
  )
}
