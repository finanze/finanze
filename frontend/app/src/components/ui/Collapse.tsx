import type { ReactNode } from "react"
import { AnimatePresence, motion, useReducedMotion } from "framer-motion"

interface CollapseProps {
  open: boolean
  children: ReactNode
  id?: string
}

// Animates height and opacity when its content mounts and unmounts. The top gap
// lives inside the clipped wrapper so it collapses with the rest instead of
// leaving a margin behind (the parent's space-y margin is cancelled with !mt-0)
function Collapse({ open, children, id }: CollapseProps) {
  const reduceMotion = useReducedMotion()
  const transition = {
    duration: reduceMotion ? 0 : 0.22,
    ease: [0.4, 0, 0.2, 1] as const,
  }

  return (
    <AnimatePresence initial={false}>
      {open && (
        <motion.div
          key="content"
          id={id}
          className="!mt-0 overflow-hidden"
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: "auto", opacity: 1 }}
          exit={{ height: 0, opacity: 0 }}
          transition={transition}
        >
          <div className="pt-3">{children}</div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

export { Collapse }
