import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { PlatformType } from "@/types"
import {
  areHapticsEnabled,
  loadHapticsDefault,
  prepareHaptic,
  setHapticsEnabled,
  triggerHaptic,
} from "@/lib/capacitor/haptics"

const plugin = vi.hoisted(() => ({
  isSupported: vi.fn(),
  prepare: vi.fn(),
  perform: vi.fn(),
}))

vi.mock("@/lib/capacitor/plugins", () => ({ HapticFeedback: plugin }))

let now = 0

beforeEach(() => {
  localStorage.clear()
  window.platform = { type: PlatformType.IOS }
  plugin.isSupported.mockReset()
  plugin.prepare.mockReset().mockResolvedValue(undefined)
  plugin.perform.mockReset().mockResolvedValue(undefined)
  now += 10_000
  vi.spyOn(performance, "now").mockImplementation(() => now)
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe("haptics", () => {
  it("prepares silently and gives feedback only on demand", () => {
    prepareHaptic("light")

    expect(plugin.prepare).toHaveBeenCalledExactlyOnceWith({ type: "light" })
    expect(plugin.perform).not.toHaveBeenCalled()

    triggerHaptic("light")

    expect(plugin.perform).toHaveBeenCalledExactlyOnceWith({ type: "light" })
  })

  it("gives feedback on Android, which needs no preparation", () => {
    window.platform = { type: PlatformType.ANDROID }

    prepareHaptic("selection")
    triggerHaptic("selection")

    expect(plugin.prepare).not.toHaveBeenCalled()
    expect(plugin.perform).toHaveBeenCalledExactlyOnceWith({
      type: "selection",
    })
  })

  it("does nothing outside the mobile apps", () => {
    window.platform = { type: PlatformType.WEB }

    prepareHaptic("light")
    triggerHaptic("light")

    expect(plugin.prepare).not.toHaveBeenCalled()
    expect(plugin.perform).not.toHaveBeenCalled()
  })

  it("stays quiet while turned off on this device", () => {
    expect(areHapticsEnabled()).toBe(true)

    setHapticsEnabled(false)
    prepareHaptic("light")
    triggerHaptic("light")

    expect(areHapticsEnabled()).toBe(false)
    expect(plugin.prepare).not.toHaveBeenCalled()
    expect(plugin.perform).not.toHaveBeenCalled()

    setHapticsEnabled(true)
    triggerHaptic("light")

    expect(plugin.perform).toHaveBeenCalledTimes(1)
  })

  it("starts off on Android phones that only have a plain motor", async () => {
    window.platform = { type: PlatformType.ANDROID }
    plugin.isSupported.mockResolvedValueOnce({ supported: false })
    await loadHapticsDefault()

    triggerHaptic("light")
    expect(areHapticsEnabled()).toBe(false)
    expect(plugin.perform).not.toHaveBeenCalled()

    setHapticsEnabled(true)
    triggerHaptic("light")
    expect(areHapticsEnabled()).toBe(true)
    expect(plugin.perform).toHaveBeenCalledTimes(1)

    localStorage.clear()
    plugin.isSupported.mockResolvedValueOnce({ supported: true })
    await loadHapticsDefault()
    expect(areHapticsEnabled()).toBe(true)
  })

  it("does not ask iPhones, which all have haptics", async () => {
    await loadHapticsDefault()

    expect(plugin.isSupported).not.toHaveBeenCalled()
    expect(areHapticsEnabled()).toBe(true)
  })

  it("merges feedback that comes too close to the previous one", () => {
    triggerHaptic("grab")
    triggerHaptic("tick")
    expect(plugin.perform).toHaveBeenCalledExactlyOnceWith({ type: "grab" })

    now += 100
    triggerHaptic("tick")
    expect(plugin.perform).toHaveBeenCalledTimes(2)

    now += 100
    triggerHaptic("grab", 150)
    expect(plugin.perform).toHaveBeenCalledTimes(2)

    now += 100
    triggerHaptic("grab", 150)
    expect(plugin.perform).toHaveBeenCalledTimes(3)
  })

  it("handles plugin failures without an unhandled rejection", async () => {
    const failure = new Error("Feedback unavailable")
    const logError = vi.spyOn(console, "error").mockImplementation(() => {})
    plugin.prepare.mockRejectedValueOnce(failure)
    plugin.perform.mockRejectedValueOnce(failure)

    prepareHaptic("light")
    triggerHaptic("light")
    await Promise.resolve()

    expect(logError).toHaveBeenCalledWith(
      "Failed to prepare haptic feedback:",
      failure,
    )
    expect(logError).toHaveBeenCalledWith(
      "Failed to trigger haptic feedback:",
      failure,
    )
  })
})
