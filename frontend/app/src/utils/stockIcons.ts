const STOCK_ICONS_URL = "https://static.finanze.me/icons/ticker"

/** Where to look for the logo of a company, best first: its ISIN, then its ticker. */
export function getStockIconUrls(
  isin?: string | null,
  ticker?: string | null,
): string[] {
  return [isin?.trim(), ticker?.split(".")[0]?.trim()]
    .filter((code): code is string => Boolean(code))
    .map(code => `${STOCK_ICONS_URL}/${encodeURIComponent(code)}.png`)
}
