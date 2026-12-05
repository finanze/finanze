import { useState, type ReactNode } from "react"

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import type { ProductType } from "@/types/position"
import { GoalEditor } from "./GoalEditor"

interface GoalPopoverProps {
  productType: ProductType
  assetKey?: string | null
  assetName?: string | null
  label: string
  align?: "start" | "center" | "end"
  children: ReactNode
  footer?: ReactNode
}

export function GoalPopover({
  productType,
  assetKey,
  assetName,
  label,
  align = "start",
  children,
  footer,
}: GoalPopoverProps) {
  const [open, setOpen] = useState(false)

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{children}</PopoverTrigger>
      <PopoverContent
        align={align}
        collisionPadding={12}
        className="max-h-[var(--radix-popover-content-available-height)] w-72 overflow-y-auto"
        data-no-expand
        onClick={event => event.stopPropagation()}
      >
        {open && (
          <GoalEditor
            productType={productType}
            assetKey={assetKey}
            assetName={assetName}
            label={label}
            onDone={() => setOpen(false)}
          />
        )}
        {open && footer}
      </PopoverContent>
    </Popover>
  )
}
