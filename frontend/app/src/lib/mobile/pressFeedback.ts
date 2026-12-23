const PRESSABLE =
  "button, a[href], summary, [role=button], [role=tab], [role=option], .cursor-pointer, [data-press]"
const EXCLUDED =
  ":disabled, [aria-disabled=true], [role=switch], [data-press=none]"
// What they open is placed and sized after them, so their size must not change
const ANCHOR = "[aria-haspopup], [aria-expanded], [role=combobox]"

// A scroll that starts on a button takes about this long to cancel the press
const PRESS_DELAY_MS = 70
const PRESS_MS = 90
const RELEASE_MS = 200
const PRESSED_OPACITY = 0.78
const MIN_SCALE = 0.97
const MAX_SHRINK_PX = 5
const MAX_VIEWPORT_SHARE = 0.6

interface Press {
  element: HTMLElement
  pointerId: number
  frame: Keyframe
  timer: ReturnType<typeof setTimeout>
  animation?: Animation
}

function pressedFrame(element: HTMLElement): Keyframe | null {
  const { width, height } = element.getBoundingClientRect()
  if (!width || height > window.innerHeight * MAX_VIEWPORT_SHARE) return null

  const opacity = Number(getComputedStyle(element).opacity) * PRESSED_OPACITY
  const still =
    element.matches(ANCHOR) ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  if (still) return { opacity }

  const scale = Math.max(MIN_SCALE, 1 - MAX_SHRINK_PX / width)
  return { opacity, scale: String(scale) }
}

/** Dims and shrinks what the finger presses, since :active alone shows nothing
 * on most of the app. */
export function startPressFeedback(): () => void {
  let press: Press | null = null

  const release = () => {
    if (!press) return
    const { element, frame, timer, animation } = press
    press = null
    clearTimeout(timer)
    animation?.cancel()
    element.animate([frame, {}], { duration: RELEASE_MS, easing: "ease-out" })
  }

  const onPointerDown = (event: PointerEvent) => {
    if (!event.isPrimary || event.pointerType === "mouse") return
    if (!(event.target instanceof Element)) return
    release()

    const element = event.target.closest(PRESSABLE)
    if (!(element instanceof HTMLElement) || element.matches(EXCLUDED)) return
    const frame = pressedFrame(element)
    if (!frame) return

    const started: Press = {
      element,
      pointerId: event.pointerId,
      frame,
      timer: setTimeout(() => {
        started.animation = element.animate([{}, frame], {
          duration: PRESS_MS,
          easing: "ease-out",
          fill: "forwards",
        })
      }, PRESS_DELAY_MS),
    }
    press = started
  }

  const onPointerUp = (event: PointerEvent) => {
    if (press?.pointerId === event.pointerId) release()
  }

  const onPointerCancel = (event: PointerEvent) => {
    if (press?.pointerId !== event.pointerId) return
    if (press.animation) {
      release()
      return
    }
    clearTimeout(press.timer)
    press = null
  }

  document.addEventListener("pointerdown", onPointerDown, true)
  document.addEventListener("pointerup", onPointerUp, true)
  document.addEventListener("pointercancel", onPointerCancel, true)

  return () => {
    release()
    document.removeEventListener("pointerdown", onPointerDown, true)
    document.removeEventListener("pointerup", onPointerUp, true)
    document.removeEventListener("pointercancel", onPointerCancel, true)
  }
}
