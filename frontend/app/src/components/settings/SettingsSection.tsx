import { useId, type ReactNode } from "react"
import { ChevronDown, type LucideIcon } from "lucide-react"
import { Collapse } from "@/components/ui/Collapse"
import { cn } from "@/lib/utils"

// The sections of a card touch its edges on mobile, so its content has no padding
export const SETTINGS_SECTIONS_CLASS = "p-0 md:space-y-4 md:p-6 md:pt-0"

interface SettingsSectionProps {
  icon: LucideIcon
  title: string
  description: string
  expanded: boolean
  onToggle: () => void
  badge?: ReactNode
  children: ReactNode
  "data-testid"?: string
}

export function SettingsSection({
  icon: Icon,
  title,
  description,
  expanded,
  onToggle,
  badge,
  children,
  "data-testid": testId,
}: SettingsSectionProps) {
  const id = useId()

  return (
    <div
      className="border-t border-border/50 md:border-t-0"
      data-testid={testId}
    >
      <button
        type="button"
        className="flex w-full items-center justify-between gap-3 bg-muted/20 px-6 py-3 text-left transition-colors hover:bg-muted/30 dark:bg-muted/10 dark:hover:bg-muted/20 md:rounded-md md:border md:border-border/50 md:px-3 md:py-2"
        aria-expanded={expanded}
        aria-controls={id}
        onClick={onToggle}
      >
        <div className="flex items-start gap-3">
          <Icon
            aria-hidden="true"
            className="mt-0.5 h-5 w-5 shrink-0 text-primary"
          />
          <div>
            <p className="font-medium">{title}</p>
            <p className="text-xs text-muted-foreground">{description}</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {badge}
          <ChevronDown
            aria-hidden="true"
            className={cn(
              "h-4 w-4 transition-transform duration-200",
              expanded && "rotate-180",
            )}
          />
        </div>
      </button>
      <Collapse open={expanded} id={id}>
        <div className="space-y-4 px-6 pb-5 pt-1 md:rounded-md md:border md:border-dashed md:border-border/60 md:bg-background/60 md:p-4 md:dark:bg-muted/10">
          {children}
        </div>
      </Collapse>
    </div>
  )
}
