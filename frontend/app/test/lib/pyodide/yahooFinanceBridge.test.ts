import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

vi.mock("@/lib/capacitor/appConsole", () => ({
  appConsole: { warn: vi.fn(), error: vi.fn() },
}))

import { yahooFinanceBridge } from "@/lib/pyodide/bridges/yahooFinanceBridge"

describe("yahooFinanceBridge.getSplits", () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal("fetch", fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it.each([
    { numerator: 2, denominator: 1, ratio: 2 },
    { numerator: 1, denominator: 5, ratio: 0.2 },
  ])("returns forward and reverse split ratios", async split => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        chart: {
          result: [
            {
              timestamp: [],
              events: {
                splits: {
                  "1748822400": { date: 1748822400, ...split },
                },
              },
            },
          ],
        },
      }),
    })

    const result = await yahooFinanceBridge.getSplits(
      "TEST",
      "2025-01-01",
      "2025-12-31",
    )

    expect(JSON.parse(result)).toEqual([
      { date: "2025-06-02", ratio: split.ratio },
    ])
    expect(fetchMock).toHaveBeenCalledOnce()
  })

  it("returns an empty list when the provider reports no splits", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({ chart: { result: [{ timestamp: [] }] } }),
    })

    const result = await yahooFinanceBridge.getSplits(
      "TEST",
      "2025-01-01",
      "2025-12-31",
    )

    expect(JSON.parse(result)).toEqual([])
  })

  it("distinguishes a network failure from a successful empty result", async () => {
    fetchMock.mockRejectedValue(new Error("Offline"))

    const result = await yahooFinanceBridge
      .getSplits("TEST", "2025-01-01", "2025-12-31")
      .then(
        raw => JSON.parse(raw),
        () => null,
      )

    expect(result).toBeNull()
  })

  it("distinguishes an HTTP failure from a successful empty result", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 503 })

    const result = await yahooFinanceBridge
      .getSplits("TEST", "2025-01-01", "2025-12-31")
      .then(
        raw => JSON.parse(raw),
        () => null,
      )

    expect(result).toBeNull()
  })

  it("distinguishes a provider error response from an empty result", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => ({
        chart: { result: null, error: { code: "Unavailable" } },
      }),
    })

    const result = await yahooFinanceBridge.getSplits(
      "TEST",
      "2025-01-01",
      "2025-12-31",
    )

    expect(JSON.parse(result)).toBeNull()
  })
})

describe("yahooFinanceBridge dividends", () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal("fetch", fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  const answer = (body: unknown) =>
    fetchMock.mockResolvedValue({ ok: true, json: async () => body })

  const chart = (result: object) => ({ chart: { result: [result] } })

  const getDividends = async () =>
    JSON.parse(
      await yahooFinanceBridge.getDividends("TEST", "2025-01-01", "2025-12-31"),
    )

  it("dates them by the day of their exchange", async () => {
    answer(
      chart({
        // midnight in Sydney is still the day before in UTC
        meta: { currency: "AUD", gmtoffset: 36000 },
        timestamp: [1748822400],
        indicators: { quote: [{ close: [10] }] },
        events: {
          dividends: {
            "1748786400": { amount: 0.5, date: 1748786400 },
            "1756648800": { amount: 0.25, date: 1756648800, currency: "USD" },
            "1764597600": { amount: 0, date: 1764597600 },
          },
          splits: {
            "1748822400": { date: 1748822400, numerator: 2, denominator: 1 },
          },
        },
      }),
    )

    expect(await getDividends()).toEqual({
      known: true,
      currency: "AUD",
      dividends: [
        { date: "2025-06-02", amount: 0.5, currency: null },
        { date: "2025-09-01", amount: 0.25, currency: "USD" },
      ],
      splits: [{ date: "2025-06-02", ratio: 2 }],
    })
  })

  it("tells a listing without dividends from one without quotes", async () => {
    answer(
      chart({
        meta: { currency: "EUR" },
        timestamp: [1748822400],
        indicators: { quote: [{ close: [10] }] },
      }),
    )
    expect(await getDividends()).toMatchObject({ known: true, dividends: [] })

    answer(chart({ meta: { currency: "EUR" } }))
    expect(await getDividends()).toMatchObject({ known: false, dividends: [] })
  })

  it("answers null when it cannot be asked", async () => {
    fetchMock.mockRejectedValue(new Error("Offline"))

    expect(await getDividends()).toBeNull()
    expect(
      JSON.parse(await yahooFinanceBridge.searchSymbols("ES01", "STOCK")),
    ).toBeNull()
  })

  it("lists the symbols of the kind asked for", async () => {
    answer({
      quotes: [
        { symbol: "BIG.MC", quoteType: "EQUITY" },
        { symbol: "BIGETF", quoteType: "ETF" },
        { quoteType: "EQUITY" },
      ],
    })

    expect(
      JSON.parse(await yahooFinanceBridge.searchSymbols("ES01", "STOCK")),
    ).toEqual(["BIG.MC"])
  })
})

describe("yahooFinanceBridge.getHistory", () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    fetchMock.mockReset()
    vi.stubGlobal("fetch", fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  const getHistory = async () =>
    JSON.parse(
      await yahooFinanceBridge.getHistory("TEST", "2025-01-01", "2025-12-31"),
    )

  const notFound = {
    chart: { result: null, error: { code: "Not Found" } },
  }

  it("lists the closing prices", async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        chart: {
          result: [
            {
              meta: { currency: "EUR" },
              timestamp: [1748822400, 1748908800],
              indicators: { quote: [{ close: [10, null] }] },
            },
          ],
        },
      }),
    })

    expect(await getHistory()).toEqual({
      points: [{ date: "2025-06-02", price: 10 }],
      currency: "EUR",
    })
  })

  it.each([404, 400])(
    "has no prices when Yahoo says so with a %i",
    async status => {
      fetchMock.mockResolvedValue({
        ok: false,
        status,
        json: async () => notFound,
      })

      expect(await getHistory()).toEqual({ points: [], currency: null })
    },
  )

  it("answers null when Yahoo cannot be asked", async () => {
    fetchMock.mockRejectedValue(new Error("Offline"))
    expect(await getHistory()).toBeNull()

    fetchMock.mockResolvedValue({ ok: false, status: 429 })
    expect(await getHistory()).toBeNull()

    // someone else's page, such as the one of a public Wi-Fi
    const json = async () => {
      throw new SyntaxError("Unexpected token <")
    }
    fetchMock.mockResolvedValue({ ok: false, status: 404, json })
    expect(await getHistory()).toBeNull()
    fetchMock.mockResolvedValue({ ok: true, status: 200, json })
    expect(await getHistory()).toBeNull()
  })
})

describe("yahooFinanceBridge.getProfile", () => {
  const profile = vi.fn()

  beforeEach(() => {
    profile.mockReset()
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        String(url).includes("quoteSummary")
          ? profile(url)
          : { ok: true, status: 200, text: async () => "crumb" },
      ),
    )
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  const ask = async () => JSON.parse(await yahooFinanceBridge.getProfile("SAN"))
  const nobody = { country: null, sector: null }

  it("tells the country and the sector of a company", async () => {
    profile.mockResolvedValue({
      ok: true,
      json: async () => ({
        quoteSummary: {
          result: [
            {
              assetProfile: {
                country: "Spain",
                sector: "Financial Services",
                city: "Madrid",
              },
            },
          ],
        },
      }),
    })

    expect(await ask()).toEqual({
      country: "Spain",
      sector: "Financial Services",
    })
    expect(profile.mock.calls[0][0]).toContain("modules=assetProfile")
  })

  it.each([
    [
      "an error",
      {
        ok: false,
        status: 404,
        json: async () => ({
          quoteSummary: { result: null, error: { code: "Not Found" } },
        }),
      },
    ],
    [
      "nothing",
      { ok: true, json: async () => ({ quoteSummary: { result: [] } }) },
    ],
    [
      "no profile",
      { ok: true, json: async () => ({ quoteSummary: { result: [{}] } }) },
    ],
  ])("is empty when Yahoo answers with %s for a symbol", async (_, answer) => {
    profile.mockResolvedValue(answer)

    expect(await ask()).toEqual(nobody)
  })

  it.each([
    ["is down", { ok: false, status: 503, json: async () => ({}) }],
    [
      "answers with a page",
      {
        ok: false,
        status: 404,
        json: async () => {
          throw new Error("Not JSON")
        },
      },
    ],
  ])("is null when Yahoo %s", async (_, answer) => {
    profile.mockResolvedValue(answer)

    expect(await ask()).toBeNull()
  })
})
