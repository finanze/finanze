import { useRef, type PointerEvent } from "react"

// A finger that has moved less than this is still tapping
const TAP_DISTANCE = 8

interface HeldTouch {
  x: number
  y: number
  /** Where a tap would leave the slider, if it would move it. */
  position: number | null
}

interface SlideGestureOptions {
  disabled?: boolean
  onGrab: () => void
  onSlide: (position: number) => void
  onCommit: (position: number) => void
  onRelease: () => void
}

/**
 * Props for a Radix slider that lets the page scroll under it. Radix moves the
 * thumb as soon as the track is touched, so a finger changes nothing until it
 * slides sideways or is lifted where it was. The slider needs `touch-pan-y`.
 */
export function useSlideGesture({
  disabled,
  onGrab,
  onSlide,
  onCommit,
  onRelease,
}: SlideGestureOptions) {
  const held = useRef<HeldTouch | null>(null)
  const sliding = useRef(false)

  const startSliding = () => {
    held.current = null
    sliding.current = true
    onGrab()
  }

  return {
    onPointerDown: (event: PointerEvent) => {
      if (disabled) return
      if (event.pointerType !== "touch") return startSliding()
      held.current = { x: event.clientX, y: event.clientY, position: null }
    },
    onPointerMove: (event: PointerEvent) => {
      const touch = held.current
      if (!touch) return
      const across = Math.abs(event.clientX - touch.x)
      const along = Math.abs(event.clientY - touch.y)
      if (across > TAP_DISTANCE && across > along) return startSliding()
      if (along > TAP_DISTANCE) touch.position = null
      // Radix ignores the events that were already handled
      event.preventDefault()
    },
    onPointerUp: () => {
      const position = held.current?.position ?? null
      held.current = null
      if (position === null) return
      startSliding()
      onSlide(position)
      onCommit(position)
    },
    // Also comes when the browser takes the finger to scroll the page
    onLostPointerCapture: () => {
      held.current = null
      if (!sliding.current) return
      sliding.current = false
      onRelease()
    },
    onValueChange: ([position]: number[]) => {
      if (held.current) held.current.position = position
      else onSlide(position)
    },
    onValueCommit: ([position]: number[]) => onCommit(position),
  }
}
