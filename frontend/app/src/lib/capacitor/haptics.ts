import { isAndroid, isIOS, isNativeMobile } from "@/lib/platform"
import { HapticFeedback, type HapticType } from "./plugins"

const STORAGE_KEY = "finanze-haptics"
const ENABLED = "on"
const DISABLED = "off"
// Closer than this two taps feel like a single longer buzz
const MIN_GAP_MS = 25

let enabledByDefault = true
let lastFeedbackAt = -Infinity

/** Phones that only have a plain vibration motor start with haptics off. */
export async function loadHapticsDefault() {
  if (!isAndroid()) return

  try {
    enabledByDefault = (await HapticFeedback.isSupported()).supported
  } catch (error) {
    console.error("Failed to check the haptics of the device:", error)
  }
}

export function areHapticsEnabled(): boolean {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return stored ? stored !== DISABLED : enabledByDefault
  } catch {
    return enabledByDefault
  }
}

export function setHapticsEnabled(enabled: boolean) {
  try {
    localStorage.setItem(STORAGE_KEY, enabled ? ENABLED : DISABLED)
  } catch (error) {
    console.error("Failed to store the haptic feedback preference:", error)
  }
}

/** Wakes up the iOS haptic engine so the next feedback has no delay. */
export function prepareHaptic(type: HapticType) {
  if (!isIOS() || !areHapticsEnabled()) return

  void HapticFeedback.prepare({ type }).catch(error => {
    console.error("Failed to prepare haptic feedback:", error)
  })
}

/** Does nothing when the previous feedback was less than `minGapMs` ago. */
export function triggerHaptic(type: HapticType, minGapMs = MIN_GAP_MS) {
  if (!isNativeMobile() || !areHapticsEnabled()) return

  const now = performance.now()
  if (now - lastFeedbackAt < minGapMs) return
  lastFeedbackAt = now

  void HapticFeedback.perform({ type }).catch(error => {
    console.error("Failed to trigger haptic feedback:", error)
  })
}
