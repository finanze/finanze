import { useId, useState, type ReactNode } from "react"
import { ChevronDown } from "lucide-react"

import { Collapse } from "@/components/ui/Collapse"
import { cn } from "@/lib/utils"

interface FormSectionProps {
  title: string
  children: ReactNode
  collapsible?: boolean
  /** Keeps it open while something inside needs to be corrected. */
  forceOpen?: boolean
  /** What it comes to, while it is closed. */
  aside?: ReactNode
  /** For the ones that are also opened from somewhere else. */
  open?: boolean
  onOpenChange?: (open: boolean) => void
}

export function FormSection({
  title,
  children,
  collapsible,
  forceOpen,
  aside,
  open: controlledOpen,
  onOpenChange,
}: FormSectionProps) {
  const [ownOpen, setOwnOpen] = useState(false)
  const open = controlledOpen ?? ownOpen
  const setOpen = onOpenChange ?? setOwnOpen
  const contentId = useId()
  const fields = <div className="grid grid-cols-2 gap-3">{children}</div>

  if (!collapsible) {
    return (
      <section className="space-y-3">
        <h3 className="text-sm font-medium">{title}</h3>
        {fields}
      </section>
    )
  }

  const isOpen = open || Boolean(forceOpen)
  return (
    <section className="space-y-3 border-t pt-4">
      <h3>
        <button
          type="button"
          onClick={() => setOpen(!isOpen)}
          aria-expanded={isOpen}
          aria-controls={contentId}
          className="flex w-full items-center gap-2 text-sm font-medium"
        >
          <span className="flex-1 text-left">{title}</span>
          {!isOpen && aside && (
            <span className="text-xs font-normal text-muted-foreground">
              {aside}
            </span>
          )}
          <ChevronDown
            className={cn(
              "h-4 w-4 text-muted-foreground transition-transform",
              isOpen && "rotate-180",
            )}
          />
        </button>
      </h3>
      {/* collapsing clips, and would cut the focus ring of the fields */}
      <div className="-mx-1 !mt-0">
        <Collapse open={isOpen} id={contentId}>
          <div className="px-1 pb-1">{fields}</div>
        </Collapse>
      </div>
    </section>
  )
}
