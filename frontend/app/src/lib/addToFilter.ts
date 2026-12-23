import type { Dispatch, SetStateAction } from "react"
import { triggerHaptic } from "@/lib/capacitor/haptics"

/** Filters by what a badge shows, with haptic feedback unless it already did. */
export function addToFilter(
  selected: string[],
  setSelected: Dispatch<SetStateAction<string[]>>,
  value: string | null | undefined,
) {
  if (!value || selected.includes(value)) return

  triggerHaptic("selection")
  setSelected(prev => (prev.includes(value) ? prev : [...prev, value]))
}
