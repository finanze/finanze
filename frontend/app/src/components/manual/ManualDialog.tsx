import {
  useEffect,
  useState,
  type CSSProperties,
  type PointerEvent,
  type ReactNode,
} from "react"
import { createPortal } from "react-dom"
import { AnimatePresence, motion } from "framer-motion"

import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { cn } from "@/lib/utils"

const SIZES = {
  md: "max-w-md",
  lg: "max-w-lg",
  xl: "max-w-2xl",
} as const

/** Card classes that keep the header and footer in view and scroll the rest. */
export const DIALOG_CARD_CLASS = "flex max-h-full min-h-0 flex-col"
export const DIALOG_BODY_CLASS =
  "min-h-0 flex-1 overflow-y-auto overscroll-contain"
export const DIALOG_FOOTER_CLASS =
  "shrink-0 flex flex-wrap justify-end gap-2 border-t border-border/60 pt-4"

interface VisibleViewport {
  top: number
  height: number
}

/** The part of the screen the user can see, which shrinks when an on-screen
 * keyboard opens over the page. */
function useVisibleViewport(active: boolean): VisibleViewport | null {
  const [viewport, setViewport] = useState<VisibleViewport | null>(null)

  useEffect(() => {
    const visual = typeof window !== "undefined" ? window.visualViewport : null
    if (!active || !visual) {
      setViewport(null)
      return
    }
    const update = () =>
      setViewport({ top: visual.offsetTop, height: visual.height })
    update()
    visual.addEventListener("resize", update)
    visual.addEventListener("scroll", update)
    return () => {
      visual.removeEventListener("resize", update)
      visual.removeEventListener("scroll", update)
    }
  }, [active])

  return viewport
}

interface ManualDialogProps {
  open: boolean
  onClose: () => void
  size?: keyof typeof SIZES
  children: ReactNode
}

/**
 * Modal shell for the manual position dialogs. It is portalled to the body so
 * the backdrop covers the whole window whatever page hosts it, and it fits the
 * visible viewport so the footer stays reachable on phones, also with the
 * keyboard open.
 */
export function ManualDialog({
  open,
  onClose,
  size = "lg",
  children,
}: ManualDialogProps) {
  useModalBackHandler(open, onClose)
  const viewport = useVisibleViewport(open)

  const style: CSSProperties | undefined = viewport
    ? { top: viewport.top, height: viewport.height, bottom: "auto" }
    : undefined

  const content = (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          style={style}
          className="fixed inset-0 z-[18000] flex items-center justify-center bg-black/50 px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]"
          data-testid="manual-dialog-backdrop"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className={cn(
              "flex max-h-full min-h-0 w-full flex-col",
              SIZES[size],
            )}
          >
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )

  return typeof document !== "undefined"
    ? createPortal(content, document.body)
    : content
}

/**
 * For buttons inside a clickable card header: keeps the press on the button
 * even if the card moves under the pointer before it is released, so the click
 * reaches the button instead of toggling the card.
 */
export function holdPointer(event: PointerEvent<HTMLElement>) {
  if (event.pointerType === "mouse" && event.button !== 0) return
  event.currentTarget.setPointerCapture?.(event.pointerId)
}

/** Whether a press on a clickable card header started on one of its actions. */
export function startedOnAction(event: PointerEvent<HTMLElement>): boolean {
  return Boolean((event.target as HTMLElement).closest("[data-no-expand]"))
}
