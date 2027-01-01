import type { ExchangeRates } from "@/types"
import { ProductType, type EntitiesPosition } from "@/types/position"
import { GoalMetric, type Goal } from "@/types/goal"
import {
  getAssetDistribution,
  getCommodityPositions,
  getCryptoPositions,
  getFundAssetKey,
  getStockAndFundPositions,
  getStockAssetKey,
  tryConvertCurrency,
} from "@/utils/financialDataUtils"

export const GOAL_PRODUCT_TYPES: ReadonlySet<ProductType> = new Set([
  ProductType.ACCOUNT,
  ProductType.STOCK_ETF,
  ProductType.FUND,
  ProductType.CRYPTO,
  ProductType.COMMODITY,
  ProductType.DEPOSIT,
  ProductType.FACTORING,
  ProductType.REAL_ESTATE_CF,
  ProductType.ALTERNATIVE,
])

export const CONTRIBUTED_GOAL_PRODUCT_TYPES: ReadonlySet<ProductType> = new Set(
  [ProductType.STOCK_ETF, ProductType.FUND, ProductType.CRYPTO],
)

const DISTRIBUTION_TYPES: Partial<Record<ProductType, string>> = {
  [ProductType.ACCOUNT]: "CASH",
}

const DAY_MS = 86_400_000
const DAYS_PER_MONTH = 30.4375
const SUGGESTION_STEPS = [1, 1.5, 2, 2.5, 3, 4, 5, 7.5]
const EMPTY_SUGGESTIONS = [1000, 5000, 10000]

export const normalizeAssetKey = (assetKey?: string | null): string =>
  (assetKey ?? "").trim().toUpperCase()

export const goalScopeKey = (
  productType: string,
  assetKey?: string | null,
): string => `${productType}:${normalizeAssetKey(assetKey)}`

export interface GoalAssetValue {
  value: number
  name: string
}

export interface GoalValues {
  category: (productType: ProductType) => number
  asset: (productType: ProductType, assetKey: string) => GoalAssetValue | null
}

const addAsset = (
  assets: Map<string, GoalAssetValue>,
  key: string,
  name: string,
  value: number,
) => {
  const normalized = normalizeAssetKey(key)
  if (!normalized) return
  const existing = assets.get(normalized)
  if (existing) {
    existing.value += value
  } else {
    assets.set(normalized, { value, name })
  }
}

export function createGoalValues(
  positionsData: EntitiesPosition | null,
  locale: string,
  baseCurrency: string,
  exchangeRates: ExchangeRates | null,
  commodityWeightUnit: string,
): GoalValues {
  let categories: Map<string, number> | null = null
  let stocksAndFunds: ReturnType<typeof getStockAndFundPositions> | null = null
  const assetsByType = new Map<ProductType, Map<string, GoalAssetValue>>()

  const loadAssets = (productType: ProductType) => {
    const assets = new Map<string, GoalAssetValue>()
    if (
      productType === ProductType.FUND ||
      productType === ProductType.STOCK_ETF
    ) {
      stocksAndFunds ??= getStockAndFundPositions(
        positionsData,
        locale,
        baseCurrency,
        exchangeRates,
      )
      const isFund = productType === ProductType.FUND
      stocksAndFunds
        .filter(position => position.type === productType)
        .forEach(position =>
          addAsset(
            assets,
            isFund ? getFundAssetKey(position) : getStockAssetKey(position),
            position.name,
            position.value || 0,
          ),
        )
    } else if (productType === ProductType.CRYPTO) {
      getCryptoPositions(
        positionsData,
        locale,
        baseCurrency,
        exchangeRates ?? {},
      ).forEach(position =>
        addAsset(
          assets,
          position.symbol,
          position.name || position.symbol,
          position.value || 0,
        ),
      )
    } else if (productType === ProductType.COMMODITY) {
      getCommodityPositions(
        positionsData,
        locale,
        baseCurrency,
        exchangeRates ?? {},
        { general: { defaultCommodityWeightUnit: commodityWeightUnit } },
      ).forEach(position =>
        addAsset(assets, position.type, position.name, position.value || 0),
      )
    }
    return assets
  }

  return {
    category(productType) {
      // Derivatives stay out, as in the totals of each asset page
      categories ??= new Map(
        getAssetDistribution(
          positionsData,
          baseCurrency,
          exchangeRates ?? {},
          undefined,
          undefined,
          false,
        ).map(item => [item.type, item.value]),
      )
      return categories.get(DISTRIBUTION_TYPES[productType] ?? productType) ?? 0
    },
    asset(productType, assetKey) {
      let assets = assetsByType.get(productType)
      if (!assets) {
        assets = loadAssets(productType)
        assetsByType.set(productType, assets)
      }
      return assets.get(normalizeAssetKey(assetKey)) ?? null
    },
  }
}

const toGoalCurrency = (
  amount: number,
  baseCurrency: string,
  goalCurrency: string,
  exchangeRates: ExchangeRates | null,
): number | null => {
  const direct = tryConvertCurrency(
    amount,
    baseCurrency,
    goalCurrency,
    exchangeRates,
  )
  if (direct !== null) return direct
  const inverse = exchangeRates?.[baseCurrency]?.[goalCurrency]
  return inverse && Number.isFinite(inverse) ? amount * inverse : null
}

export interface GoalProgress {
  goal: Goal
  current: number | null
  ratio: number | null
  remaining: number | null
  reached: boolean
  held: boolean
  daysLeft: number | null
  monthlyNeeded: number | null
  overdue: boolean
}

export const parseDay = (value: string): Date => {
  const [year, month, day] = value.slice(0, 10).split("-").map(Number)
  return new Date(year, month - 1, day)
}

const startOfDay = (value: Date): Date =>
  new Date(value.getFullYear(), value.getMonth(), value.getDate())

export function computeGoalProgress(
  goal: Goal,
  values: GoalValues,
  baseCurrency: string,
  exchangeRates: ExchangeRates | null,
  today: Date = new Date(),
): GoalProgress {
  const asset = goal.asset_key
    ? values.asset(goal.product_type, goal.asset_key)
    : null
  const held = goal.asset_key ? asset !== null : true

  let current: number | null
  if (goal.metric === GoalMetric.CONTRIBUTED) {
    current = goal.contributed
  } else {
    const baseValue = goal.asset_key
      ? (asset?.value ?? 0)
      : values.category(goal.product_type)
    current = toGoalCurrency(
      baseValue,
      baseCurrency,
      goal.currency,
      exchangeRates,
    )
  }

  const target = goal.target_amount
  const ratio =
    current !== null && target > 0 ? Math.max(current / target, 0) : null
  const reached = ratio !== null && ratio >= 1
  const remaining = current !== null ? Math.max(target - current, 0) : null

  let daysLeft: number | null = null
  if (goal.target_date) {
    daysLeft = Math.round(
      (parseDay(goal.target_date).getTime() - startOfDay(today).getTime()) /
        DAY_MS,
    )
  }
  const overdue = daysLeft !== null && daysLeft < 0 && !reached
  const monthlyNeeded =
    remaining !== null &&
    remaining > 0 &&
    daysLeft !== null &&
    daysLeft >= DAYS_PER_MONTH
      ? remaining / (daysLeft / DAYS_PER_MONTH)
      : null

  return {
    goal,
    current,
    ratio,
    remaining,
    reached,
    held,
    daysLeft,
    monthlyNeeded,
    overdue,
  }
}

export function suggestGoalAmounts(current: number, count = 3): number[] {
  if (!Number.isFinite(current) || current <= 0) {
    return EMPTY_SUGGESTIONS.slice(0, count)
  }
  const floor = current * 1.05
  // Smaller holdings would get milestones of a few cents or units
  if (floor < 10) return EMPTY_SUGGESTIONS.slice(0, count)
  const suggestions: number[] = []
  let magnitude = 10 ** Math.floor(Math.log10(floor))
  while (suggestions.length < count) {
    for (const step of SUGGESTION_STEPS) {
      const candidate = step * magnitude
      if (candidate > floor && suggestions.length < count) {
        suggestions.push(candidate)
      }
    }
    magnitude *= 10
  }
  return suggestions
}

// Touch screens get a slider in place of the suggestions, reaching well past the last one
export function goalAmountSliderRange(suggestions: number[]) {
  const max = suggestions[suggestions.length - 1] * 4
  const step = 10 ** Math.max(Math.floor(Math.log10(max)) - 2, 0)
  return { min: step, max, step }
}

export const monthsFromDays = (days: number): number =>
  Math.max(Math.round(days / DAYS_PER_MONTH), 1)

// Whole percent reached, immune to ratios like 0.29 landing a hair under 29
export const percentFromRatio = (ratio: number): number =>
  Math.floor(ratio * 100 + 1e-9)
