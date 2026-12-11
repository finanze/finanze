import { useCallback, useState, type ReactNode } from "react"

import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import type { ProductType } from "@/types/position"
import { GoalEditor } from "./GoalEditor"

const NARROW_QUERY = "(max-width: 639px)"
// Keeps the popover clear of the floating bottom navigation on phones
const NARROW_COLLISION_PADDING = { top: 12, right: 12, bottom: 88, left: 12 }

interface GoalPopoverProps {
  productType: ProductType
  assetKey?: string | null
  assetName?: string | null
  label: string
  note?: string
  align?: "start" | "center" | "end"
  children: ReactNode
  footer?: ReactNode
}

function BackButtonClose({ onClose }: { onClose: () => void }) {
  useModalBackHandler(true, onClose)
  return null
}

const matches = (query: string) =>
  typeof window !== "undefined" && Boolean(window.matchMedia?.(query).matches)

export function GoalPopover({
  productType,
  assetKey,
  assetName,
  label,
  note,
  align = "center",
  children,
  footer,
}: GoalPopoverProps) {
  const [open, setOpen] = useState(false)
  const close = useCallback(() => setOpen(false), [])
  const narrow = open && matches(NARROW_QUERY)

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{children}</PopoverTrigger>
      <PopoverContent
        align={align}
        collisionPadding={narrow ? NARROW_COLLISION_PADDING : 12}
        className="z-[18050] max-h-[var(--radix-popover-content-available-height)] w-[calc(100vw-24px)] overflow-y-auto sm:w-72"
        data-no-expand
        onClick={event => event.stopPropagation()}
        onOpenAutoFocus={event => {
          // Focusing the amount on touch screens pops the keyboard over the popover
          if (matches("(pointer: coarse)")) event.preventDefault()
        }}
      >
        {open && (
          <>
            <BackButtonClose onClose={close} />
            <GoalEditor
              productType={productType}
              assetKey={assetKey}
              assetName={assetName}
              label={label}
              note={note}
              onDone={close}
            />
            {footer}
          </>
        )}
      </PopoverContent>
    </Popover>
  )
}
