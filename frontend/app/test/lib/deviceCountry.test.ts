import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const device = vi.hoisted(() => ({
  native: false,
  electron: false,
  getCountryCodes: vi.fn(),
}))

vi.mock("@/lib/platform", () => ({
  isNativeMobile: () => device.native,
  isElectron: () => device.electron,
}))
vi.mock("@/lib/capacitor/plugins", () => ({
  DeviceCountry: { getCountryCodes: device.getCountryCodes },
}))

function mockLanguage(language: string) {
  vi.spyOn(navigator, "language", "get").mockReturnValue(language)
}

function mockTimezone(timeZone: string) {
  vi.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockReturnValue({
    timeZone,
  } as Intl.ResolvedDateTimeFormatOptions)
}

function mockDesktopRegion(region: string) {
  device.electron = true
  ;(window as any).ipcAPI = {
    getLocaleCountryCode: vi.fn().mockResolvedValue(region),
  }
}

async function detect() {
  vi.resetModules()
  const { detectCountry } = await import("@/lib/deviceCountry")
  return detectCountry()
}

beforeEach(() => {
  device.native = false
  device.electron = false
  mockTimezone("UTC")
  mockLanguage("en")
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  delete (window as { ipcAPI?: unknown }).ipcAPI
})

describe("detectCountry", () => {
  it.each([
    [{ network: "FR", sim: "ES", locale: "US" }, "Europe/Paris", "ES"],
    [{ network: "MX", sim: "AR", locale: "US" }, "Europe/Madrid", "AR"],
    [{ network: "FR", sim: null, locale: "US" }, "Europe/Lisbon", "PT"],
    [{ network: "FR", sim: null, locale: "MX" }, "UTC", "MX"],
    [{ network: "FR", sim: null, locale: null }, "UTC", "FR"],
    [{ region: "DE" }, "Atlantic/Canary", "DE"],
    [{ region: "US" }, "Europe/Rome", "IT"],
    [{ region: "US" }, "America/New_York", "US"],
  ])("reads %o in %s on mobile", async (codes, timezone, expected) => {
    vi.stubGlobal("__MOBILE__", true)
    device.native = true
    device.getCountryCodes.mockResolvedValue(codes)
    mockTimezone(timezone)

    expect(await detect()).toEqual({ code: expected, isFallback: false })
  })

  it.each([
    ["de", "Europe/Madrid", "DE"],
    ["us", "Europe/Madrid", "ES"],
    ["us", "America/New_York", "US"],
  ])("reads the %s region in %s on desktop", async (region, tz, expected) => {
    mockDesktopRegion(region)
    mockTimezone(tz)

    expect(await detect()).toEqual({ code: expected, isFallback: false })
  })

  it.each([
    ["en-US", "Europe/Madrid", "ES"],
    ["en-GB", "Europe/Amsterdam", "NL"],
    ["es-MX", "America/Mexico_City", "MX"],
  ])(
    "reads the %s language in %s on the web",
    async (language, tz, expected) => {
      mockLanguage(language)
      mockTimezone(tz)

      expect(await detect()).toEqual({ code: expected, isFallback: false })
    },
  )

  it.each(["es", "en-150", "en-ZZ", ""])(
    "falls back to Spain when nothing is known: %s",
    async language => {
      mockLanguage(language)

      expect(await detect()).toEqual({ code: "ES", isFallback: true })
    },
  )

  it("falls back to Spain when reading the device fails", async () => {
    vi.stubGlobal("__MOBILE__", true)
    device.native = true
    device.getCountryCodes.mockRejectedValue(new Error("unavailable"))
    vi.spyOn(console, "error").mockImplementation(() => {})

    expect(await detect()).toEqual({ code: "ES", isFallback: true })
  })
})
