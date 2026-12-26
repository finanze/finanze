import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({
  platform: "android",
  hide: vi.fn(),
}))

vi.mock("@capacitor/core", () => ({
  Capacitor: {
    isNativePlatform: () => true,
    getPlatform: () => mocks.platform,
  },
}))
vi.mock("@capacitor/splash-screen", () => ({
  SplashScreen: { hide: mocks.hide },
}))
vi.mock("@capacitor/device", () => ({ Device: {} }))
vi.mock("@/lib/capacitor/plugins", () => ({}))

import { hideSplashScreen } from "@/lib/capacitor/init"

describe("hideSplashScreen", () => {
  let frames: FrameRequestCallback[]

  beforeEach(() => {
    mocks.hide.mockClear()
    frames = []
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) =>
      frames.push(callback),
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it("hides at once on Android, where the page is not drawn until then", () => {
    mocks.platform = "android"
    hideSplashScreen()

    expect(mocks.hide).toHaveBeenCalledExactlyOnceWith({ fadeOutDuration: 0 })
  })

  it("lets the page draw first on iOS", () => {
    mocks.platform = "ios"
    hideSplashScreen()
    frames.shift()!(0)
    expect(mocks.hide).not.toHaveBeenCalled()

    frames.shift()!(16)
    expect(mocks.hide).toHaveBeenCalledExactlyOnceWith({ fadeOutDuration: 0 })
  })
})
