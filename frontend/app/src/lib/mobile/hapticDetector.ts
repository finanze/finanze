import { prepareHaptic, triggerHaptic } from "@/lib/capacitor/haptics"
import type { HapticType } from "@/lib/capacitor/plugins"

// data-haptic forces a type of feedback, or "none"
const CONTROLS =
  "[data-haptic], [role=switch], [role=tab], [role=radio], [role=option], [aria-pressed]"
const MUTED = ":disabled, [aria-disabled=true], [data-haptic=none]"
const SELECTED =
  "[aria-checked=true], [aria-selected=true], [aria-pressed=true]"

function findControl(event: Event): Element | null {
  if (!(event.target instanceof Element)) return null
  const control = event.target.closest(CONTROLS)
  return control && !control.matches(MUTED) ? control : null
}

function feedbackFor(control: Element, wasSelected: boolean): HapticType {
  const forced = control.getAttribute("data-haptic")
  if (forced) return forced as HapticType
  if (control.getAttribute("role") !== "switch") return "selection"
  return wasSelected ? "toggleOff" : "toggleOn"
}

/** Gives haptic feedback to every switch, tab, option and toggle of the app,
 * told apart by their ARIA state. */
export function startHapticDetector(): () => void {
  let pressed: { control: Element; selected: boolean } | null = null

  const onPointerDown = (event: PointerEvent) => {
    const control = findControl(event)
    if (!control) {
      pressed = null
      return
    }
    // Radix tabs are already selected by the time the click arrives
    pressed = { control, selected: control.matches(SELECTED) }
    prepareHaptic(feedbackFor(control, pressed.selected))
  }

  const onClick = (event: MouseEvent) => {
    const input = event.target
    if (input instanceof HTMLInputElement && input.type === "checkbox") {
      // Already toggled here, while on change React may have set it back
      if (!input.closest("[data-haptic=none]"))
        triggerHaptic(input.checked ? "toggleOn" : "toggleOff")
      return
    }

    const control = findControl(event)
    if (!control) return
    const wasSelected =
      pressed?.control === control
        ? pressed.selected
        : control.matches(SELECTED)
    pressed = null
    const feedback = feedbackFor(control, wasSelected)

    if (feedback !== "selection" || !wasSelected) {
      triggerHaptic(feedback)
      return
    }
    // Pressing the chosen option of a group again changes nothing
    setTimeout(() => {
      if (!control.matches(SELECTED)) triggerHaptic(feedback)
    })
  }

  const onChange = (event: Event) => {
    const input = event.target
    if (!(input instanceof HTMLInputElement) || input.type !== "radio") return
    if (!input.closest("[data-haptic=none]")) triggerHaptic("selection")
  }

  document.addEventListener("pointerdown", onPointerDown, true)
  document.addEventListener("click", onClick, true)
  document.addEventListener("change", onChange, true)

  return () => {
    document.removeEventListener("pointerdown", onPointerDown, true)
    document.removeEventListener("click", onClick, true)
    document.removeEventListener("change", onChange, true)
  }
}
