import { FFStatus, type FeatureFlags } from "@/types"
import { getDeviceCountryCodes, getDeviceTimezone } from "@/lib/deviceCountry"
import { appConsole } from "@/lib/capacitor/appConsole"

export const RESTRICTED_COUNTRIES_FLAG = "RESTRICTED_COUNTRIES"

const RESTRICTED_COUNTRY_CODES = new Set(["GB", "IE"])

// Matched by IANA ID only: Lisbon, Canary, Madeira share London's offset and DST.
const RESTRICTED_TIMEZONES = new Set([
  "Europe/London",
  "Europe/Belfast",
  "Europe/Dublin",
  "GB",
  "GB-Eire",
  "Eire",
])

export function isRegionCheckEnabled(flags: FeatureFlags): boolean {
  return flags?.[RESTRICTED_COUNTRIES_FLAG] === FFStatus.ON
}

export function isRestrictedTimezone(timezone: string | null): boolean {
  return !!timezone && RESTRICTED_TIMEZONES.has(timezone)
}

export function isRestrictedCountry(countryCodes: string[]): boolean {
  return countryCodes.some(code => RESTRICTED_COUNTRY_CODES.has(code))
}

export function isRegionRestricted(
  flags: FeatureFlags,
  timezone: string | null,
  countryCodes: string[],
): boolean {
  return (
    isRegionCheckEnabled(flags) &&
    isRestrictedTimezone(timezone) &&
    isRestrictedCountry(countryCodes)
  )
}

export async function isDeviceInRestrictedRegion(
  flags: FeatureFlags,
): Promise<boolean> {
  if (!isRegionCheckEnabled(flags)) return false
  const timezone = getDeviceTimezone()
  let countryCodes: string[]
  try {
    countryCodes = await getDeviceCountryCodes()
  } catch (error) {
    appConsole.debug("[RegionRestriction] Failed to detect device country", {
      timezone,
      error,
    })
    return false
  }

  const restricted = isRegionRestricted(flags, timezone, countryCodes)
  appConsole.debug("[RegionRestriction] Detected device region", {
    countryCodes,
    timezone,
    restricted,
  })
  return restricted
}
