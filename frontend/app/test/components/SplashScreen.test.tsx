import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({ hideSplashScreen: vi.fn() }))

vi.mock("@/lib/mobile", () => ({ hideSplashScreen: mocks.hideSplashScreen }))
vi.mock("@/lib/platform", () => ({
  isElectron: () => false,
  isNativeMobile: () => true,
}))
vi.mock("@capacitor/status-bar", () => ({
  StatusBar: { setStyle: vi.fn() },
  Style: { Light: "LIGHT", Dark: "DARK" },
}))
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: { common: {} } }) }))
vi.mock("@/context/ThemeContext", () => ({
  useTheme: () => ({ theme: "light" }),
}))
vi.mock("@/services/api", () => ({
  getApiServerInfo: vi.fn().mockResolvedValue({ isCustomServer: false }),
}))
vi.mock("@/services/configStorage", () => ({ hasConfig: () => false }))
vi.mock("@/hooks/useBackendStatus", () => ({
  useBackendStatus: () => ({ backendStatus: null }),
}))
vi.mock("@/components/ui/ThemeSelector", () => ({
  LoginQuickSettings: () => null,
}))
vi.mock("@/components/ui/AdvancedSettings", () => ({
  AdvancedSettings: () => null,
}))

import SplashScreen from "@/components/SplashScreen"

describe("SplashScreen", () => {
  beforeEach(() => mocks.hideSplashScreen.mockClear())
  afterEach(cleanup)

  it("keeps the native launch screen until its own logo is there", async () => {
    await act(async () => render(<SplashScreen />))
    expect(mocks.hideSplashScreen).not.toHaveBeenCalled()

    fireEvent.load(screen.getByAltText("Finanze Logo"))
    expect(mocks.hideSplashScreen).toHaveBeenCalledOnce()
  })

  it("does not leave the native launch screen up if the logo fails to load", async () => {
    await act(async () => render(<SplashScreen />))

    fireEvent.error(screen.getByAltText("Finanze Logo"))
    expect(mocks.hideSplashScreen).toHaveBeenCalledOnce()
  })
})
