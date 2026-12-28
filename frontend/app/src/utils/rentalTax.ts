import type { RentalTax, RentalTaxLosses } from "@/types/rental"

type TaxRules = Omit<RentalTax, "country" | "regime">

export interface RentalTaxSettings {
  tax: RentalTax
  /** The one of the regime, or the marginal one of the user. */
  rate: number | null
}

const EVERYTHING_DEDUCTED: TaxRules = {
  deduct_costs: true,
  deduct_interests: true,
  deduct_amortizations: true,
  deduct_while_vacant: true,
  building_amortization_rate: null,
  building_share: null,
  reduction_rate: 0,
  reduction_base: "PROFIT",
  surcharge_rate: 0,
  losses: "NOT_COMPENSATED",
}

const NOTHING_DEDUCTED: TaxRules = {
  ...EVERYTHING_DEDUCTED,
  deduct_costs: false,
  deduct_interests: false,
  deduct_amortizations: false,
}

// what the buildings of the whole country are of their cadastral value
const SPAIN_BUILDING_SHARE = 0.5

const SPAIN: TaxRules = {
  ...EVERYTHING_DEDUCTED,
  deduct_while_vacant: false,
  building_amortization_rate: 0.03,
  building_share: SPAIN_BUILDING_SHARE,
  losses: "COMPENSATED_EXCEPT_INTERESTS",
}

const PORTUGAL: TaxRules = { ...NOTHING_DEDUCTED, deduct_costs: true }

const FRANCE_EMPTY_SURCHARGE = 0.172
const FRANCE_FURNISHED_SURCHARGE = 0.186

export type RentalRegimeId =
  | "home"
  | "homeBelowIndex"
  | "homeOld"
  | "noReduction"
  | "navarreHome"
  | "basqueHome"
  | "leaseShort"
  | "leaseMedium"
  | "leaseLong"
  | "flatRate"
  | "flatRateAgreed"
  | "ordinary"
  | "emptyMicro"
  | "emptyReal"
  | "furnishedMicro"
  | "furnishedReal"
  | "general"

export interface RentalRegime {
  id: RentalRegimeId
  /** Without it, the marginal one of the user. */
  rate?: number
  rules: TaxRules
}

/**
 * What is usual in each country, first the default one. Checked on 2026-12-28.
 * The share of the building is only a starting point.
 */
const REGIMES: Record<string, RentalRegime[]> = {
  ES: [
    { id: "home", rules: { ...SPAIN, reduction_rate: 0.5 } },
    { id: "homeBelowIndex", rules: { ...SPAIN, reduction_rate: 1 } },
    { id: "homeOld", rules: { ...SPAIN, reduction_rate: 0.6 } },
    { id: "noReduction", rules: SPAIN },
    {
      id: "navarreHome",
      rules: {
        ...SPAIN,
        building_share: 0.75,
        reduction_rate: 0.5,
        losses: "NOT_COMPENSATED",
      },
    },
    {
      id: "basqueHome",
      rate: 0.19,
      rules: {
        ...NOTHING_DEDUCTED,
        deduct_while_vacant: false,
        deduct_interests: true,
        reduction_rate: 0.3,
        reduction_base: "INCOME",
      },
    },
  ],
  PT: [
    { id: "leaseShort", rate: 0.25, rules: PORTUGAL },
    { id: "leaseMedium", rate: 0.15, rules: PORTUGAL },
    { id: "leaseLong", rate: 0.1, rules: PORTUGAL },
  ],
  IT: [
    { id: "flatRate", rate: 0.21, rules: NOTHING_DEDUCTED },
    { id: "flatRateAgreed", rate: 0.1, rules: NOTHING_DEDUCTED },
    {
      id: "ordinary",
      rules: {
        ...NOTHING_DEDUCTED,
        reduction_rate: 0.05,
        reduction_base: "INCOME",
      },
    },
  ],
  FR: [
    {
      id: "emptyMicro",
      rules: {
        ...NOTHING_DEDUCTED,
        reduction_rate: 0.3,
        reduction_base: "INCOME",
        surcharge_rate: FRANCE_EMPTY_SURCHARGE,
      },
    },
    {
      id: "emptyReal",
      rules: {
        ...EVERYTHING_DEDUCTED,
        deduct_amortizations: false,
        surcharge_rate: FRANCE_EMPTY_SURCHARGE,
        losses: "COMPENSATED_EXCEPT_INTERESTS",
      },
    },
    {
      id: "furnishedMicro",
      rules: {
        ...NOTHING_DEDUCTED,
        reduction_rate: 0.5,
        reduction_base: "INCOME",
        surcharge_rate: FRANCE_FURNISHED_SURCHARGE,
      },
    },
    {
      id: "furnishedReal",
      rules: {
        ...EVERYTHING_DEDUCTED,
        building_amortization_rate: 0.02,
        building_share: 0.8,
        surcharge_rate: FRANCE_FURNISHED_SURCHARGE,
      },
    },
  ],
  DE: [
    {
      id: "general",
      rules: {
        ...EVERYTHING_DEDUCTED,
        building_amortization_rate: 0.02,
        building_share: 0.75,
        losses: "COMPENSATED",
      },
    },
  ],
  AT: [
    {
      id: "general",
      rules: {
        ...EVERYTHING_DEDUCTED,
        building_amortization_rate: 0.015,
        building_share: 0.6,
        losses: "COMPENSATED",
      },
    },
  ],
  LU: [
    {
      id: "general",
      rules: {
        ...EVERYTHING_DEDUCTED,
        building_amortization_rate: 0.02,
        building_share: 0.8,
        surcharge_rate: 0.014,
        losses: "COMPENSATED",
      },
    },
  ],
  IE: [
    {
      id: "general",
      rules: { ...EVERYTHING_DEDUCTED, deduct_amortizations: false },
    },
  ],
}

export const regimesOf = (country: string | null): RentalRegime[] =>
  (country && REGIMES[country]) || []

export const findRegime = ({ country, regime }: RentalTax) =>
  regimesOf(country).find(({ id }) => id === regime)

/** How the losses of the country are treated when they are. */
export const usualLosses = (country: string | null): RentalTaxLosses =>
  regimesOf(country).find(({ rules }) => rules.losses !== "NOT_COMPENSATED")
    ?.rules.losses ?? "COMPENSATED"

/** The way taxes were worked out before they could be set. */
export const customTax = (country: string | null): RentalTax => ({
  ...EVERYTHING_DEDUCTED,
  country,
  regime: null,
})

interface AmortizedProperty {
  /** Its own amortizations have the building, which would count twice. */
  hasBuildingAmortized: boolean
}

/** What was typed without the one of the taxes has to include the building. */
export const isBuildingAmortized = (stored: StoredTax | null | undefined) =>
  Boolean(
    stored?.amortizations.length && !stored.tax?.building_amortization_rate,
  )

export function applyRegime(
  { tax: previous, rate }: RentalTaxSettings,
  country: string | null,
  { id, rate: fixedRate, rules }: RentalRegime,
  { hasBuildingAmortized }: AmortizedProperty,
): RentalTaxSettings {
  const wasFixed = findRegime(previous)?.rate !== undefined
  return {
    tax: {
      ...rules,
      building_amortization_rate: hasBuildingAmortized
        ? null
        : rules.building_amortization_rate,
      country,
      regime: id,
    },
    rate: fixedRate ?? (wasFixed ? null : rate),
  }
}

export function applyCountry(
  settings: RentalTaxSettings,
  country: string | null,
  property: AmortizedProperty,
): RentalTaxSettings {
  const [usual] = regimesOf(country)
  if (usual) return applyRegime(settings, country, usual, property)
  const wasFixed = findRegime(settings.tax)?.rate !== undefined
  return { tax: customTax(country), rate: wasFixed ? null : settings.rate }
}

export function defaultTaxSettings(
  country: string | null,
  rate: number | null,
  property: AmortizedProperty = { hasBuildingAmortized: false },
): RentalTaxSettings {
  const settings = applyCountry(
    { tax: customTax(country), rate },
    country,
    property,
  )
  return { ...settings, rate: rate ?? settings.rate }
}

export interface StoredTax {
  tax?: RentalTax | null
  marginal_tax_rate?: number | null
  amortizations: { amount: number }[]
}

/**
 * A property saved before its taxes could be set, but with a tax rate, keeps
 * being worked out in the same way. The rest start like others in the country.
 */
export function settleTax(
  stored: StoredTax | null | undefined,
  country: string | null,
  property: AmortizedProperty & { isSaved: boolean },
): RentalTaxSettings {
  const rate = stored?.marginal_tax_rate ?? null
  if (stored?.tax) return { tax: stored.tax, rate }
  if (property.isSaved && rate) return { tax: customTax(country), rate }
  return defaultTaxSettings(country, rate, property)
}
