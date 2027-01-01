import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

interface BadgeOptionProps {
  active: boolean
  onSelect: () => void
  icon?: ReactNode
  children: ReactNode
}

/** One of a few choices, to pick it in a form. */
export function BadgeOption({
  active,
  onSelect,
  icon,
  children,
}: BadgeOptionProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onSelect}
      className={cn(
        "px-2.5 py-1 text-xs font-semibold rounded-full border transition-all select-none inline-flex items-center gap-1.5",
        active
          ? "bg-foreground text-background border-foreground"
          : "bg-transparent text-muted-foreground border-border hover:border-foreground/40 hover:text-foreground",
      )}
    >
      {icon}
      {children}
    </button>
  )
}
