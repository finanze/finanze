import type { CryptoAsset } from "@/types/position"

export interface CryptoUnitPrice {
  price: number
  currency: string
}

/** The price of a coin in the preferred currency, or in the closest one the
 * provider gave it in, always with the currency it is actually in. */
export function cryptoUnitPrice(
  prices: Record<string, number> | null | undefined,
  preferredCurrency: string | null | undefined,
): CryptoUnitPrice | null {
  const byCurrency = new Map(
    Object.entries(prices ?? {})
      .filter(([, price]) => price != null)
      .map(([currency, price]) => [currency.toUpperCase(), price]),
  )
  const currency = [
    (preferredCurrency || "").toUpperCase(),
    "USD",
    "EUR",
    ...byCurrency.keys(),
  ].find(candidate => byCurrency.has(candidate))
  return currency
    ? { price: byCurrency.get(currency) as number, currency }
    : null
}

/** Which provider knows the coin, and by which id. */
export function cryptoAssetIdentity(
  asset: CryptoAsset | null | undefined,
): { provider: string; providerId: string } | null {
  const known = Object.entries(asset?.external_ids ?? {}).find(([, id]) => id)
  return known ? { provider: known[0], providerId: known[1] } : null
}
