import {
  EntitiesPosition,
  ProductType,
  COMMODITY_SYMBOLS,
  CommodityType,
  WEIGHT_CONVERSIONS,
  WeightUnit,
  CryptoCurrencyWallet,
  CryptoCurrencyPosition,
  CryptoCurrencyType,
  CryptoPositionType,
  DerivativeDetail,
  DerivativePositions,
  MarketForecastDetail,
  MarketForecastPositions,
  Credits,
  Loan,
  Card,
  CardType,
  AlternativeDetail,
  AlternativeInvestments,
} from "@/types/position"
import { TransactionsResult, TxType } from "@/types/transactions"
import {
  formatCurrency,
  formatDate,
  formatGainLoss,
  formatNumber,
} from "@/lib/formatters"
import {
  ExchangeRates,
  PendingFlow,
  FlowStatus,
  RealEstate,
  RealEstateEquityForecast,
  RealEstateFlowSubtype,
  LoanPayload,
} from "@/types"

const CURRENCY_ALIAS_MAP: Record<string, string> = {
  BNFCR: "USD",
  PUSD: "USD",
}

const normalizeCurrencyAlias = (
  currency: string | null | undefined,
): string | null => {
  if (!currency) {
    return null
  }

  return CURRENCY_ALIAS_MAP[currency.toUpperCase()] || currency
}

const getExchangeRateEntry = (
  exchangeRates: ExchangeRates | null | undefined,
  targetCurrency: string,
  key: string | null | undefined,
): number | null => {
  if (!exchangeRates || !targetCurrency || !key) {
    return null
  }

  const normalizedTarget = normalizeCurrencyAlias(targetCurrency)?.toUpperCase()
  if (!normalizedTarget) {
    return null
  }

  const normalizedKey = normalizeCurrencyAlias(key)
  if (!normalizedKey) {
    return null
  }

  const targetCandidates = [
    exchangeRates[targetCurrency],
    exchangeRates[normalizedTarget],
  ]

  const variants = [
    normalizedKey,
    normalizedKey.toUpperCase(),
    normalizedKey.toLowerCase(),
  ]

  for (const candidate of targetCandidates) {
    if (!candidate) {
      continue
    }
    for (const variant of variants) {
      const value = candidate[variant]
      if (value != null) {
        return value
      }
    }
  }

  return null
}

export const tryConvertCurrency = (
  amount: number,
  fromCurrency: string,
  targetCurrency: string,
  exchangeRates: ExchangeRates | null | undefined,
): number | null => {
  if (!Number.isFinite(amount)) {
    return null
  }

  if (amount === 0) {
    return 0
  }

  const normalizedFromCurrency = normalizeCurrencyAlias(fromCurrency)
  const normalizedTargetCurrency = normalizeCurrencyAlias(targetCurrency)

  if (
    normalizedFromCurrency &&
    normalizedTargetCurrency &&
    normalizedFromCurrency.toUpperCase() ===
      normalizedTargetCurrency.toUpperCase()
  ) {
    return amount
  }

  if (!exchangeRates) {
    return null
  }

  const rate = getExchangeRateEntry(
    exchangeRates,
    normalizedTargetCurrency || targetCurrency,
    normalizedFromCurrency || fromCurrency,
  )

  if (rate != null && rate !== 0 && Number.isFinite(rate)) {
    return amount / rate
  }

  return null
}

export interface CurrencyDisplayValue {
  value: number
  currency: string
}

export const getCurrencyDisplayValue = (
  amount: number,
  fromCurrency: string | null | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates | null | undefined,
): CurrencyDisplayValue | null => {
  const normalizedFromCurrency = fromCurrency?.trim()
  if (!normalizedFromCurrency || !Number.isFinite(amount)) {
    return null
  }

  const converted = tryConvertCurrency(
    amount,
    normalizedFromCurrency,
    targetCurrency,
    exchangeRates,
  )
  if (converted != null) {
    return { value: converted, currency: targetCurrency }
  }

  return { value: amount, currency: normalizedFromCurrency }
}

export const convertCurrency = (
  amount: number,
  fromCurrency: string,
  targetCurrency: string,
  exchangeRates: ExchangeRates | null,
): number => {
  const converted = tryConvertCurrency(
    amount,
    fromCurrency,
    targetCurrency,
    exchangeRates,
  )
  if (converted != null) {
    return converted
  }

  if (!exchangeRates) {
    console.warn(
      `Exchange rates not available when converting ${fromCurrency} -> ${targetCurrency}`,
    )
    return 0
  }

  console.warn(
    `No exchange rate found for ${fromCurrency} -> ${targetCurrency}`,
  )
  return 0
}

const getAlternatives = (entityPosition: any): AlternativeDetail[] =>
  (
    entityPosition.products?.[ProductType.ALTERNATIVE] as
      AlternativeInvestments | undefined
  )?.entries ?? []

const sumAlternatives = (
  entityPosition: any,
  field: "market_value" | "pending_amount",
  targetCurrency: string | undefined,
  exchangeRates: ExchangeRates | null | undefined,
): number | null => {
  const entries = getAlternatives(entityPosition)
  if (entries.length === 0) return null
  return entries.reduce((sum, alternative) => {
    const amount = alternative[field] || 0
    return (
      sum +
      (targetCurrency && exchangeRates
        ? convertCurrency(
            amount,
            alternative.currency,
            targetCurrency,
            exchangeRates,
          )
        : amount)
    )
  }, 0)
}

export const getCryptoRateKey = (
  asset: Pick<CryptoCurrencyPosition, "type" | "symbol" | "contract_address">,
): string | null => {
  if (asset.type === CryptoCurrencyType.TOKEN && asset.contract_address) {
    return asset.contract_address.toLowerCase()
  }
  return asset.symbol ? asset.symbol.toUpperCase() : null
}

/**
 * Discriminator for how a crypto position should be grouped in the UI:
 * - "defi": the position carries a non-HOLDING role (SUPPLIED/BORROWED/STAKED/LP/REWARD)
 *   or a protocol, i.e. it isn't a plain wallet balance.
 * - "token" / "native": falls back to the pre-existing wallet-balance classification
 *   (contract address / TOKEN type vs. a chain's native coin).
 */
export type CryptoPositionKind = "native" | "token" | "defi"

export const classifyCryptoPositionKind = (
  asset: Pick<
    CryptoCurrencyPosition,
    "type" | "contract_address" | "position_type" | "protocol"
  >,
): CryptoPositionKind => {
  const isDefiPosition =
    (asset.position_type != null &&
      asset.position_type !== CryptoPositionType.HOLDING) ||
    Boolean(asset.protocol)

  if (isDefiPosition) {
    return "defi"
  }

  const isToken =
    (asset.type ?? CryptoCurrencyType.NATIVE) === CryptoCurrencyType.TOKEN ||
    Boolean(asset.contract_address)

  return isToken ? "token" : "native"
}

export const calculateCryptoValue = (
  amount: number,
  symbol: string,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!amount || amount <= 0) {
    return 0
  }

  const rate = getExchangeRateEntry(exchangeRates, targetCurrency, symbol)

  if (rate && rate !== 0) {
    return amount / rate
  }

  console.debug(
    `No exchange rate found for cryptocurrency ${symbol} -> ${targetCurrency}`,
  )
  return 0
}

type WalletWithAssets = { assets?: CryptoCurrencyPosition[] | null }

type WalletAssetOptions = {
  hideUnknownTokens?: boolean
}

export const getWalletAssets = (
  wallet: WalletWithAssets | CryptoCurrencyWallet | null | undefined,
  options?: WalletAssetOptions,
): CryptoCurrencyPosition[] => {
  if (!wallet || !Array.isArray(wallet.assets)) {
    return []
  }

  const hideUnknownTokens = options?.hideUnknownTokens ?? true

  return wallet.assets.filter((asset): asset is CryptoCurrencyPosition => {
    if (!asset) {
      return false
    }

    return hideUnknownTokens
      ? Boolean(asset.crypto_asset) || asset.market_value != null
      : true
  })
}

const hasExchangeRateForCurrency = (
  currency: string | undefined | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): boolean => {
  if (!currency) {
    return false
  }
  return getExchangeRateEntry(exchangeRates, targetCurrency, currency) != null
}

export const calculateCryptoAssetValue = (
  asset: CryptoCurrencyPosition,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!asset) return 0

  const amount = asset.amount || 0
  const rateKey = getCryptoRateKey(asset)

  // Fetcher-priced positions (no crypto_asset, e.g. Zerion) carry an
  // authoritative market_value; prefer it over any symbol/contract rate that a
  // colliding position may have populated.
  const preferMarketValue = !asset.crypto_asset && asset.market_value != null

  if (!preferMarketValue && amount > 0 && rateKey) {
    const computedValue = calculateCryptoValue(
      amount,
      rateKey,
      targetCurrency,
      exchangeRates,
    )
    if (computedValue > 0) {
      return computedValue
    }
  }

  if (asset.market_value != null) {
    const sourceCurrency = asset.currency || targetCurrency
    if (sourceCurrency === targetCurrency) {
      return asset.market_value
    }

    if (
      hasExchangeRateForCurrency(sourceCurrency, targetCurrency, exchangeRates)
    ) {
      return convertCurrency(
        asset.market_value,
        sourceCurrency,
        targetCurrency,
        exchangeRates,
      )
    }

    console.warn(
      `No exchange rate found for crypto market value ${sourceCurrency} -> ${targetCurrency}`,
    )
    return 0
  }

  return 0
}

export const calculateCryptoAssetInitialInvestment = (
  asset: CryptoCurrencyPosition,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  const directInitialInvestment = asset.initial_investment || 0
  const averageBuyPrice = asset.average_buy_price || 0
  const amount = asset.amount || 0

  const initialInvestment =
    directInitialInvestment > 0
      ? directInitialInvestment
      : averageBuyPrice > 0 && amount > 0
        ? averageBuyPrice * amount
        : 0

  if (initialInvestment <= 0) return 0

  const sourceCurrency =
    asset.investment_currency || asset.currency || targetCurrency
  if (!sourceCurrency || sourceCurrency === targetCurrency) {
    return initialInvestment
  }

  return convertCurrency(
    initialInvestment,
    sourceCurrency,
    targetCurrency,
    exchangeRates,
  )
}

export const calculateWalletAssetsValue = (
  wallet: WalletWithAssets | CryptoCurrencyWallet,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  return getWalletAssets(wallet).reduce((sum, asset) => {
    return sum + calculateCryptoAssetValue(asset, targetCurrency, exchangeRates)
  }, 0)
}

export const calculateWalletInitialInvestment = (
  wallet: WalletWithAssets | CryptoCurrencyWallet,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  return getWalletAssets(wallet).reduce((sum, asset) => {
    return (
      sum +
      calculateCryptoAssetInitialInvestment(
        asset,
        targetCurrency,
        exchangeRates,
      )
    )
  }, 0)
}

const getAssetInvestedAmount = (
  asset: CryptoCurrencyPosition,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  const initial = calculateCryptoAssetInitialInvestment(
    asset,
    targetCurrency,
    exchangeRates,
  )
  if (initial > 0) {
    return initial
  }
  return calculateCryptoAssetValue(asset, targetCurrency, exchangeRates)
}

export const calculateWalletInvestedAmount = (
  wallet: WalletWithAssets | CryptoCurrencyWallet,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  return getWalletAssets(wallet).reduce((sum, asset) => {
    return sum + getAssetInvestedAmount(asset, targetCurrency, exchangeRates)
  }, 0)
}

export const calculateCommodityValue = (
  amount: number,
  symbol: string,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  unit: WeightUnit = WeightUnit.TROY_OUNCE,
): number => {
  if (!amount || amount <= 0) {
    return 0
  }
  if (!exchangeRates) {
    return amount
  }

  // Convert amount to troy ounces since market prices are in troy ounces
  let amountInTroyOunces = amount
  if (unit === WeightUnit.GRAM) {
    amountInTroyOunces =
      amount * WEIGHT_CONVERSIONS[WeightUnit.GRAM][WeightUnit.TROY_OUNCE]
  }

  if (exchangeRates[targetCurrency] && exchangeRates[targetCurrency][symbol]) {
    const commodityPrice = exchangeRates[targetCurrency][symbol]
    return amountInTroyOunces / commodityPrice
  }

  console.warn(
    `No exchange rate found for commodity ${symbol} -> ${targetCurrency}`,
  )
  return amount
}

export const convertWeight = (
  amount: number,
  fromUnit: WeightUnit,
  toUnit: WeightUnit,
): number => {
  if (fromUnit === toUnit) {
    return amount
  }

  if (WEIGHT_CONVERSIONS[fromUnit] && WEIGHT_CONVERSIONS[fromUnit][toUnit]) {
    return amount * WEIGHT_CONVERSIONS[fromUnit][toUnit]
  }

  console.warn(`No weight conversion found for ${fromUnit} -> ${toUnit}`)
  return amount
}

export const convertCommodityAmountToDisplayUnit = (
  amount: number,
  originalUnit: WeightUnit,
  displayUnit: WeightUnit,
): number => {
  return convertWeight(amount, originalUnit, displayUnit)
}

const STABLECOIN_CURRENCY_MAP = CURRENCY_ALIAS_MAP

const sumDerivativeValues = (
  entityPosition: { products: Record<string, any> },
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  underlyingFilter?: Set<ProductType>,
): number => {
  const derivProduct = entityPosition.products[ProductType.DERIVATIVE] as
    DerivativePositions | undefined
  if (
    !derivProduct ||
    !("entries" in derivProduct) ||
    derivProduct.entries.length === 0
  )
    return 0

  return derivProduct.entries.reduce((sum: number, d: DerivativeDetail) => {
    if (underlyingFilter && !underlyingFilter.has(d.underlying_asset))
      return sum
    const mv = d.market_value || 0
    const currency = STABLECOIN_CURRENCY_MAP[d.currency] || d.currency
    return (
      sum +
      (targetCurrency && exchangeRates
        ? convertCurrency(mv, currency, targetCurrency, exchangeRates)
        : mv)
    )
  }, 0)
}

const sumMarketForecastValues = (
  entityPosition: { products: Record<string, any> },
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  const marketForecastProduct = entityPosition.products[
    ProductType.MARKET_FORECAST
  ] as MarketForecastPositions | undefined
  if (
    !marketForecastProduct ||
    !("entries" in marketForecastProduct) ||
    marketForecastProduct.entries.length === 0
  )
    return 0

  return marketForecastProduct.entries.reduce(
    (sum: number, marketForecast: MarketForecastDetail) => {
      const mv = marketForecast.market_value || 0
      const currency =
        STABLECOIN_CURRENCY_MAP[marketForecast.currency] ||
        marketForecast.currency
      return (
        sum +
        (targetCurrency && exchangeRates
          ? convertCurrency(mv, currency, targetCurrency, exchangeRates)
          : mv)
      )
    },
    0,
  )
}

export const getTransactionDisplayType = (
  txType: TxType,
  amount?: number,
): "in" | "out" | "neutral" => {
  if (amount != null && amount < 0) {
    return "out"
  }

  if (txType === TxType.SPLIT) {
    return amount == null || amount === 0 ? "neutral" : "in"
  }

  if (
    [
      TxType.BUY,
      TxType.INVESTMENT,
      TxType.SUBSCRIPTION,
      TxType.SWAP_FROM,
      TxType.SWAP_TO,
      TxType.TRANSFER_OUT,
      TxType.SWITCH_FROM,
      TxType.SWITCH_TO,
      TxType.TRANSFER_IN,
      TxType.FEE,
      TxType.OUTFLOW,
    ].includes(txType)
  ) {
    return "out"
  } else {
    return "in"
  }
}

export const shouldDisplayTransactionAmount = (
  txType: TxType,
  amount: number,
): boolean =>
  amount !== 0 ||
  ![
    TxType.SWAP_FROM,
    TxType.SWAP_TO,
    TxType.RIGHT_ISSUE,
    TxType.RIGHT_SELL,
    TxType.SPLIT,
    TxType.REWARD,
  ].includes(txType)

/** What was received without paying, in units of the coin: it moved no money
 * to show. */
export const getReceivedUnits = (
  tx: {
    type: TxType
    amount: number
    currency_amount?: number | null
    symbol?: string | null
  },
  locale: string,
): string | null => {
  const units = Number(tx.currency_amount)
  if (tx.type !== TxType.REWARD || tx.amount !== 0 || !(units > 0)) return null
  const shown = formatNumber(units, locale, {
    maximumFractionDigits: 8,
  })
  return `+${shown} ${tx.symbol ?? ""}`.trim()
}

export const getTransactionDisplayAmount = (
  amount: number,
  netAmount?: number | null,
): number => {
  const displayAmount = netAmount ?? amount
  return amount < 0 ? -Math.abs(displayAmount) : displayAmount
}

export const getTransactionDisplaySign = (
  txType: TxType,
  amount: number,
): "+" | "-" | "" => {
  if (amount < 0) {
    return "-"
  }
  if (getTransactionDisplayType(txType, amount) === "in") {
    return "+"
  }
  if (txType === TxType.FEE || txType === TxType.OUTFLOW) {
    return "-"
  }
  return ""
}

export interface AssetDistributionItem {
  type: string
  value: number
  percentage: number
  change: number
  [key: string]: any
}

export interface EntityDistributionItem {
  name: string
  value: number
  percentage: number
  id: string
}

export interface OngoingProject {
  name: string
  type: string
  value: number
  currency: string
  formattedValue: string
  roi: number
  maturity: string
  entity: string
  extendedMaturity?: string | null
  lateInterestRate?: number | null
}

export interface StockFundPosition {
  symbol: string
  name: string
  portfolioName?: string | null
  assetType?: string | null
  shares: number
  price: number
  value: number
  originalValue: number
  initialInvestment: number
  currency: string
  formattedValue: string
  formattedOriginalValue: string
  formattedInitialInvestment: string
  type: string
  change: number
  entity: string
  percentageOfTotalVariableRent: number
  percentageOfTotalPortfolio: number
  id: string
  isin?: string
  gainLossAmount?: number
  formattedGainLossAmount?: string
  infoSheetUrl?: string | null
  equityType?: string | null
  fundType?: string | null
  issuer?: string | null
}

// Mirrors the backend gains timeline fund key: COALESCE(NULLIF(isin, ''), name)
export function getFundAssetKey(
  position: Pick<StockFundPosition, "isin" | "name">,
): string {
  return position.isin || position.name
}

// Mirrors the backend gains timeline stock key: COALESCE(NULLIF(isin, ''), NULLIF(ticker, ''), name)
export function getStockAssetKey(
  position: Pick<StockFundPosition, "isin" | "symbol" | "name">,
): string {
  return position.isin || position.symbol || position.name
}

export interface CryptoPosition {
  symbol: string
  name: string
  address: string
  amount: number
  price: number
  value: number
  initialInvestment: number
  currency: string
  formattedValue: string
  formattedInitialInvestment?: string
  type: string
  change: number
  entities: string[]
  showEntityBadge: boolean
  percentageOfTotalVariableRent: number
  percentageOfTotalPortfolio: number
  id: string
  tokens?: {
    symbol: string
    name: string
    amount: number
    value: number
    formattedValue: string
  }[]
}

export interface CommodityPosition {
  symbol: string
  name: string
  type: string
  amount: number
  unit: string
  price: number
  value: number
  initialInvestment: number
  currency: string
  formattedValue: string
  formattedInitialInvestment?: string
  change: number
  entities: string[]
  showEntityBadge: boolean
  percentageOfTotalVariableRent: number
  percentageOfTotalPortfolio: number
  id: string
}

export interface GroupedTransaction {
  date: string
  description: string
  amount: number
  currency: string
  formattedAmount: string
  type: TxType
  product_type: string
  displayType: "in" | "out" | "neutral"
  displaySign: "+" | "-" | ""
  receivedUnits?: string | null
  entity: string
}

export const getAssetDistribution = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows?: any[],
  realEstateList?: RealEstate[],
  includeDerivatives = true,
): AssetDistributionItem[] => {
  if (!positionsData || !positionsData.positions) return []

  const assetTypes: Record<
    string,
    { type: string; value: number; percentage: number; change: number }
  > = {}
  let totalValue = 0

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const accountsProduct = entityPosition.products[ProductType.ACCOUNT]
      if (
        accountsProduct &&
        "entries" in accountsProduct &&
        accountsProduct.entries.length > 0
      ) {
        const accountsTotal = accountsProduct.entries.reduce(
          (sum: number, account: any) => {
            const accountTotal = account.total || 0
            const convertedTotal =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    accountTotal,
                    account.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : accountTotal
            return sum + convertedTotal
          },
          0,
        )
        if (accountsTotal !== 0) {
          if (!assetTypes["CASH"]) {
            assetTypes["CASH"] = {
              type: "CASH",
              value: 0,
              percentage: 0,
              change: 0,
            }
          }
          assetTypes["CASH"].value += accountsTotal
          totalValue += accountsTotal
        }
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        if (!assetTypes["FUND"]) {
          assetTypes["FUND"] = {
            type: "FUND",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const fundsMarketValue = fundsProduct.entries.reduce(
          (sum: number, fund: any) => {
            const marketValue = fund.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    fund.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        assetTypes["FUND"].value += fundsMarketValue
        totalValue += fundsMarketValue
      }

      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        if (!assetTypes["STOCK_ETF"]) {
          assetTypes["STOCK_ETF"] = {
            type: "STOCK_ETF",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const stocksMarketValue = stocksProduct.entries.reduce(
          (sum: number, stock: any) => {
            const marketValue = stock.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    stock.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        assetTypes["STOCK_ETF"].value += stocksMarketValue
        totalValue += stocksMarketValue
      }

      const depositsProduct = entityPosition.products[ProductType.DEPOSIT]
      if (
        depositsProduct &&
        "entries" in depositsProduct &&
        depositsProduct.entries.length > 0
      ) {
        if (!assetTypes["DEPOSIT"]) {
          assetTypes["DEPOSIT"] = {
            type: "DEPOSIT",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const depositsTotal = depositsProduct.entries.reduce(
          (sum: number, deposit: any) => {
            const amount = deposit.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    deposit.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        assetTypes["DEPOSIT"].value += depositsTotal
        totalValue += depositsTotal
      }

      const realEstateCfProduct =
        entityPosition.products[ProductType.REAL_ESTATE_CF]
      if (
        realEstateCfProduct &&
        "entries" in realEstateCfProduct &&
        realEstateCfProduct.entries.length > 0
      ) {
        if (!assetTypes["REAL_ESTATE_CF"]) {
          assetTypes["REAL_ESTATE_CF"] = {
            type: "REAL_ESTATE_CF",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const realEstateCfTotal = realEstateCfProduct.entries.reduce(
          (sum: number, project: any) => {
            const amount = project.pending_amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    project.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        assetTypes["REAL_ESTATE_CF"].value += realEstateCfTotal
        totalValue += realEstateCfTotal
      }

      const alternativesTotal = sumAlternatives(
        entityPosition,
        "market_value",
        targetCurrency,
        exchangeRates,
      )
      if (alternativesTotal !== null) {
        assetTypes["ALTERNATIVE"] ??= {
          type: "ALTERNATIVE",
          value: 0,
          percentage: 0,
          change: 0,
        }
        assetTypes["ALTERNATIVE"].value += alternativesTotal
        totalValue += alternativesTotal
      }

      const factoringProduct = entityPosition.products[ProductType.FACTORING]
      if (
        factoringProduct &&
        "entries" in factoringProduct &&
        factoringProduct.entries.length > 0
      ) {
        if (!assetTypes["FACTORING"]) {
          assetTypes["FACTORING"] = {
            type: "FACTORING",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const factoringTotal = factoringProduct.entries.reduce(
          (sum: number, factoring: any) => {
            const amount = factoring.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    factoring.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        assetTypes["FACTORING"].value += factoringTotal
        totalValue += factoringTotal
      }

      const crowdlendingProduct =
        entityPosition.products[ProductType.CROWDLENDING]
      if (
        crowdlendingProduct &&
        "total" in crowdlendingProduct &&
        crowdlendingProduct.total
      ) {
        if (!assetTypes["CROWDLENDING"]) {
          assetTypes["CROWDLENDING"] = {
            type: "CROWDLENDING",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }
        const crowdlendingTotal = crowdlendingProduct.total
        const convertedCrowdlendingTotal =
          targetCurrency && exchangeRates
            ? convertCurrency(
                crowdlendingTotal,
                crowdlendingProduct.currency,
                targetCurrency,
                exchangeRates,
              )
            : crowdlendingTotal
        assetTypes["CROWDLENDING"].value += convertedCrowdlendingTotal
        totalValue += convertedCrowdlendingTotal
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        if (!assetTypes["CRYPTO"]) {
          assetTypes["CRYPTO"] = {
            type: "CRYPTO",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }

        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          const walletValue = calculateWalletAssetsValue(
            wallet,
            targetCurrency,
            exchangeRates,
          )
          assetTypes["CRYPTO"].value += walletValue
          totalValue += walletValue
        })
      }

      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        if (!assetTypes["COMMODITY"]) {
          assetTypes["COMMODITY"] = {
            type: "COMMODITY",
            value: 0,
            percentage: 0,
            change: 0,
          }
        }

        const commodityTotal = commodityProduct.entries.reduce(
          (sum: number, commodity: any) => {
            const commoditySymbol =
              COMMODITY_SYMBOLS[commodity.type as CommodityType]
            const commodityValue = calculateCommodityValue(
              commodity.amount,
              commoditySymbol,
              targetCurrency,
              exchangeRates,
              commodity.unit,
            )
            return sum + commodityValue
          },
          0,
        )
        assetTypes["COMMODITY"].value += commodityTotal
        totalValue += commodityTotal
      }

      const derivProduct = entityPosition.products[ProductType.DERIVATIVE] as
        DerivativePositions | undefined
      if (
        includeDerivatives &&
        derivProduct &&
        "entries" in derivProduct &&
        derivProduct.entries.length > 0
      ) {
        derivProduct.entries.forEach((d: DerivativeDetail) => {
          const bucket = d.underlying_asset || "CRYPTO"
          if (!assetTypes[bucket]) {
            assetTypes[bucket] = {
              type: bucket,
              value: 0,
              percentage: 0,
              change: 0,
            }
          }
          const mv = d.market_value || 0
          const currency = STABLECOIN_CURRENCY_MAP[d.currency] || d.currency
          const converted =
            targetCurrency && exchangeRates
              ? convertCurrency(mv, currency, targetCurrency, exchangeRates)
              : mv
          assetTypes[bucket].value += converted
          totalValue += converted
        })
      }

      const marketForecastProduct = entityPosition.products[
        ProductType.MARKET_FORECAST
      ] as MarketForecastPositions | undefined
      if (
        marketForecastProduct &&
        "entries" in marketForecastProduct &&
        marketForecastProduct.entries.length > 0
      ) {
        if (!assetTypes[ProductType.MARKET_FORECAST]) {
          assetTypes[ProductType.MARKET_FORECAST] = {
            type: ProductType.MARKET_FORECAST,
            value: 0,
            percentage: 0,
            change: 0,
          }
        }

        marketForecastProduct.entries.forEach(
          (marketForecast: MarketForecastDetail) => {
            const mv = marketForecast.market_value || 0
            const currency =
              STABLECOIN_CURRENCY_MAP[marketForecast.currency] ||
              marketForecast.currency
            const converted =
              targetCurrency && exchangeRates
                ? convertCurrency(mv, currency, targetCurrency, exchangeRates)
                : mv
            assetTypes[ProductType.MARKET_FORECAST].value += converted
            totalValue += converted
          },
        )
      }
    })

  // Include Real Estate owned equity as its own asset category (market value - outstanding debt)
  if (realEstateList && realEstateList.length > 0) {
    const realEstateOwnedTotal = getRealEstateOwnedEquityTotal(
      realEstateList,
      targetCurrency,
      exchangeRates,
    )

    if (realEstateOwnedTotal > 0) {
      if (!assetTypes["REAL_ESTATE"]) {
        assetTypes["REAL_ESTATE"] = {
          type: "REAL_ESTATE",
          value: 0,
          percentage: 0,
          change: 0,
        }
      }
      assetTypes["REAL_ESTATE"].value += realEstateOwnedTotal
      totalValue += realEstateOwnedTotal
    }
  }

  // Add pending flows if provided (both earnings and expenses)
  if (pendingFlows && pendingFlows.length > 0) {
    const pendingFlowsTotal = calculatePendingEarningsTotal(
      pendingFlows,
      targetCurrency,
      exchangeRates,
    )

    // Only show pending flows as a category if they're positive (net earnings)
    if (pendingFlowsTotal > 0) {
      assetTypes["PENDING_FLOWS"] = {
        type: "PENDING_FLOWS",
        value: pendingFlowsTotal, // Use actual positive value
        percentage: 0,
        change: 0,
      }
      totalValue += pendingFlowsTotal
    }
  }
  Object.values(assetTypes).forEach(asset => {
    asset.percentage =
      totalValue > 0 ? Math.round((asset.value / totalValue) * 100) : 0
  })

  return Object.values(assetTypes).sort((a, b) => b.value - a.value)
}

export const filterRealEstateByOptions = (
  realEstateList: RealEstate[] | undefined,
  options: DashboardOptions,
): RealEstate[] => {
  if (!options.includeRealEstate) return []
  if (options.includeResidences) return realEstateList || []
  return (realEstateList || []).filter(re => !re.basic_info?.is_residence)
}

export const getEntityDistribution = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows?: any[],
  realEstateList?: RealEstate[],
  labels?: { unknownEntity: string },
): EntityDistributionItem[] => {
  if (!positionsData || !positionsData.positions) return []

  const entities: Record<
    string,
    { name: string; value: number; percentage: number; id: string }
  > = {}
  let totalValue = 0

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const entityName =
        entityPosition.entity?.name || labels?.unknownEntity || ""
      const entityId = entityPosition.entity?.id || "unknown"

      let entityTotal = 0

      const accountsProduct = entityPosition.products[ProductType.ACCOUNT]
      if (
        accountsProduct &&
        "entries" in accountsProduct &&
        accountsProduct.entries.length > 0
      ) {
        const accountsTotal = accountsProduct.entries.reduce(
          (sum: number, account: any) => {
            const accountTotal = account.total || 0
            const convertedTotal =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    accountTotal,
                    account.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : accountTotal
            return sum + convertedTotal
          },
          0,
        )
        entityTotal += accountsTotal
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        const fundsMarketValue = fundsProduct.entries.reduce(
          (sum: number, fund: any) => {
            const marketValue = fund.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    fund.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        entityTotal += fundsMarketValue
      }

      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        const stocksMarketValue = stocksProduct.entries.reduce(
          (sum: number, stock: any) => {
            const marketValue = stock.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    stock.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        entityTotal += stocksMarketValue
      }

      const depositsProduct = entityPosition.products[ProductType.DEPOSIT]
      if (
        depositsProduct &&
        "entries" in depositsProduct &&
        depositsProduct.entries.length > 0
      ) {
        const depositsTotal = depositsProduct.entries.reduce(
          (sum: number, deposit: any) => {
            const amount = deposit.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    deposit.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        entityTotal += depositsTotal
      }

      const realEstateCfProduct =
        entityPosition.products[ProductType.REAL_ESTATE_CF]
      if (
        realEstateCfProduct &&
        "entries" in realEstateCfProduct &&
        realEstateCfProduct.entries.length > 0
      ) {
        const realEstateCfTotal = realEstateCfProduct.entries.reduce(
          (sum: number, project: any) => {
            const amount = project.pending_amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    project.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        entityTotal += realEstateCfTotal
      }

      entityTotal +=
        sumAlternatives(
          entityPosition,
          "market_value",
          targetCurrency,
          exchangeRates,
        ) ?? 0

      const factoringProduct = entityPosition.products[ProductType.FACTORING]
      if (
        factoringProduct &&
        "entries" in factoringProduct &&
        factoringProduct.entries.length > 0
      ) {
        const factoringTotal = factoringProduct.entries.reduce(
          (sum: number, factoring: any) => {
            const amount = factoring.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    factoring.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        entityTotal += factoringTotal
      }

      const crowdlendingProduct =
        entityPosition.products[ProductType.CROWDLENDING]
      if (
        crowdlendingProduct &&
        "total" in crowdlendingProduct &&
        crowdlendingProduct.total
      ) {
        const amount = crowdlendingProduct.total
        const convertedAmount =
          targetCurrency && exchangeRates
            ? convertCurrency(
                amount,
                crowdlendingProduct.currency,
                targetCurrency,
                exchangeRates,
              )
            : amount
        entityTotal += convertedAmount
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          entityTotal += calculateWalletAssetsValue(
            wallet,
            targetCurrency,
            exchangeRates,
          )
        })
      }

      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        commodityProduct.entries.forEach((commodity: any) => {
          const commoditySymbol =
            COMMODITY_SYMBOLS[commodity.type as CommodityType]
          const commodityValue = calculateCommodityValue(
            commodity.amount,
            commoditySymbol,
            targetCurrency,
            exchangeRates,
            commodity.unit,
          )
          entityTotal += commodityValue
        })
      }

      entityTotal += sumDerivativeValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
      )
      entityTotal += sumMarketForecastValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
      )

      if (entityTotal > 0) {
        entities[entityId] = {
          name: entityName,
          value: entityTotal,
          percentage: 0,
          id: entityId,
        }
        totalValue += entityTotal
      }
    })

  // Add pending flows as a separate entity if provided
  if (pendingFlows && pendingFlows.length > 0) {
    const pendingFlowsTotal = calculatePendingEarningsTotal(
      pendingFlows,
      targetCurrency,
      exchangeRates,
    )

    // Show pending flows as a separate entity if there's a net positive amount
    if (pendingFlowsTotal > 0) {
      const entityId = "pending-flows"
      const entityName = "PENDING_FLOWS" // Use consistent naming with asset distribution

      entities[entityId] = {
        name: entityName,
        value: pendingFlowsTotal, // Use actual positive value
        percentage: 0,
        id: entityId,
      }
      totalValue += pendingFlowsTotal
    }
  }

  // Add Real Estate as a separate fake entity, grouping owned equity across all properties
  if (realEstateList && realEstateList.length > 0) {
    const realEstateOwnedTotal = getRealEstateOwnedEquityTotal(
      realEstateList,
      targetCurrency,
      exchangeRates,
    )

    if (realEstateOwnedTotal > 0) {
      const entityId = "real-estate"
      const entityName = "REAL_ESTATE"
      entities[entityId] = {
        name: entityName,
        value: realEstateOwnedTotal,
        percentage: 0,
        id: entityId,
      }
      totalValue += realEstateOwnedTotal
    }
  }

  if (totalValue > 0) {
    const entityList = Object.values(entities)
    let remainingPercentage = 100

    const exactPercentages = entityList.map(entity => ({
      entity,
      exactPercentage: (entity.value / totalValue) * 100,
    }))

    exactPercentages.sort((a, b) => b.exactPercentage - a.exactPercentage)

    exactPercentages.forEach((item, index) => {
      if (index === exactPercentages.length - 1) {
        item.entity.percentage = remainingPercentage
      } else {
        const roundedPercentage = Math.round(item.exactPercentage)
        item.entity.percentage = roundedPercentage
        remainingPercentage -= roundedPercentage
      }
    })
  } else {
    Object.values(entities).forEach(entity => {
      entity.percentage = 0
    })
  }

  return Object.values(entities).sort((a, b) => b.value - a.value)
}

export const getTotalAssets = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows: PendingFlow[],
): number => {
  if (!positionsData || !positionsData.positions) return 0

  let total = 0

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const accountsProduct = entityPosition.products[ProductType.ACCOUNT]
      if (
        accountsProduct &&
        "entries" in accountsProduct &&
        accountsProduct.entries.length > 0
      ) {
        const accountsTotal = accountsProduct.entries.reduce(
          (sum: number, account: any) => {
            const accountTotal = account.total || 0
            const convertedTotal =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    accountTotal,
                    account.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : accountTotal
            return sum + convertedTotal
          },
          0,
        )
        total += accountsTotal
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        const fundsMarketValue = fundsProduct.entries.reduce(
          (sum: number, fund: any) => {
            const marketValue = fund.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    fund.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        total += fundsMarketValue
      }

      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        const stocksMarketValue = stocksProduct.entries.reduce(
          (sum: number, stock: any) => {
            const marketValue = stock.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    stock.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        total += stocksMarketValue
      }

      const depositsProduct = entityPosition.products[ProductType.DEPOSIT]
      if (
        depositsProduct &&
        "entries" in depositsProduct &&
        depositsProduct.entries.length > 0
      ) {
        const depositsTotal = depositsProduct.entries.reduce(
          (sum: number, deposit: any) => {
            const amount = deposit.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    deposit.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        total += depositsTotal
      }

      const realEstateCfProduct =
        entityPosition.products[ProductType.REAL_ESTATE_CF]
      if (
        realEstateCfProduct &&
        "entries" in realEstateCfProduct &&
        realEstateCfProduct.entries.length > 0
      ) {
        const realEstateCfTotal = realEstateCfProduct.entries.reduce(
          (sum: number, project: any) => {
            const amount = project.pending_amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    project.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        total += realEstateCfTotal
      }

      total +=
        sumAlternatives(
          entityPosition,
          "market_value",
          targetCurrency,
          exchangeRates,
        ) ?? 0

      const factoringProduct = entityPosition.products[ProductType.FACTORING]
      if (
        factoringProduct &&
        "entries" in factoringProduct &&
        factoringProduct.entries.length > 0
      ) {
        const factoringTotal = factoringProduct.entries.reduce(
          (sum: number, factoring: any) => {
            const amount = factoring.amount || 0
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    factoring.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            return sum + convertedAmount
          },
          0,
        )
        total += factoringTotal
      }

      const crowdlendingProduct =
        entityPosition.products[ProductType.CROWDLENDING]
      if (
        crowdlendingProduct &&
        "total" in crowdlendingProduct &&
        crowdlendingProduct.total
      ) {
        const amount = crowdlendingProduct.total
        const convertedAmount =
          targetCurrency && exchangeRates
            ? convertCurrency(
                amount,
                crowdlendingProduct.currency,
                targetCurrency,
                exchangeRates,
              )
            : amount
        total += convertedAmount
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          total += calculateWalletAssetsValue(
            wallet,
            targetCurrency,
            exchangeRates,
          )
        })
      }

      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        commodityProduct.entries.forEach((commodity: any) => {
          const commoditySymbol =
            COMMODITY_SYMBOLS[commodity.type as CommodityType]
          const commodityValue = calculateCommodityValue(
            commodity.amount,
            commoditySymbol,
            targetCurrency,
            exchangeRates,
            commodity.unit,
          )
          total += commodityValue
        })
      }

      total += sumDerivativeValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
      )
      total += sumMarketForecastValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
      )
    })

  // Add pending flows if provided
  if (pendingFlows && pendingFlows.length > 0) {
    const pendingFlowsTotal = calculatePendingEarningsTotal(
      pendingFlows,
      targetCurrency,
      exchangeRates,
    )
    total += pendingFlowsTotal
  }

  return total
}

export const getTotalInvestedAmount = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows: PendingFlow[],
): number => {
  if (!positionsData || !positionsData.positions) return 0

  let totalInvested = 0

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const accountsProduct = entityPosition.products[ProductType.ACCOUNT]
      if (
        accountsProduct &&
        "entries" in accountsProduct &&
        accountsProduct.entries.length > 0
      ) {
        const accountsTotal = accountsProduct.entries.reduce(
          (sum: number, account: any) => {
            const accountTotal = account.total || 0
            const convertedTotal =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    accountTotal,
                    account.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : accountTotal
            return sum + convertedTotal
          },
          0,
        )
        totalInvested += accountsTotal
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        fundsProduct.entries.forEach((fund: any) => {
          const amount = fund.initial_investment || fund.market_value || 0
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  amount,
                  fund.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        stocksProduct.entries.forEach((stock: any) => {
          const amount =
            stock.initial_investment ||
            (stock.shares && stock.average_buy_price
              ? stock.shares * stock.average_buy_price
              : stock.market_value || 0)
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  amount,
                  stock.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      const depositsProduct = entityPosition.products[ProductType.DEPOSIT]
      if (
        depositsProduct &&
        "entries" in depositsProduct &&
        depositsProduct.entries.length > 0
      ) {
        depositsProduct.entries.forEach((deposit: any) => {
          const amount = deposit.amount || 0
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  amount,
                  deposit.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      const realEstateCfProduct =
        entityPosition.products[ProductType.REAL_ESTATE_CF]
      if (
        realEstateCfProduct &&
        "entries" in realEstateCfProduct &&
        realEstateCfProduct.entries.length > 0
      ) {
        realEstateCfProduct.entries.forEach((project: any) => {
          const amount = project.pending_amount || 0
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  amount,
                  project.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      totalInvested +=
        sumAlternatives(
          entityPosition,
          "pending_amount",
          targetCurrency,
          exchangeRates,
        ) ?? 0

      const factoringProduct = entityPosition.products[ProductType.FACTORING]
      if (
        factoringProduct &&
        "entries" in factoringProduct &&
        factoringProduct.entries.length > 0
      ) {
        factoringProduct.entries.forEach((factoring: any) => {
          const amount = factoring.amount || 0
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  amount,
                  factoring.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      const crowdlendingProduct =
        entityPosition.products[ProductType.CROWDLENDING]
      if (
        crowdlendingProduct &&
        "details" in crowdlendingProduct &&
        crowdlendingProduct.details &&
        Array.isArray(crowdlendingProduct.details)
      ) {
        crowdlendingProduct.details.forEach((loan: any) => {
          const amount = loan.amount || 0
          const convertedAmount =
            targetCurrency &&
            exchangeRates &&
            "currency" in crowdlendingProduct &&
            crowdlendingProduct.currency
              ? convertCurrency(
                  amount,
                  crowdlendingProduct.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : amount
          totalInvested += convertedAmount
        })
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          totalInvested += calculateWalletInvestedAmount(
            wallet,
            targetCurrency,
            exchangeRates,
          )
        })
      }

      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        commodityProduct.entries.forEach((commodity: any) => {
          // calculate current market value for this commodity
          const marketValue = calculateCommodityValue(
            commodity.amount,
            COMMODITY_SYMBOLS[commodity.type as CommodityType],
            targetCurrency,
            exchangeRates,
            commodity.unit,
          )
          // use market value as initial investment if none provided
          const initialInvestment =
            commodity.initial_investment != null &&
            commodity.initial_investment > 0
              ? commodity.initial_investment
              : marketValue
          const convertedInvestment =
            targetCurrency && exchangeRates
              ? convertCurrency(
                  initialInvestment,
                  commodity.currency,
                  targetCurrency,
                  exchangeRates,
                )
              : initialInvestment
          totalInvested += convertedInvestment
        })
      }

      const derivProduct = entityPosition.products[ProductType.DERIVATIVE] as
        DerivativePositions | undefined
      if (
        derivProduct &&
        "entries" in derivProduct &&
        derivProduct.entries.length > 0
      ) {
        derivProduct.entries.forEach((d: DerivativeDetail) => {
          const amount = d.initial_investment || d.market_value || 0
          const currency = STABLECOIN_CURRENCY_MAP[d.currency] || d.currency
          const convertedAmount =
            targetCurrency && exchangeRates
              ? convertCurrency(amount, currency, targetCurrency, exchangeRates)
              : amount
          totalInvested += convertedAmount
        })
      }

      const marketForecastProduct = entityPosition.products[
        ProductType.MARKET_FORECAST
      ] as MarketForecastPositions | undefined
      if (
        marketForecastProduct &&
        "entries" in marketForecastProduct &&
        marketForecastProduct.entries.length > 0
      ) {
        marketForecastProduct.entries.forEach(
          (marketForecast: MarketForecastDetail) => {
            const amount =
              marketForecast.initial_investment ||
              marketForecast.market_value ||
              0
            const currency =
              STABLECOIN_CURRENCY_MAP[marketForecast.currency] ||
              marketForecast.currency
            const convertedAmount =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    amount,
                    currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : amount
            totalInvested += convertedAmount
          },
        )
      }
    })

  // Add pending flows if provided
  if (pendingFlows && pendingFlows.length > 0) {
    const pendingFlowsTotal = calculatePendingEarningsTotal(
      pendingFlows,
      targetCurrency,
      exchangeRates,
    )
    totalInvested += pendingFlowsTotal
  }

  return totalInvested
}

export const getOngoingProjects = (
  positionsData: EntitiesPosition | null,
  locale: string,
  defaultCurrency: string,
  labels?: { unknown: string },
): OngoingProject[] => {
  if (!positionsData || !positionsData.positions) return []

  const projects: OngoingProject[] = []

  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const msPerDay = 1000 * 60 * 60 * 24

  const parseDate = (value?: string | null) => {
    if (!value) return null
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return null
    date.setHours(0, 0, 0, 0)
    return date
  }

  const getSignedDaysForSort = (project: OngoingProject) => {
    const baseDate = parseDate(project.maturity)
    if (!baseDate) return Number.MAX_SAFE_INTEGER

    const diffFromToday = (target: Date) =>
      Math.ceil((target.getTime() - today.getTime()) / msPerDay)

    let diffDays = diffFromToday(baseDate)
    if (diffDays <= 0 && project.extendedMaturity) {
      const extendedDate = parseDate(project.extendedMaturity)
      if (extendedDate) diffDays = diffFromToday(extendedDate)
    }

    return diffDays
  }

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const depositsProduct = entityPosition.products[ProductType.DEPOSIT]
      if (
        depositsProduct &&
        "entries" in depositsProduct &&
        depositsProduct.entries.length > 0
      ) {
        depositsProduct.entries.forEach((deposit: any) => {
          if (deposit.maturity) {
            projects.push({
              name: deposit.name || labels?.unknown || "",
              type: "DEPOSIT",
              value: deposit.amount,
              currency: deposit.currency,
              formattedValue: formatCurrency(
                deposit.amount,
                locale,
                defaultCurrency,
                deposit.currency,
              ),
              roi: deposit.interest_rate * 100,
              maturity: deposit.maturity,
              entity: entityPosition.entity?.name || labels?.unknown || "",
              extendedMaturity: deposit.extended_maturity ?? null,
            })
          }
        })
      }

      const realEstateCfProduct =
        entityPosition.products[ProductType.REAL_ESTATE_CF]
      if (
        realEstateCfProduct &&
        "entries" in realEstateCfProduct &&
        realEstateCfProduct.entries.length > 0
      ) {
        realEstateCfProduct.entries.forEach((project: any) => {
          if (project.maturity) {
            projects.push({
              name: project.name,
              type: "REAL_ESTATE_CF",
              value: project.pending_amount,
              currency: project.currency,
              formattedValue: formatCurrency(
                project.pending_amount,
                locale,
                defaultCurrency,
                project.currency,
              ),
              roi: project.interest_rate * 100,
              maturity: project.maturity,
              entity: entityPosition.entity?.name || labels?.unknown || "",
              extendedMaturity: project.extended_maturity ?? null,
            })
          }
        })
      }

      getAlternatives(entityPosition).forEach(alternative => {
        if (alternative.maturity) {
          projects.push({
            name: alternative.name,
            type: "ALTERNATIVE",
            value: alternative.pending_amount,
            currency: alternative.currency,
            formattedValue: formatCurrency(
              alternative.pending_amount,
              locale,
              defaultCurrency,
              alternative.currency,
            ),
            roi: (alternative.interest_rate ?? 0) * 100,
            maturity: alternative.maturity,
            entity: entityPosition.entity?.name || labels?.unknown || "",
            extendedMaturity: null,
          })
        }
      })

      const factoringProduct = entityPosition.products[ProductType.FACTORING]
      if (
        factoringProduct &&
        "entries" in factoringProduct &&
        factoringProduct.entries.length > 0
      ) {
        factoringProduct.entries.forEach((factoring: any) => {
          if (factoring.maturity) {
            projects.push({
              name: factoring.name,
              type: "FACTORING",
              value: factoring.amount,
              currency: factoring.currency,
              formattedValue: formatCurrency(
                factoring.amount,
                locale,
                defaultCurrency,
                factoring.currency,
              ),
              roi: factoring.interest_rate * 100,
              maturity: factoring.maturity,
              entity: entityPosition.entity?.name || labels?.unknown || "",
              extendedMaturity: factoring.extended_maturity ?? null,
              lateInterestRate:
                factoring.late_interest_rate != null
                  ? factoring.late_interest_rate * 100
                  : null,
            })
          }
        })
      }
    })

  return projects
    .sort((a, b) => getSignedDaysForSort(a) - getSignedDaysForSort(b))
    .slice(0, 12)
}

export const getStockAndFundPositions = (
  positionsData: EntitiesPosition | null,
  locale: string,
  defaultCurrency: string,
  exchangeRates?: ExchangeRates | null,
): StockFundPosition[] => {
  if (!positionsData || !positionsData.positions) return []

  // Calculate total value of only displayed asset types for the percentage bars
  const totalDisplayedValue = getTotalDisplayedAssets(
    positionsData,
    defaultCurrency,
    exchangeRates || {},
  )

  const allPositionsRaw: any[] = []

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        // No need to calculate totalVariableRentValue anymore
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        // No need to calculate totalVariableRentValue anymore
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        // No need to calculate totalVariableRentValue anymore
      }
    })

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        stocksProduct.entries.forEach((stock: any) => {
          const originalValue = stock.market_value || 0
          const initialInvestment = stock.initial_investment || 0
          const gainLossAmount = originalValue - initialInvestment

          const convertedValue = exchangeRates
            ? convertCurrency(
                originalValue,
                stock.currency,
                defaultCurrency,
                exchangeRates,
              )
            : originalValue

          const convertedGainLoss = exchangeRates
            ? convertCurrency(
                gainLossAmount,
                stock.currency,
                defaultCurrency,
                exchangeRates,
              )
            : gainLossAmount

          allPositionsRaw.push({
            symbol: stock.ticker || "",
            name: stock.name,
            shares: stock.shares || 0,
            price: stock.average_buy_price || 0,
            value: convertedValue, // Use converted value
            originalValue: originalValue, // Keep original for display
            initialInvestment: initialInvestment,
            currency: stock.currency,
            formattedValue: formatCurrency(
              convertedValue,
              locale,
              defaultCurrency,
            ),
            formattedOriginalValue: formatCurrency(
              originalValue,
              locale,
              stock.currency,
            ),
            formattedInitialInvestment: formatCurrency(
              initialInvestment,
              locale,
              stock.currency,
            ),
            type: "STOCK_ETF",
            change:
              (originalValue /
                (stock.initial_investment || originalValue || 1) -
                1) *
              100,
            entity: entityPosition.entity?.name,
            source: stock.source,
            isin: stock.isin,
            entryId: stock.id,
            gainLossAmount: convertedGainLoss,
            formattedGainLossAmount:
              initialInvestment > 0 && gainLossAmount !== 0
                ? formatGainLoss(convertedGainLoss, locale, defaultCurrency)
                : undefined,
            infoSheetUrl: stock.info_sheet_url || null,
            equityType: stock.type || null,
            issuer: stock.issuer || null,
          })
        })
      }

      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        fundsProduct.entries.forEach((fund: any) => {
          const originalValue = fund.market_value || 0
          const initialInvestment = fund.initial_investment || 0
          const gainLossAmount = originalValue - initialInvestment

          const convertedValue = exchangeRates
            ? convertCurrency(
                originalValue,
                fund.currency,
                defaultCurrency,
                exchangeRates,
              )
            : originalValue

          const convertedGainLoss = exchangeRates
            ? convertCurrency(
                gainLossAmount,
                fund.currency,
                defaultCurrency,
                exchangeRates,
              )
            : gainLossAmount

          allPositionsRaw.push({
            symbol: "",
            name: fund.name,
            portfolioName: fund.portfolio?.name || null,
            assetType: fund.asset_type || null,
            shares: fund.shares || 0,
            price: fund.average_buy_price || 0,
            value: convertedValue, // Use converted value
            originalValue: originalValue, // Keep original for display
            initialInvestment: initialInvestment,
            currency: fund.currency,
            formattedValue: formatCurrency(
              convertedValue,
              locale,
              defaultCurrency,
            ),
            formattedOriginalValue: formatCurrency(
              originalValue,
              locale,
              fund.currency,
            ),
            formattedInitialInvestment: formatCurrency(
              initialInvestment,
              locale,
              fund.currency,
            ),
            type: "FUND",
            change:
              (originalValue / (fund.initial_investment || originalValue || 1) -
                1) *
              100,
            entity: entityPosition.entity?.name,
            source: fund.source,
            isin: fund.isin,
            entryId: fund.id,
            gainLossAmount: convertedGainLoss,
            formattedGainLossAmount:
              initialInvestment > 0 && gainLossAmount !== 0
                ? formatGainLoss(convertedGainLoss, locale, defaultCurrency)
                : undefined,
            infoSheetUrl: fund.info_sheet_url || null,
            fundType: fund.type || null,
            issuer: fund.issuer || null,
          })
        })
      }
    })

  const sortedPositions = allPositionsRaw.sort((a, b) => b.value - a.value)

  // Calculate separate totals for stocks and funds (values are already converted)
  const totalStockValue = sortedPositions
    .filter(pos => pos.type === "STOCK_ETF")
    .reduce((sum, pos) => sum + pos.value, 0)

  const totalFundValue = sortedPositions
    .filter(pos => pos.type === "FUND")
    .reduce((sum, pos) => sum + pos.value, 0)

  // Calculate percentages relative to each asset type's total
  const enrichedPositions = sortedPositions.map((pos, index) => {
    // Values are already converted, no need to convert again
    const convertedValue = pos.value

    // Calculate percentage relative to the specific asset type total
    const relevantTotal =
      pos.type === "STOCK_ETF" ? totalStockValue : totalFundValue
    const percentageOfTotalVariableRent =
      relevantTotal > 0 ? (convertedValue / relevantTotal) * 100 : 0

    return {
      ...pos,
      percentageOfTotalVariableRent,
      percentageOfTotalPortfolio:
        totalDisplayedValue > 0
          ? (convertedValue / totalDisplayedValue) * 100
          : 0,
      id:
        pos.type === "FUND"
          ? `fund-${pos.name}-${pos.entity}-${pos.portfolioName || "default"}-${index}`
          : `${pos.symbol}-stock-${index}-${pos.entity}`,
    }
  })

  // Ensure percentages add up to 100% within each asset type with rounding adjustment
  const stockPositions = enrichedPositions.filter(
    pos => pos.type === "STOCK_ETF",
  )
  const fundPositions = enrichedPositions.filter(pos => pos.type === "FUND")

  // Adjust stock percentages
  if (stockPositions.length > 0 && totalStockValue > 0) {
    let remainingPercentage = 100
    stockPositions.forEach((pos, index) => {
      if (index === stockPositions.length - 1) {
        pos.percentageOfTotalVariableRent = Math.max(0, remainingPercentage)
      } else {
        const roundedPercentage =
          Math.round(pos.percentageOfTotalVariableRent * 100) / 100
        pos.percentageOfTotalVariableRent = roundedPercentage
        remainingPercentage -= roundedPercentage
      }
    })
  }

  // Adjust fund percentages
  if (fundPositions.length > 0 && totalFundValue > 0) {
    let remainingPercentage = 100
    fundPositions.forEach((pos, index) => {
      if (index === fundPositions.length - 1) {
        pos.percentageOfTotalVariableRent = Math.max(0, remainingPercentage)
      } else {
        const roundedPercentage =
          Math.round(pos.percentageOfTotalVariableRent * 100) / 100
        pos.percentageOfTotalVariableRent = roundedPercentage
        remainingPercentage -= roundedPercentage
      }
    })
  }

  return enrichedPositions
}

type AggregatedCrypto = {
  key: string
  symbol: string
  name: string
  amount: number
  value: number
  currency: string
  type: "CRYPTO" | "CRYPTO_TOKEN"
  initialInvestment: number
  entities: Set<string>
  addresses: Set<string>
}

export const getCryptoPositions = (
  positionsData: EntitiesPosition | null,
  locale: string,
  defaultCurrency: string,
  exchangeRates: ExchangeRates,
  labels?: { unknown: string; unknownToken: string },
): CryptoPosition[] => {
  if (!positionsData || !positionsData.positions) return []

  // Calculate total value of only displayed asset types for the percentage bars
  const totalDisplayedValue = getTotalDisplayedAssets(
    positionsData,
    defaultCurrency,
    exchangeRates,
  )

  const cryptoAggregation: Record<string, AggregatedCrypto> = {}

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          const entityName =
            entityPosition.entity?.name || labels?.unknown || ""
          const assets = getWalletAssets(wallet)

          assets.forEach(asset => {
            // Same admission rule as getWalletAssets: registry-enriched or
            // fetcher-priced (e.g. Zerion, which only carries market_value).
            if (!asset.crypto_asset && asset.market_value == null) {
              return
            }
            const symbol = asset.symbol?.toUpperCase()
            const cryptoSymbol =
              asset.crypto_asset?.symbol?.toUpperCase() || symbol || ""
            const tokenAddress = asset.contract_address?.toLowerCase()

            const value = calculateCryptoAssetValue(
              asset,
              defaultCurrency,
              exchangeRates,
            )
            if (value <= 0) {
              return
            }

            const initialInvestmentValue =
              calculateCryptoAssetInitialInvestment(
                asset,
                defaultCurrency,
                exchangeRates,
              )
            const investedContribution =
              initialInvestmentValue > 0 ? initialInvestmentValue : value

            const isToken =
              asset.type === CryptoCurrencyType.TOKEN ||
              Boolean(asset.contract_address)
            const tokenKey =
              tokenAddress ??
              asset.crypto_asset?.id?.toLowerCase() ??
              symbol?.toLowerCase()
            if (isToken && !tokenKey) {
              return
            }

            if (!isToken && !cryptoSymbol) {
              return
            }

            const aggregationKey = isToken
              ? `token:${tokenKey}`
              : `native:${cryptoSymbol}`

            if (!cryptoAggregation[aggregationKey]) {
              cryptoAggregation[aggregationKey] = {
                key: aggregationKey,
                symbol: cryptoSymbol || tokenKey?.toUpperCase() || "",
                name:
                  asset.crypto_asset?.name ||
                  asset.name ||
                  (isToken
                    ? cryptoSymbol ||
                      tokenKey?.toUpperCase() ||
                      labels?.unknownToken ||
                      ""
                    : cryptoSymbol || labels?.unknown || ""),
                amount: 0,
                value: 0,
                currency: defaultCurrency,
                type: isToken ? "CRYPTO_TOKEN" : "CRYPTO",
                initialInvestment: 0,
                entities: new Set<string>(),
                addresses: new Set<string>(),
              }
            }

            const aggregation = cryptoAggregation[aggregationKey]
            aggregation.amount += asset.amount || 0
            aggregation.value += value
            aggregation.initialInvestment += investedContribution
            aggregation.entities.add(entityName)
            const addresses = wallet.addresses ?? []
            addresses.forEach(address => {
              if (address) {
                aggregation.addresses.add(address)
              }
            })
          })
        })
      }
    })

  const aggregatedValues = Object.values(cryptoAggregation)

  const allCryptoPositions = aggregatedValues.map((crypto, index) => {
    const value = crypto.value
    const change =
      crypto.initialInvestment > 0
        ? ((value - crypto.initialInvestment) / crypto.initialInvestment) * 100
        : 0

    const entitiesArray = Array.from(crypto.entities) as string[]
    const name = crypto.name || crypto.symbol
    const sanitizedKey = crypto.key.replace(/[^a-z0-9]+/gi, "-")

    return {
      symbol: crypto.symbol,
      name,
      address: Array.from(crypto.addresses).join(", "),
      amount: crypto.amount,
      price: crypto.amount > 0 ? value / crypto.amount : 0,
      value,
      initialInvestment: crypto.initialInvestment,
      currency: defaultCurrency,
      formattedValue: formatCurrency(
        value,
        locale,
        defaultCurrency,
        defaultCurrency,
      ),
      formattedInitialInvestment: crypto.initialInvestment
        ? formatCurrency(
            crypto.initialInvestment,
            locale,
            defaultCurrency,
            defaultCurrency,
          )
        : undefined,
      type: crypto.type,
      change,
      entities: entitiesArray,
      showEntityBadge: crypto.type === "CRYPTO_TOKEN",
      percentageOfTotalVariableRent: 0,
      percentageOfTotalPortfolio:
        totalDisplayedValue > 0 ? (value / totalDisplayedValue) * 100 : 0,
      id: `crypto-${sanitizedKey}-${index}`,
    }
  })

  const sortedCryptoPositions = allCryptoPositions.sort(
    (a, b) => b.value - a.value,
  )

  // Calculate total crypto value for percentage calculation
  const totalCryptoValue = sortedCryptoPositions.reduce(
    (sum, pos) => sum + pos.value,
    0,
  )

  // Calculate percentages relative to crypto total, not all assets
  sortedCryptoPositions.forEach(pos => {
    pos.percentageOfTotalVariableRent =
      totalCryptoValue > 0 ? (pos.value / totalCryptoValue) * 100 : 0
  })

  // Ensure percentages add up to 100% with rounding adjustment
  if (sortedCryptoPositions.length > 0 && totalCryptoValue > 0) {
    let remainingPercentage = 100

    sortedCryptoPositions.forEach((pos, index) => {
      if (index === sortedCryptoPositions.length - 1) {
        pos.percentageOfTotalVariableRent = Math.max(0, remainingPercentage)
      } else {
        const roundedPercentage =
          Math.round(pos.percentageOfTotalVariableRent * 100) / 100
        pos.percentageOfTotalVariableRent = roundedPercentage
        remainingPercentage -= roundedPercentage
      }
    })
  }

  return sortedCryptoPositions
}

export const getCommodityPositions = (
  positionsData: EntitiesPosition | null,
  locale: string,
  defaultCurrency: string,
  exchangeRates: ExchangeRates,
  settings: { general: { defaultCommodityWeightUnit: string } },
  labels?: { unknown: string },
): CommodityPosition[] => {
  if (!positionsData || !positionsData.positions) return []

  // Calculate total value of only displayed asset types for the percentage bars
  const totalDisplayedValue = getTotalDisplayedAssets(
    positionsData,
    defaultCurrency,
    exchangeRates,
  )

  const commodityAggregation: Record<string, any> = {}

  // Process commodities
  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      const entityName = entityPosition.entity?.name || labels?.unknown || ""
      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        commodityProduct.entries.forEach((commodity: any) => {
          const commoditySymbol =
            COMMODITY_SYMBOLS[commodity.type as CommodityType]
          const convertedValue = calculateCommodityValue(
            commodity.amount,
            commoditySymbol,
            defaultCurrency,
            exchangeRates,
            commodity.unit,
          )

          if (convertedValue > 0) {
            const symbol = commodity.type
            const key = `${symbol}-${entityName}`

            const convertedInitialInvestment =
              commodity.initial_investment &&
              exchangeRates &&
              commodity.currency
                ? convertCurrency(
                    commodity.initial_investment,
                    commodity.currency,
                    defaultCurrency,
                    exchangeRates,
                  )
                : commodity.initial_investment || convertedValue

            if (!commodityAggregation[key]) {
              commodityAggregation[key] = {
                symbol: symbol,
                name: commodity.name,
                type: commodity.type,
                // Store amounts by unit to preserve precision
                amountsByUnit: {},
                value: 0,
                currency: defaultCurrency,
                entities: new Set([entityName]),
                initialInvestment: 0,
              }
            }

            // Aggregate amounts by their original unit
            const unit = commodity.unit
            if (!commodityAggregation[key].amountsByUnit[unit]) {
              commodityAggregation[key].amountsByUnit[unit] = 0
            }
            commodityAggregation[key].amountsByUnit[unit] +=
              commodity.amount || 0

            commodityAggregation[key].value += convertedValue
            commodityAggregation[key].initialInvestment +=
              convertedInitialInvestment
          }
        })
      }
    })

  const allCommodityPositions = Object.keys(commodityAggregation).map(
    (key, index) => {
      const commodity = commodityAggregation[key]
      const entities = Array.from(commodity.entities) as string[]
      const value = commodity.value
      const initialInvestment = commodity.initialInvestment
      const change =
        initialInvestment > 0
          ? ((value - initialInvestment) / initialInvestment) * 100
          : 0

      // Calculate total amount in user's preferred display unit
      const displayUnit = settings.general
        .defaultCommodityWeightUnit as WeightUnit
      let totalDisplayAmount = 0

      // Convert each unit's amount to display unit and sum
      Object.keys(commodity.amountsByUnit).forEach(unit => {
        const amountInThisUnit = commodity.amountsByUnit[unit]
        const convertedAmount = convertWeight(
          amountInThisUnit,
          unit as WeightUnit,
          displayUnit,
        )
        totalDisplayAmount += convertedAmount
      })

      // Calculate price per display unit correctly
      const commoditySymbol = COMMODITY_SYMBOLS[commodity.type as CommodityType]
      const pricePerTroyOunce =
        exchangeRates[defaultCurrency] &&
        exchangeRates[defaultCurrency][commoditySymbol]
          ? 1 / exchangeRates[defaultCurrency][commoditySymbol]
          : 0

      // Convert price to display unit
      const pricePerDisplayUnit =
        displayUnit === WeightUnit.TROY_OUNCE
          ? pricePerTroyOunce
          : pricePerTroyOunce *
            WEIGHT_CONVERSIONS[WeightUnit.TROY_OUNCE][displayUnit]

      return {
        symbol: commodity.symbol,
        name: commodity.name,
        type: commodity.type,
        amount: totalDisplayAmount,
        unit: displayUnit,
        price: pricePerDisplayUnit,
        value: value,
        initialInvestment: initialInvestment,
        currency: commodity.currency,
        formattedValue: formatCurrency(value, locale, defaultCurrency),
        formattedInitialInvestment: initialInvestment
          ? formatCurrency(initialInvestment, locale, commodity.currency)
          : undefined,
        change: change,
        entities: entities,
        showEntityBadge: entities.length > 1,
        percentageOfTotalVariableRent: 0, // Will be calculated below
        percentageOfTotalPortfolio:
          totalDisplayedValue > 0 ? (value / totalDisplayedValue) * 100 : 0,
        id: `commodity-${commodity.symbol}-${entities.join("-")}-${index}`,
      }
    },
  )

  const sortedCommodityPositions = allCommodityPositions.sort(
    (a, b) => b.value - a.value,
  )

  // Calculate total commodity value for percentage calculation
  const totalCommodityValue = sortedCommodityPositions.reduce(
    (sum, pos) => sum + pos.value,
    0,
  )

  // Calculate percentages relative to commodity total, not all assets
  sortedCommodityPositions.forEach(pos => {
    pos.percentageOfTotalVariableRent =
      totalCommodityValue > 0 ? (pos.value / totalCommodityValue) * 100 : 0
  })

  // Ensure percentages add up to 100% with rounding adjustment
  if (sortedCommodityPositions.length > 0 && totalCommodityValue > 0) {
    let remainingPercentage = 100

    sortedCommodityPositions.forEach((pos, index) => {
      if (index === sortedCommodityPositions.length - 1) {
        pos.percentageOfTotalVariableRent = Math.max(0, remainingPercentage)
      } else {
        const roundedPercentage =
          Math.round(pos.percentageOfTotalVariableRent * 100) / 100
        pos.percentageOfTotalVariableRent = roundedPercentage
        remainingPercentage -= roundedPercentage
      }
    })
  }

  return sortedCommodityPositions
}

export const getRecentTransactions = (
  transactions: TransactionsResult | null,
  locale: string,
  defaultCurrency: string,
): Record<string, GroupedTransaction[]> => {
  if (!transactions || !transactions.transactions) return {}

  const groupedTxs: Record<string, GroupedTransaction[]> = {}

  transactions.transactions
    // Filter out internal switch operations (not user-facing)
    .filter(
      tx => tx.type !== TxType.SWITCH_FROM && tx.type !== TxType.SWITCH_TO,
    )
    .map(tx => {
      const displayAmount = getTransactionDisplayAmount(
        tx.amount,
        tx.net_amount,
      )

      return {
        date: tx.date,
        description: tx.name,
        amount: tx.amount,
        currency: tx.currency,
        formattedAmount: formatCurrency(
          Math.abs(displayAmount),
          locale,
          defaultCurrency,
          tx.currency,
        ),
        type: tx.type,
        product_type: tx.product_type,
        displayType: getTransactionDisplayType(tx.type, displayAmount),
        displaySign: getTransactionDisplaySign(tx.type, displayAmount),
        receivedUnits: getReceivedUnits(tx as any, locale),
        entity: tx.entity.name,
      }
    })
    .forEach(tx => {
      const dateKey = formatDate(tx.date, locale)
      if (!groupedTxs[dateKey]) {
        groupedTxs[dateKey] = []
      }
      groupedTxs[dateKey].push(tx)
    })

  const sortedDates = Object.keys(groupedTxs).sort((a, b) => {
    const dateA = new Date(a.split("/").reverse().join("-"))
    const dateB = new Date(b.split("/").reverse().join("-"))
    return dateB.getTime() - dateA.getTime()
  })

  const sortedGroupedTxs: Record<string, GroupedTransaction[]> = {}
  sortedDates.forEach(date => {
    sortedGroupedTxs[date] = groupedTxs[date]
  })

  return sortedGroupedTxs
}

export const getDaysStatus = (
  dateString: string,
  t: any,
  extendedMaturity?: string | null,
  referenceDate?: Date | null,
) => {
  const today = referenceDate ? new Date(referenceDate) : new Date()
  today.setHours(0, 0, 0, 0)

  const parseDate = (value?: string | null) => {
    if (!value) return null
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return null
    date.setHours(0, 0, 0, 0)
    return date
  }

  const baseDate = parseDate(dateString)
  if (!baseDate) {
    return {
      days: 0,
      isDelayed: false,
      statusText: `0${t.dashboard.daysLeft}`,
      usedExtendedMaturity: false,
    }
  }

  const msPerDay = 1000 * 60 * 60 * 24
  const diffFromToday = (target: Date) =>
    Math.ceil((target.getTime() - today.getTime()) / msPerDay)

  let diffDays = diffFromToday(baseDate)
  let usedExtended = false

  if (diffDays <= 0 && extendedMaturity) {
    const extendedDate = parseDate(extendedMaturity)
    if (extendedDate) {
      diffDays = diffFromToday(extendedDate)
      usedExtended = true
    }
  }

  const isDelayed = diffDays < 0
  const absDiffDays = Math.abs(diffDays)

  return {
    days: absDiffDays,
    isDelayed,
    statusText: `${absDiffDays}${
      isDelayed ? t.dashboard.daysDelay : t.dashboard.daysLeft
    }`,
    usedExtendedMaturity: usedExtended,
  }
}

export const getTotalDisplayedAssets = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!positionsData || !positionsData.positions) return 0

  let total = 0

  Object.values(positionsData.positions)
    .flat()
    .forEach(entityPosition => {
      // Only include FUND, STOCK_ETF, CRYPTO, and COMMODITY
      const fundsProduct = entityPosition.products[ProductType.FUND]
      if (
        fundsProduct &&
        "entries" in fundsProduct &&
        fundsProduct.entries.length > 0
      ) {
        const fundsMarketValue = fundsProduct.entries.reduce(
          (sum: number, fund: any) => {
            const marketValue = fund.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    fund.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        total += fundsMarketValue
      }

      const stocksProduct = entityPosition.products[ProductType.STOCK_ETF]
      if (
        stocksProduct &&
        "entries" in stocksProduct &&
        stocksProduct.entries.length > 0
      ) {
        const stocksMarketValue = stocksProduct.entries.reduce(
          (sum: number, stock: any) => {
            const marketValue = stock.market_value || 0
            const convertedValue =
              targetCurrency && exchangeRates
                ? convertCurrency(
                    marketValue,
                    stock.currency,
                    targetCurrency,
                    exchangeRates,
                  )
                : marketValue
            return sum + convertedValue
          },
          0,
        )
        total += stocksMarketValue
      }

      const cryptoProduct = entityPosition.products[ProductType.CRYPTO]
      if (
        cryptoProduct &&
        "entries" in cryptoProduct &&
        cryptoProduct.entries.length > 0
      ) {
        cryptoProduct.entries.forEach((wallet: CryptoCurrencyWallet) => {
          total += calculateWalletAssetsValue(
            wallet,
            targetCurrency,
            exchangeRates,
          )
        })
      }

      const commodityProduct = entityPosition.products[ProductType.COMMODITY]
      if (
        commodityProduct &&
        "entries" in commodityProduct &&
        commodityProduct.entries.length > 0
      ) {
        commodityProduct.entries.forEach((commodity: any) => {
          const commoditySymbol =
            COMMODITY_SYMBOLS[commodity.type as CommodityType]
          const commodityValue = calculateCommodityValue(
            commodity.amount,
            commoditySymbol,
            targetCurrency,
            exchangeRates,
            commodity.unit,
          )
          total += commodityValue
        })
      }

      const displayedUnderlyingTypes = new Set([
        ProductType.FUND,
        ProductType.STOCK_ETF,
        ProductType.CRYPTO,
        ProductType.COMMODITY,
      ])
      total += sumDerivativeValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
        displayedUnderlyingTypes,
      )
      total += sumMarketForecastValues(
        entityPosition,
        targetCurrency,
        exchangeRates,
      )
    })

  return total
}

export const calculateInvestmentDistribution = (
  positions: any[],
  groupBy: "entity" | "symbol" | "name" = "symbol", // Allow grouping by name as well
): { name: string; value: number; color: string; percentage: number }[] => {
  if (!positions || positions.length === 0) return []

  // Group positions by the specified field
  const grouped = positions.reduce(
    (acc, position) => {
      const key =
        groupBy === "entity"
          ? position.entity
          : groupBy === "name"
            ? position.name || position.symbol
            : position.symbol || position.name
      if (!acc[key]) {
        acc[key] = 0
      }
      acc[key] += position.currentValue || position.value || 0
      return acc
    },
    {} as Record<string, number>,
  )

  // Calculate total value
  const values = Object.values(grouped) as number[]
  const totalValue = values.reduce((sum, value) => sum + value, 0)

  // Convert to chart data format
  const entries = Object.entries(grouped) as [string, number][]
  const data = entries
    .map(([name, value]) => ({
      name,
      value,
      color: "",
      percentage: totalValue > 0 ? (value / totalValue) * 100 : 0,
    }))
    .sort((a, b) => b.value - a.value) // Sort by value descending

  // Assign colors
  const colors = [
    "#3b82f6",
    "#ef4444",
    "#10b981",
    "#f59e0b",
    "#8b5cf6",
    "#06b6d4",
    "#f97316",
    "#84cc16",
    "#ec4899",
    "#6366f1",
    "#14b8a6",
    "#f59e0b",
    "#ef4444",
    "#8b5cf6",
    "#06b6d4",
  ]
  data.forEach((item, index) => {
    // Cycle through colors to avoid undefined when there are more slices than palette length
    item.color = colors[index % colors.length]
  })

  return data
}

export const calculateInvestmentDistributionWithCurrency = (
  positions: any[],
  groupBy: "entity" | "symbol" | "name" = "symbol",
  userCurrency: string,
  exchangeRates: ExchangeRates | null,
): {
  name: string
  value: number
  color: string
  percentage: number
  currency?: string
  convertedValue?: number
  convertedCurrency?: string
}[] => {
  if (!positions || positions.length === 0) return []

  // Group positions by the specified field
  const grouped = positions.reduce(
    (acc, position) => {
      const key =
        groupBy === "entity"
          ? position.entity
          : groupBy === "name"
            ? position.name || position.symbol
            : position.symbol || position.name

      if (!acc[key]) {
        acc[key] = {
          value: 0,
          currency: position.currency,
          convertedValue: 0,
        }
      }

      const positionValue = position.currentValue || position.value || 0
      acc[key].value += positionValue

      // Convert to user currency for comparison
      const convertedValue = convertCurrency(
        positionValue,
        position.currency,
        userCurrency,
        exchangeRates,
      )
      acc[key].convertedValue += convertedValue

      return acc
    },
    {} as Record<
      string,
      { value: number; currency: string; convertedValue: number }
    >,
  )

  // Calculate total value in user currency
  const groupedValues = Object.values(grouped) as {
    value: number
    currency: string
    convertedValue: number
  }[]
  const values = groupedValues.map(item => item.convertedValue)
  const totalValue = values.reduce((sum, value) => sum + value, 0)

  // Convert to chart data format
  const entries = Object.entries(grouped) as [
    string,
    { value: number; currency: string; convertedValue: number },
  ][]
  const data = entries
    .map(([name, item]) => ({
      name,
      value: item.value,
      currency: item.currency,
      convertedValue: item.convertedValue,
      convertedCurrency: userCurrency,
      color: "",
      percentage: totalValue > 0 ? (item.convertedValue / totalValue) * 100 : 0,
    }))
    .sort((a, b) => b.convertedValue - a.convertedValue) // Sort by converted value descending

  // Assign colors
  const colors = [
    "#3b82f6",
    "#ef4444",
    "#10b981",
    "#f59e0b",
    "#8b5cf6",
    "#06b6d4",
    "#f97316",
    "#84cc16",
    "#ec4899",
    "#6366f1",
    "#14b8a6",
    "#f59e0b",
    "#ef4444",
    "#8b5cf6",
    "#06b6d4",
  ]
  data.forEach((item, index) => {
    item.color = colors[index % colors.length]
  })

  return data
}

/**
 * Convert snake_case or SCREAMING_SNAKE_CASE to human-readable format
 */
export const formatSnakeCaseToHuman = (text: string): string => {
  if (!text) return text

  return text
    .toLowerCase()
    .split("_")
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
}

/**
 * Get all entity IDs that have positions for a specific product type
 */
export const getEntitiesWithProductType = (
  positionsData: any,
  productType: ProductType,
): string[] => {
  if (!positionsData?.positions) return []

  const entityIds = new Set<string>()

  // positionsData.positions is an object, not an array
  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      if (entityPosition.products && entityPosition.products[productType]) {
        const product = entityPosition.products[productType]
        // Check if the product has entries and they're not empty
        if (
          product &&
          "entries" in product &&
          product.entries &&
          product.entries.length > 0
        ) {
          entityIds.add(entityPosition.entity.id)
        }
        // Also check for products with total value (like crowdlending)
        else if (
          product &&
          "total" in product &&
          product.total &&
          product.total > 0
        ) {
          entityIds.add(entityPosition.entity.id)
        }
      }
    })

  return Array.from(entityIds)
}

/**
 * Get all available investment types from positions data
 */
export const getAvailableInvestmentTypes = (
  positionsData: any,
): ProductType[] => {
  if (!positionsData?.positions) return []

  const availableTypes = new Set<ProductType>()

  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      if (entityPosition.products) {
        // Check each investment product type
        const investmentTypes = [
          ProductType.STOCK_ETF,
          ProductType.FUND,
          ProductType.DEPOSIT,
          ProductType.FACTORING,
          ProductType.REAL_ESTATE_CF,
          ProductType.ALTERNATIVE,
          ProductType.CRYPTO,
        ]

        investmentTypes.forEach(productType => {
          const product = entityPosition.products[productType]
          if (product) {
            // Check if the product has entries and they're not empty
            if (
              "entries" in product &&
              product.entries &&
              product.entries.length > 0
            ) {
              availableTypes.add(productType)
            }
            // Also check for products with total value (like crowdlending)
            else if ("total" in product && product.total && product.total > 0) {
              availableTypes.add(productType)
            }
          }
        })
      }
    })

  return Array.from(availableTypes)
}

export const calculatePendingEarningsTotal = (
  pendingFlows: PendingFlow[],
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!pendingFlows || pendingFlows.length === 0) return 0

  const now = new Date()

  return pendingFlows
    .filter(flow => flow.status === FlowStatus.ACTIVE)
    .filter(flow => {
      // Only include future or current flows
      if (!flow.date) return true
      const flowDate = new Date(flow.date)
      return flowDate >= now
    })
    .reduce((total, flow) => {
      const amount = flow.amount
      const convertedAmount = convertCurrency(
        amount,
        flow.currency,
        targetCurrency,
        exchangeRates,
      )

      // Add earnings (positive), subtract expenses (negative)
      return flow.flow_type === "EARNING"
        ? total + convertedAmount
        : total - convertedAmount
    }, 0)
}

// Dashboard helpers: centralize computations used by DashboardPage
export interface DashboardOptions {
  includePending: boolean
  includeLoans: boolean
  includeCardExpenses: boolean
  includeRealEstate: boolean
  includeResidences: boolean
}

export const getUnlinkedLoansOutstanding = (
  positionsData: EntitiesPosition | null,
  realEstateList: RealEstate[] | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!positionsData?.positions) return 0

  const linkedHashes = new Set<string>()
  for (const re of realEstateList || []) {
    for (const flow of re.flows || []) {
      if (flow.linked_loan_hash) linkedHashes.add(flow.linked_loan_hash)
    }
  }

  let total = 0
  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      const loansProduct = entityPosition.products?.[ProductType.LOAN]
      if (
        loansProduct &&
        "entries" in loansProduct &&
        loansProduct.entries.length > 0
      ) {
        loansProduct.entries.forEach((loan: Loan) => {
          if (loan.hash && linkedHashes.has(loan.hash)) return
          const outstanding = loan.principal_outstanding || 0
          total += convertCurrency(
            outstanding,
            loan.currency,
            targetCurrency,
            exchangeRates,
          )
        })
      }
    })

  return total
}

export const getTotalCreditCardUsed = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!positionsData?.positions) return 0
  let total = 0
  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      const cardsProduct = entityPosition.products?.[ProductType.CARD]
      if (cardsProduct?.entries) {
        cardsProduct.entries.forEach((card: Card) => {
          if (card.type !== CardType.CREDIT) return
          total += convertCurrency(
            card.used || 0,
            card.currency,
            targetCurrency,
            exchangeRates,
          )
        })
      }
    })
  return total
}

export const getTotalCreditDrawn = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!positionsData?.positions) return 0
  let total = 0
  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      const creditsProduct = entityPosition.products?.[ProductType.CREDIT] as
        Credits | undefined
      if (creditsProduct?.entries) {
        creditsProduct.entries.forEach((credit: any) => {
          total += convertCurrency(
            credit.drawn_amount || 0,
            credit.currency,
            targetCurrency,
            exchangeRates,
          )
        })
      }
    })
  return total
}

// Sum of all account balances (CHECKING/SAVINGS/etc.) across entities
export const getTotalCash = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!positionsData?.positions) return 0
  let total = 0
  Object.values(positionsData.positions)
    .flat()
    .forEach((entityPosition: any) => {
      const accountsProduct = entityPosition.products?.[ProductType.ACCOUNT]
      if (accountsProduct?.entries) {
        accountsProduct.entries.forEach((acc: any) => {
          const amt = acc.total || 0
          total += convertCurrency(
            amt,
            acc.currency,
            targetCurrency,
            exchangeRates,
          )
        })
      }
    })
  return total
}

export const getRealEstateInitialInvestmentTotal = (
  realEstateList: RealEstate[] | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number => {
  if (!realEstateList || realEstateList.length === 0) return 0

  return realEstateList.reduce((sum, re) => {
    const purchasePrice = re.purchase_info?.price ?? 0
    const purchaseExpenses = (re.purchase_info?.expenses || []).reduce(
      (expenseSum, expense) => expenseSum + (expense.amount ?? 0),
      0,
    )

    const financedAmount = (re.flows || [])
      .filter(flow => flow.flow_subtype === RealEstateFlowSubtype.LOAN)
      .reduce((loanSum, flow) => {
        const payload = flow.payload as LoanPayload | undefined
        const loanValue =
          payload?.loan_amount != null
            ? payload.loan_amount
            : (payload?.principal_outstanding ?? 0)
        return loanSum + (loanValue || 0)
      }, 0)

    const invested = Math.max(
      purchasePrice + purchaseExpenses - financedAmount,
      0,
    )
    const converted = convertCurrency(
      invested,
      re.currency,
      targetCurrency,
      exchangeRates,
    )
    return sum + converted
  }, 0)
}

// Without analysis (no exchange rate for some of its loans) the debt is taken
// as if it were in the currency of the property.
const getRealEstateEquity = (realEstate: RealEstate): number =>
  realEstate.analysis?.equity ??
  (realEstate.valuation_info?.estimated_market_value || 0) -
    (realEstate.flows || [])
      .filter(flow => flow.flow_subtype === RealEstateFlowSubtype.LOAN)
      .reduce(
        (debt, flow) =>
          debt + ((flow.payload as LoanPayload)?.principal_outstanding || 0),
        0,
      )

export const getRealEstateOwnedEquityTotal = (
  realEstateList: RealEstate[] | undefined,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
): number =>
  (realEstateList || []).reduce(
    (sum, re) =>
      sum +
      convertCurrency(
        getRealEstateEquity(re),
        re.currency,
        targetCurrency,
        exchangeRates,
      ),
    0,
  )

export const computeAdjustedKpis = (
  positionsData: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows: PendingFlow[],
  realEstateList: RealEstate[] | undefined,
  options: DashboardOptions,
): {
  adjustedTotalAssets: number
  adjustedInvestedAmount: number
  investmentTotalAssets: number
  investmentInvestedAmount: number
} => {
  const baseTotalAssets = getTotalAssets(
    positionsData,
    targetCurrency,
    exchangeRates,
    options.includePending ? pendingFlows : ([] as PendingFlow[]),
  )
  const baseInvestedAmount = getTotalInvestedAmount(
    positionsData,
    targetCurrency,
    exchangeRates,
    options.includePending ? pendingFlows : ([] as PendingFlow[]),
  )

  const filteredRealEstateList = options.includeRealEstate
    ? options.includeResidences
      ? realEstateList
      : (realEstateList || []).filter(re => !re.basic_info?.is_residence)
    : []

  const equity = options.includeRealEstate
    ? getRealEstateOwnedEquityTotal(
        filteredRealEstateList,
        targetCurrency,
        exchangeRates,
      )
    : 0
  const realEstateInitialInvestment = options.includeRealEstate
    ? getRealEstateInitialInvestmentTotal(
        filteredRealEstateList,
        targetCurrency,
        exchangeRates,
      )
    : 0
  const cardUsed = options.includeCardExpenses
    ? getTotalCreditCardUsed(positionsData, targetCurrency, exchangeRates)
    : 0
  const loansOutstanding = options.includeLoans
    ? getUnlinkedLoansOutstanding(
        positionsData,
        realEstateList,
        targetCurrency,
        exchangeRates,
      )
    : 0
  const creditDrawn = options.includeLoans
    ? getTotalCreditDrawn(positionsData, targetCurrency, exchangeRates)
    : 0

  return {
    adjustedTotalAssets:
      baseTotalAssets + equity - cardUsed - loansOutstanding - creditDrawn,
    adjustedInvestedAmount:
      baseInvestedAmount + realEstateInitialInvestment - cardUsed,
    investmentTotalAssets: baseTotalAssets + equity,
    investmentInvestedAmount: baseInvestedAmount + realEstateInitialInvestment,
  }
}

// Forecast KPIs: derive projected total assets and invested amount (which can grow due to automatic contributions)
// forecastPositionsData: usually forecastResult.positions.positions wrapped like EntitiesPosition
// forecastRealEstate: list with equity_at_target and equity_now (we only care about equity_at_target)
// We treat invested amount in forecast as: current invested (adjusted) + net new contributions implied by forecast growth.
// If the forecast positions already embed the contributions into their initial_investment fields, we re-calc invested from forecast snapshot directly instead of adding delta.
export const computeForecastKpis = (
  currentPositions: EntitiesPosition | null,
  forecastPositions: EntitiesPosition | null,
  targetCurrency: string,
  exchangeRates: ExchangeRates,
  pendingFlows: PendingFlow[],
  realEstateList: RealEstate[] | undefined,
  forecastRealEstate: RealEstateEquityForecast[] | undefined,
  options: DashboardOptions,
): {
  projectedTotalAssets: number
  projectedInvestedAmount: number
  projectedInvestmentTotalAssets: number
  projectedInvestmentInvestedAmount: number
  currentInvestedBase: number
} => {
  // Base (today) invested amount using existing helper including optional equity & card adjustments
  const base = computeAdjustedKpis(
    currentPositions,
    targetCurrency,
    exchangeRates,
    pendingFlows,
    realEstateList,
    options,
  )

  // Projected total assets: recompute total assets from forecast snapshot then add projected real estate equity
  const projectedCoreTotal = getTotalAssets(
    forecastPositions,
    targetCurrency,
    exchangeRates,
    options.includePending ? pendingFlows : ([] as PendingFlow[]),
  )

  const filteredRealEstateList = options.includeRealEstate
    ? options.includeResidences
      ? realEstateList
      : (realEstateList || []).filter(re => !re.basic_info?.is_residence)
    : []

  const filteredForecastRealEstate = options.includeRealEstate
    ? options.includeResidences
      ? forecastRealEstate
      : (forecastRealEstate || []).filter(re => {
          // Need to cross-check original realEstateList to know if it's a residence
          const original = (realEstateList || []).find(o => o.id === re.id)
          return !original?.basic_info?.is_residence
        })
    : []

  const projectedEquity = options.includeRealEstate
    ? (filteredForecastRealEstate || []).reduce(
        (sum, re) =>
          sum +
          convertCurrency(
            re.equity_at_target || 0,
            re.currency,
            targetCurrency,
            exchangeRates,
          ),
        0,
      )
    : 0

  const realEstateInitialInvestment = options.includeRealEstate
    ? getRealEstateInitialInvestmentTotal(
        filteredRealEstateList,
        targetCurrency,
        exchangeRates,
      )
    : 0

  const cardUsed = options.includeCardExpenses
    ? getTotalCreditCardUsed(forecastPositions, targetCurrency, exchangeRates)
    : 0
  const loansOutstanding = options.includeLoans
    ? getUnlinkedLoansOutstanding(
        forecastPositions,
        realEstateList,
        targetCurrency,
        exchangeRates,
      )
    : 0
  const creditDrawn = options.includeLoans
    ? getTotalCreditDrawn(currentPositions, targetCurrency, exchangeRates)
    : 0

  // Recalculate invested from forecast snapshot so that automatic contributions reflected in new initial_investment numbers are captured.
  const projectedInvestedRaw = getTotalInvestedAmount(
    forecastPositions,
    targetCurrency,
    exchangeRates,
    options.includePending ? pendingFlows : ([] as PendingFlow[]),
  )

  // Add projected equity (considered part of invested capital for consistency with base helper) and subtract card used similar to base logic
  const projectedInvestedAmount =
    projectedInvestedRaw + realEstateInitialInvestment - cardUsed

  const projectedTotalAssets =
    projectedCoreTotal +
    projectedEquity -
    cardUsed -
    loansOutstanding -
    creditDrawn

  return {
    projectedTotalAssets,
    projectedInvestedAmount,
    projectedInvestmentTotalAssets: projectedCoreTotal + projectedEquity,
    projectedInvestmentInvestedAmount:
      projectedInvestedRaw + realEstateInitialInvestment,
    currentInvestedBase: base.adjustedInvestedAmount,
  }
}
