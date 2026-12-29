import { appConsole } from "@/lib/capacitor/appConsole"

const YF_BASE = "https://query2.finance.yahoo.com"
const USER_AGENT =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

let _crumb: string | null = null

async function ensureCrumb(): Promise<string> {
  if (_crumb) return _crumb

  try {
    await fetch("https://fc.yahoo.com", {
      headers: { "User-Agent": USER_AGENT },
      credentials: "include",
      redirect: "follow",
    })
  } catch {
    // Expected to fail — we only need the cookies it sets
  }

  const res = await fetch(`${YF_BASE}/v1/test/getcrumb`, {
    headers: { "User-Agent": USER_AGENT },
    credentials: "include",
  })

  if (!res.ok) throw new Error(`Crumb request failed: ${res.status}`)
  _crumb = await res.text()
  return _crumb
}

function resetCrumb() {
  _crumb = null
}

async function yfSearch(
  query: string,
  quotesCount = 15,
): Promise<{ quotes: any[] }> {
  const params = new URLSearchParams({
    q: query,
    quotesCount: String(quotesCount),
    newsCount: "0",
    enableFuzzyQuery: "false",
    quotesQueryId: "tss_match_phrase_query",
  })

  const res = await fetch(`${YF_BASE}/v1/finance/search?${params}`, {
    headers: { "User-Agent": USER_AGENT },
  })

  if (!res.ok) throw new Error(`Search failed: ${res.status}`)
  return res.json()
}

async function yfQuote(symbols: string[]): Promise<any[]> {
  const crumb = await ensureCrumb()
  const params = new URLSearchParams({
    symbols: symbols.join(","),
    crumb,
  })

  const res = await fetch(`${YF_BASE}/v7/finance/quote?${params}`, {
    headers: { "User-Agent": USER_AGENT },
    credentials: "include",
  })

  if (!res.ok) {
    if (res.status === 401) {
      resetCrumb()
      throw new Error("Crumb expired, retry needed")
    }
    throw new Error(`Quote failed: ${res.status}`)
  }

  const data = await res.json()
  return data.quoteResponse?.result ?? []
}

/** Yahoo answered that it has nothing, which is not failing to ask it. */
class NoQuoteSummaryError extends Error {}

async function yfQuoteSummary(symbol: string, modules: string[]): Promise<any> {
  const crumb = await ensureCrumb()
  const params = new URLSearchParams({
    modules: modules.join(","),
    crumb,
  })

  const res = await fetch(
    `${YF_BASE}/v10/finance/quoteSummary/${encodeURIComponent(symbol)}?${params}`,
    {
      headers: { "User-Agent": USER_AGENT },
      credentials: "include",
    },
  )

  if (!res.ok) {
    if (res.status === 401) {
      resetCrumb()
      throw new Error("Crumb expired, retry needed")
    }
    const answer = await res.json().catch(() => null)
    if (res.status === 404 && answer?.quoteSummary?.error) {
      throw new NoQuoteSummaryError(symbol)
    }
    throw new Error(`QuoteSummary failed: ${res.status}`)
  }

  const data = await res.json()
  const result = data.quoteSummary?.result?.[0]
  if (!result) throw new NoQuoteSummaryError(`No data for ${symbol}`)
  return result
}

function mapQuoteType(
  instrumentType: string,
): "EQUITY" | "ETF" | "MUTUALFUND" | undefined {
  switch (instrumentType) {
    case "STOCK":
      return "EQUITY"
    case "ETF":
      return "ETF"
    case "MUTUAL_FUND":
      return "MUTUALFUND"
    default:
      return undefined
  }
}

function reverseMapQuoteType(
  quoteType: string | undefined,
): string | undefined {
  if (!quoteType) return undefined
  switch (quoteType.toUpperCase()) {
    case "EQUITY":
      return "STOCK"
    case "ETF":
      return "ETF"
    case "MUTUALFUND":
    case "FUND":
      return "MUTUAL_FUND"
    default:
      return undefined
  }
}

async function lookup(query: string, instrumentType: string): Promise<string> {
  try {
    const searchResult = await yfSearch(query, 15)
    const targetQuoteType = mapQuoteType(instrumentType)

    const filtered = (searchResult.quotes ?? []).filter((q: any) => {
      if (!q.symbol) return false
      if (!targetQuoteType) return true
      if (targetQuoteType === "MUTUALFUND") return true
      return q.quoteType === targetQuoteType
    })

    const results = filtered.map((q: any) => ({
      symbol: String(q.symbol),
      name: String(q.longname || q.shortname || q.symbol),
      exchange: String(q.exchDisp || q.exchange || "") || null,
      quoteType: reverseMapQuoteType(q.quoteType),
    }))

    const enriched = await enrichWithQuotes(results)
    return JSON.stringify(enriched)
  } catch (error) {
    appConsole.error("[YahooFinanceBridge] lookup failed", error)
    return JSON.stringify([])
  }
}

async function enrichWithQuotes(
  results: Array<{
    symbol: string
    name: string
    exchange: string | null
    quoteType: string | undefined
  }>,
): Promise<
  Array<{
    symbol: string
    name: string
    exchange: string | null
    quoteType: string | undefined
    currency: string | null
    price: number | null
  }>
> {
  if (results.length === 0) return []

  try {
    const symbols = results.map(r => r.symbol)
    const quotes = await yfQuote(symbols)
    const quoteMap = new Map<string, any>()
    for (const q of quotes) {
      quoteMap.set(q.symbol, q)
    }

    return results.map(r => {
      const q = quoteMap.get(r.symbol)
      return {
        ...r,
        currency: q?.currency ?? null,
        price: q?.regularMarketPrice ?? null,
      }
    })
  } catch (error) {
    appConsole.warn("[YahooFinanceBridge] quote enrichment failed", error)
    return results.map(r => ({ ...r, currency: null, price: null }))
  }
}

async function getInstrumentInfo(
  query: string,
  instrumentType: string,
): Promise<string> {
  try {
    const symbol = await resolveSymbol(query, instrumentType)
    if (!symbol) return JSON.stringify(null)

    const summary = await yfQuoteSummary(symbol, [
      "price",
      "quoteType",
      "summaryDetail",
    ])

    const price = summary.price
    if (!price) return JSON.stringify(null)

    const marketPrice =
      price.regularMarketPrice?.raw ?? price.regularMarketPrice
    const currency = price.currency
    const name = price.longName || price.shortName || symbol

    if (marketPrice === undefined || !currency) {
      return JSON.stringify(null)
    }

    const resolvedType =
      reverseMapQuoteType(price.quoteType) ||
      reverseMapQuoteType(summary.quoteType?.quoteType) ||
      instrumentType

    return JSON.stringify({
      name,
      currency,
      type: resolvedType,
      price: marketPrice,
      symbol,
    })
  } catch (error) {
    appConsole.error("[YahooFinanceBridge] getInstrumentInfo failed", error)
    return JSON.stringify(null)
  }
}

async function resolveSymbol(
  query: string,
  instrumentType: string,
): Promise<string | null> {
  if (!query) return null

  try {
    const searchResult = await yfSearch(query, 5)
    const targetQuoteType = mapQuoteType(instrumentType)

    for (const q of searchResult.quotes ?? []) {
      if (!q.symbol) continue
      if (!targetQuoteType) return String(q.symbol)
      if (q.quoteType === targetQuoteType) return String(q.symbol)
    }

    return query
  } catch {
    return query
  }
}

/** Yahoo answered that it has no prices, which is not failing to ask it. */
class NoChartDataError extends Error {}

async function yfChart(
  symbol: string,
  fromDate: string,
  toDate: string,
): Promise<{
  points: Array<{ date: string; price: number }>
  currency: string | null
  splits: Array<{ date: string; ratio: number }>
  dividends: Array<{ date: string; amount: number; currency: string | null }>
}> {
  const period1 = Math.floor(new Date(`${fromDate}T00:00:00Z`).getTime() / 1000)
  const period2 = Math.floor(new Date(`${toDate}T00:00:00Z`).getTime() / 1000)
  const params = new URLSearchParams({
    period1: String(period1),
    period2: String(period2),
    interval: "1d",
    events: "div,splits",
  })

  const res = await fetch(
    `${YF_BASE}/v8/finance/chart/${encodeURIComponent(symbol)}?${params}`,
    { headers: { "User-Agent": USER_AGENT }, credentials: "include" },
  )
  if (res.status === 404 || res.status === 400) {
    const answer = await res.json().catch(() => null)
    if (answer?.chart?.error) throw new NoChartDataError(symbol)
  }
  if (!res.ok) throw new Error(`Chart failed: ${res.status}`)

  const data = await res.json()
  if (data.chart?.error) throw new Error("Chart provider returned an error")
  const result = data.chart?.result?.[0]
  if (!result) return { points: [], currency: null, splits: [], dividends: [] }

  const timestamps: number[] = result.timestamp ?? []
  const closes: Array<number | null> =
    result.indicators?.quote?.[0]?.close ?? []
  const currency: string | null = result.meta?.currency ?? null

  const points: Array<{ date: string; price: number }> = []
  for (let i = 0; i < timestamps.length; i++) {
    const close = closes[i]
    if (close === null || close === undefined) continue
    points.push({
      date: new Date(timestamps[i] * 1000).toISOString().slice(0, 10),
      price: close,
    })
  }

  const splits: Array<{ date: string; ratio: number }> = []
  const splitEvents = result.events?.splits ?? {}
  for (const key of Object.keys(splitEvents)) {
    const ev = splitEvents[key]
    const numerator = Number(ev?.numerator)
    const denominator = Number(ev?.denominator)
    if (!numerator || !denominator) continue
    splits.push({
      date: new Date(Number(ev.date) * 1000).toISOString().slice(0, 10),
      ratio: numerator / denominator,
    })
  }

  // the day in the exchange, which in UTC can be the one before
  const offset = Number(result.meta?.gmtoffset) || 0
  const dividends: Array<{
    date: string
    amount: number
    currency: string | null
  }> = []
  for (const ev of Object.values<any>(result.events?.dividends ?? {})) {
    const amount = Number(ev?.amount)
    if (!amount || !ev?.date) continue
    dividends.push({
      date: new Date((Number(ev.date) + offset) * 1000)
        .toISOString()
        .slice(0, 10),
      amount,
      currency: ev.currency || null,
    })
  }

  return { points, currency, splits, dividends }
}

/** The prices of a listing, or null when Yahoo could not be asked. */
async function getHistory(
  symbol: string,
  fromDate: string,
  toDate: string,
): Promise<string> {
  try {
    const { points, currency } = await yfChart(symbol, fromDate, toDate)
    return JSON.stringify({ points, currency })
  } catch (error) {
    if (error instanceof NoChartDataError) {
      return JSON.stringify({ points: [], currency: null })
    }
    appConsole.warn("[YahooFinanceBridge] getHistory failed", symbol, error)
    return JSON.stringify(null)
  }
}

async function getSplits(
  symbol: string,
  fromDate: string,
  toDate: string,
): Promise<string> {
  try {
    const { splits } = await yfChart(symbol, fromDate, toDate)
    return JSON.stringify(splits)
  } catch (error) {
    appConsole.warn("[YahooFinanceBridge] getSplits failed", symbol, error)
    return JSON.stringify(null)
  }
}

/** The dividends of a listing and the splits that adjust them, or null when
 * Yahoo could not be asked. */
async function getDividends(
  symbol: string,
  fromDate: string,
  toDate: string,
): Promise<string> {
  try {
    const { points, dividends, splits, currency } = await yfChart(
      symbol,
      fromDate,
      toDate,
    )
    return JSON.stringify({
      known: points.length > 0,
      currency,
      dividends,
      splits,
    })
  } catch (error) {
    appConsole.warn("[YahooFinanceBridge] getDividends failed", symbol, error)
    return JSON.stringify(null)
  }
}

/** The country and sector of a company, empty when Yahoo does not know it, or
 * null when it could not be asked. */
async function getProfile(symbol: string): Promise<string> {
  try {
    const { assetProfile } = await yfQuoteSummary(symbol, ["assetProfile"])
    return JSON.stringify({
      country: assetProfile?.country ?? null,
      sector: assetProfile?.sector ?? null,
    })
  } catch (error) {
    if (error instanceof NoQuoteSummaryError) {
      return JSON.stringify({ country: null, sector: null })
    }
    appConsole.warn("[YahooFinanceBridge] getProfile failed", symbol, error)
    return JSON.stringify(null)
  }
}

/** The symbols of an instrument, or null when Yahoo could not be asked. */
async function searchSymbols(
  query: string,
  instrumentType: string,
): Promise<string> {
  try {
    const { quotes } = await yfSearch(query, 15)
    const quoteType = mapQuoteType(instrumentType)
    return JSON.stringify(
      (quotes ?? [])
        .filter(
          (quote: any) =>
            quote.symbol &&
            (quoteType === "MUTUALFUND" || quote.quoteType === quoteType),
        )
        .map((quote: any) => String(quote.symbol)),
    )
  } catch (error) {
    appConsole.warn("[YahooFinanceBridge] searchSymbols failed", query, error)
    return JSON.stringify(null)
  }
}

export const yahooFinanceBridge = {
  lookup,
  getInstrumentInfo,
  getHistory,
  getSplits,
  getDividends,
  searchSymbols,
  getProfile,
}
