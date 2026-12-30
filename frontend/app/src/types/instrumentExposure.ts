export type ExposureDimension = "REGION" | "SECTOR"

export const REGIONS = [
  "UNITED_STATES",
  "EUROZONE",
  "JAPAN",
  "REST_OF_EUROPE",
  "UNITED_KINGDOM",
  "EMERGING_ASIA",
  "CANADA",
  "DEVELOPED_ASIA",
  "AUSTRALASIA",
  "LATIN_AMERICA",
  "MIDDLE_EAST",
  "EMERGING_EUROPE",
  "AFRICA",
] as const

export const SECTORS = [
  "TECHNOLOGY",
  "FINANCIAL_SERVICES",
  "INDUSTRIALS",
  "CONSUMER_CYCLICAL",
  "HEALTHCARE",
  "COMMUNICATION_SERVICES",
  "CONSUMER_DEFENSIVE",
  "ENERGY",
  "BASIC_MATERIALS",
  "UTILITIES",
  "REAL_ESTATE",
] as const

/** What is not in shares has no region or sector, and counts apart. */
export const OTHER_ASSETS = [
  "FIXED_INCOME",
  "CASH",
  "COMMODITY",
  "CRYPTO",
  "OTHER",
] as const

export const UNKNOWN_EXPOSURE = "UNKNOWN"

export type ExposureCode =
  | (typeof REGIONS)[number]
  | (typeof SECTORS)[number]
  | (typeof OTHER_ASSETS)[number]
  | typeof UNKNOWN_EXPOSURE

/** Percentages by code. What is missing to 100 is not known. */
export type ExposureWeights = Partial<Record<ExposureCode, number>>

export type ExposureSource =
  | "MANUAL"
  | "ENTITY"
  | "FINANCE_DATABASE"
  | "YAHOO"
  | "FINECT"
  | "FINANCIAL_TIMES"
  | "EXTRAETF"
  | "JUSTETF"

export interface InstrumentExposure {
  dimension: ExposureDimension
  weights: ExposureWeights
  source: ExposureSource
  updated_at: string
}

export type InstrumentKind =
  "STOCK" | "ETF" | "MUTUAL_FUND" | "PENSION_FUND" | "PRIVATE_EQUITY"

export interface ExposureHolding {
  key: string
  kind: InstrumentKind
  name: string
  value: number
  /** Its ISIN or the number of a pension plan. */
  code: string | null
  ticker: string | null
  issuer: string | null
  region: InstrumentExposure | null
  sector: InstrumentExposure | null
}

export interface PortfolioExposure {
  currency: string
  total: number
  holdings: ExposureHolding[]
}

export interface SetInstrumentExposureRequest {
  key: string
  dimension: ExposureDimension
  /** Null to go back to what was found. */
  weights: ExposureWeights | null
}

export interface InstrumentProfilesUpdate {
  registered: number
  updated: number
  /** The ones that may have more to tell, as a source failed. */
  unanswered: number
}
