import {
  useLayoutEffect,
  useRef,
  type CSSProperties,
  type ReactNode,
} from "react"

import { cn } from "@/lib/utils"

/** A line of text that gets smaller when it does not fit in its box. */
export function FitText({
  children,
  className,
  style,
}: {
  children: ReactNode
  className?: string
  style?: CSSProperties
}) {
  const boxRef = useRef<HTMLDivElement>(null)
  const textRef = useRef<HTMLSpanElement>(null)

  useLayoutEffect(() => {
    const box = boxRef.current
    const text = textRef.current
    if (!box || !text) return

    const fit = () => {
      // always measured at its full size, or it could go back and forth
      text.style.fontSize = "1em"
      const scale = box.clientWidth / text.offsetWidth
      if (scale < 1) text.style.fontSize = `${scale}em`
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(box)
    observer.observe(text)
    return () => observer.disconnect()
  }, [])

  return (
    <div
      ref={boxRef}
      className={cn("flex justify-center whitespace-nowrap", className)}
      style={style}
    >
      <span ref={textRef}>{children}</span>
    </div>
  )
}
