import {
  ALL_COUNTRIES,
  FALLBACK_COUNTRY,
  TIMEZONE_COUNTRIES,
} from "@/constants/countries"
import { isElectron, isNativeMobile } from "@/lib/platform"

interface DeviceCountrySources {
  sim?: string | null
  region?: string | null
  locale?: string | null
  network?: string | null
}

export interface DetectedCountry {
  code: string
  isFallback: boolean
}

let sourcesPromise: Promise<DeviceCountrySources> | null = null

function normalizeCountryCode(code: unknown): string | null {
  if (typeof code !== "string") return null
  const value = code.trim().toUpperCase()
  return /^[A-Z]{2}$/.test(value) ? value : null
}

function compactCodes(codes: unknown[]): string[] {
  return codes
    .map(normalizeCountryCode)
    .filter((code): code is string => code !== null)
}

export function getDeviceTimezone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null
  } catch {
    return null
  }
}

function readLanguageCountry(): string | undefined {
  if (typeof navigator === "undefined" || !navigator.language) return undefined
  try {
    return new Intl.Locale(navigator.language).region
  } catch {
    return navigator.language.split(/[-_]/)[1]
  }
}

async function readPlatformSources(): Promise<DeviceCountrySources> {
  try {
    if (__MOBILE__ && isNativeMobile()) {
      const { DeviceCountry } = await import("@/lib/capacitor/plugins")
      return await DeviceCountry.getCountryCodes()
    }
    if (isElectron()) {
      return { region: await window.ipcAPI?.getLocaleCountryCode?.() }
    }
  } catch (error) {
    console.error("Failed to read device country:", error)
  }
  return {}
}

function getDeviceCountrySources(): Promise<DeviceCountrySources> {
  if (!sourcesPromise) sourcesPromise = readPlatformSources()
  return sourcesPromise
}

export async function getDeviceCountryCodes(): Promise<string[]> {
  const { network, sim, locale, region } = await getDeviceCountrySources()
  const codes = compactCodes([network, sim, locale, region])
  return codes.length > 0 ? codes : compactCodes([readLanguageCountry()])
}

export async function detectCountry(): Promise<DetectedCountry> {
  const sources = await getDeviceCountrySources()
  const pick = (code: unknown) =>
    compactCodes([code]).find(value => ALL_COUNTRIES.includes(value))

  const sim = pick(sources.sim)
  const region = pick(sources.region)
  const timezoneCountry = TIMEZONE_COUNTRIES[getDeviceTimezone() ?? ""]
  const isEuropeanRegion =
    !!region && Object.values(TIMEZONE_COUNTRIES).includes(region)

  // Devices are often set up in US English, so a European time zone is trusted
  // over a non-European region or language. The network changes when travelling.
  const code =
    sim ??
    (isEuropeanRegion ? region : undefined) ??
    timezoneCountry ??
    region ??
    pick(sources.locale) ??
    pick(readLanguageCountry()) ??
    pick(sources.network)

  return { code: code ?? FALLBACK_COUNTRY, isFallback: !code }
}
