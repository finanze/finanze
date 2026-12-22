// Country codes supported by financial institutions integrations.
export const AVAILABLE_COUNTRIES = [
  "AT", // Austria
  "BE", // Belgium
  "BG", // Bulgaria
  "CY", // Cyprus
  "CZ", // Czech Republic
  "DE", // Germany
  "DK", // Denmark
  "EE", // Estonia
  "ES", // Spain
  "FI", // Finland
  "FR", // France
  "GB", // United Kingdom
  "GR", // Greece
  "HR", // Croatia
  "HU", // Hungary
  "IE", // Ireland
  "IS", // Iceland
  "IT", // Italy
  "LI", // Liechtenstein
  "LT", // Lithuania
  "LU", // Luxembourg
  "LV", // Latvia
  "MT", // Malta
  "NL", // Netherlands
  "NO", // Norway
  "PL", // Poland
  "PT", // Portugal
  "RO", // Romania
  "SE", // Sweden
  "SI", // Slovenia
  "SK", // Slovakia
  "XX", // Other
] as const

export const OTHER_COUNTRY_CODE = "XX" as const

export type AvailableCountry = (typeof AVAILABLE_COUNTRIES)[number]

export const COUNTRY_FLAGS: Record<AvailableCountry, string> = {
  AT: "🇦🇹",
  BE: "🇧🇪",
  BG: "🇧🇬",
  CY: "🇨🇾",
  CZ: "🇨🇿",
  DE: "🇩🇪",
  DK: "🇩🇰",
  EE: "🇪🇪",
  ES: "🇪🇸",
  FI: "🇫🇮",
  FR: "🇫🇷",
  GB: "🇬🇧",
  GR: "🇬🇷",
  HR: "🇭🇷",
  HU: "🇭🇺",
  IE: "🇮🇪",
  IS: "🇮🇸",
  IT: "🇮🇹",
  LI: "🇱🇮",
  LT: "🇱🇹",
  LU: "🇱🇺",
  LV: "🇱🇻",
  MT: "🇲🇹",
  NL: "🇳🇱",
  NO: "🇳🇴",
  PL: "🇵🇱",
  PT: "🇵🇹",
  RO: "🇷🇴",
  SE: "🇸🇪",
  SI: "🇸🇮",
  SK: "🇸🇰",
  XX: "🌐", // Other
}

export const getCountryFlag = (code: string): string => {
  return COUNTRY_FLAGS[(code as AvailableCountry) || OTHER_COUNTRY_CODE] || "🌐"
}

export interface CountryOption {
  code: AvailableCountry
  flag: string
}

export const COUNTRY_OPTIONS: CountryOption[] = AVAILABLE_COUNTRIES.map(c => ({
  code: c,
  flag: COUNTRY_FLAGS[c],
}))

export const buildCountrySelectOptions = <T extends string | number = string>(
  resolveLabel: (code: AvailableCountry) => string,
  valueMapper?: (code: AvailableCountry) => T,
) => {
  return AVAILABLE_COUNTRIES.map(code => ({
    code,
    value: (valueMapper ? valueMapper(code) : code) as T,
    label: resolveLabel(code),
    flag: COUNTRY_FLAGS[code],
  }))
}

// ISO 3166-1 countries and territories with permanent population, plus Kosovo.
export const ALL_COUNTRIES: readonly string[] = `
  AD AE AF AG AI AL AM AO AR AS AT AU AW AX AZ BA
  BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT
  BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR
  CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH
  ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH
  GI GL GM GN GP GQ GR GT GU GW GY HK HN HR HT HU
  ID IE IL IM IN IQ IR IS IT JE JM JO JP KE KG KH
  KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT
  LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP
  MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI
  NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN
  PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE
  SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ
  TC TD TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA
  UG US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT
  ZA ZM ZW
`
  .trim()
  .split(/\s+/)

export const EU_COUNTRIES: readonly string[] =
  "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split(
    " ",
  )

export const FALLBACK_COUNTRY = "ES"

// European Union and close neighbours.
export const TIMEZONE_COUNTRIES: Record<string, string> = {
  "Africa/Ceuta": "ES",
  "Asia/Famagusta": "CY",
  "Asia/Nicosia": "CY",
  "Atlantic/Azores": "PT",
  "Atlantic/Canary": "ES",
  "Atlantic/Madeira": "PT",
  "Atlantic/Reykjavik": "IS",
  "Europe/Amsterdam": "NL",
  "Europe/Andorra": "AD",
  "Europe/Athens": "GR",
  "Europe/Berlin": "DE",
  "Europe/Bratislava": "SK",
  "Europe/Brussels": "BE",
  "Europe/Bucharest": "RO",
  "Europe/Budapest": "HU",
  "Europe/Busingen": "DE",
  "Europe/Copenhagen": "DK",
  "Europe/Dublin": "IE",
  "Europe/Helsinki": "FI",
  "Europe/Lisbon": "PT",
  "Europe/Ljubljana": "SI",
  "Europe/London": "GB",
  "Europe/Luxembourg": "LU",
  "Europe/Madrid": "ES",
  "Europe/Malta": "MT",
  "Europe/Oslo": "NO",
  "Europe/Paris": "FR",
  "Europe/Prague": "CZ",
  "Europe/Riga": "LV",
  "Europe/Rome": "IT",
  "Europe/Sofia": "BG",
  "Europe/Stockholm": "SE",
  "Europe/Tallinn": "EE",
  "Europe/Vaduz": "LI",
  "Europe/Vienna": "AT",
  "Europe/Vilnius": "LT",
  "Europe/Warsaw": "PL",
  "Europe/Zagreb": "HR",
  "Europe/Zurich": "CH",
}

export const isBankCountry = (code: string): code is AvailableCountry =>
  code !== OTHER_COUNTRY_CODE &&
  (AVAILABLE_COUNTRIES as readonly string[]).includes(code)
