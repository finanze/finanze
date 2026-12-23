import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { HapticsCard } from "@/components/settings/HapticsCard"
import { areHapticsEnabled } from "@/lib/capacitor/haptics"
import { I18nProvider } from "@/i18n"
import { PlatformType } from "@/types"

const plugin = vi.hoisted(() => ({
  prepare: vi.fn().mockResolvedValue(undefined),
  perform: vi.fn().mockResolvedValue(undefined),
}))

vi.mock("@/lib/capacitor/plugins", () => ({ HapticFeedback: plugin }))

beforeEach(() => {
  localStorage.clear()
  window.platform = { type: PlatformType.ANDROID }
})
afterEach(cleanup)

describe("HapticsCard", () => {
  it("turns haptics off and on again for this device", () => {
    render(
      <I18nProvider>
        <HapticsCard />
      </I18nProvider>,
    )
    const control = screen.getByRole("switch", { name: "Haptic feedback" })
    expect(control).toBeChecked()

    fireEvent.click(control)
    expect(control).not.toBeChecked()
    expect(areHapticsEnabled()).toBe(false)
    expect(plugin.perform).not.toHaveBeenCalled()

    fireEvent.click(control)
    expect(control).toBeChecked()
    expect(areHapticsEnabled()).toBe(true)
    expect(plugin.perform).toHaveBeenCalledExactlyOnceWith({ type: "toggleOn" })
  })
})
